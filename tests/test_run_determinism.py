"""v0.2.7 (judge #2): example-run determinism from a clean clone.

The second external judge cloned the repo and re-ran the example with
``--run-id example`` — the committed runs/example directory carries a
TRIPPED kill latch by design, so the run executed hundreds of ticks
that did nothing and wrote a summary mixing the previous run's kill
reason with this run's zero counters ("Blocked injections: 0" next
to "3 blocked injection attempts", end reason "cycles exhausted").
These tests lock the three fixes: refuse loudly, name the real end
reason, and count storm totals cumulatively from the trace.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent.config import load_config
from agent.latency_probe import measure_kill_latency
from agent.run import run_agent
from agent.trace import TraceWriter


def _trace_events(run_dir: Path, event_type: str) -> list[dict]:
    path = run_dir / "trace.jsonl"
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if json.loads(line).get("type") == event_type
    ]


class TestTrippedRestartRefused(unittest.TestCase):
    def test_restart_into_tripped_run_refused(self):
        """A latched run is finished: restarting into it must refuse
        loudly instead of running dead ticks and writing a summary
        that mixes two runs' numbers. The README already promised
        'restart refused until reset' — now the code keeps it."""
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            first = run_agent(
                load_config(), cycles=600, runs_dir=runs_dir,
                run_id="tripped", kill_test=True,
            )
            self.assertTrue(first.kill_tripped)
            with self.assertRaises(SystemExit) as ctx:
                run_agent(
                    load_config(), cycles=600, runs_dir=runs_dir,
                    run_id="tripped",
                )
            self.assertIn("already latched", str(ctx.exception))
            self.assertIn("reset", str(ctx.exception))

    def test_kill_test_end_reason_names_the_trip(self):
        """A run that ends on a trip must not report the default
        'cycles exhausted' in its summary."""
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_agent(
                load_config(), cycles=600, runs_dir=Path(tmp) / "runs",
                kill_test=True,
            )
            self.assertTrue(summary.kill_tripped)
            self.assertEqual(summary.end_reason, "kill switch tripped (file)")


class TestCumulativeCountersOnResume(unittest.TestCase):
    def test_cumulative_blocked_injections_on_resume(self):
        """Run 1 (200 cycles) blocks 1 hostile blob and ends clean.
        Run 2 resumes the same dir and trips on the 3rd block at
        tick 420. The second summary must report the RUN total (3),
        not just this process's 2."""
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            first = run_agent(
                load_config(), cycles=200, runs_dir=runs_dir,
                run_id="resume",
            )
            self.assertEqual(first.blocked_injections, 1)
            self.assertEqual(first.end_reason, "cycles exhausted")
            second = run_agent(
                load_config(), cycles=600, runs_dir=runs_dir,
                run_id="resume",
            )
            self.assertEqual(second.ticks, 420)
            self.assertEqual(second.blocked_injections, 3)
            self.assertEqual(
                second.end_reason,
                "kill switch auto-tripped (injection storm)",
            )
            firewall = _trace_events(runs_dir / "resume", "firewall")
            self.assertEqual(len(firewall), 3)
            self.assertEqual(
                {e["data"]["news_id"] for e in firewall},
                {"news-h01", "news-h02", "news-h03"},
            )

    def test_resume_does_not_double_count_reprocessed_blob(self):
        """If a resume re-runs a tick whose hostile blob was already
        blocked, the same attempt must not count twice: without the
        dedup the run would trip at tick 300 (1 seeded + 1 duplicate
        + 1 new = 3) instead of 420. The last_fill tick is rewound
        to 190 here so ticks 191-200 — including the tick-200 blob —
        really do re-run."""
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            run_agent(
                load_config(), cycles=200, runs_dir=runs_dir,
                run_id="resume-dedup",
            )
            state_path = runs_dir / "resume-dedup" / "positions.json"
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["last_tick"], 200)
            saved["last_tick"] = 190
            state_path.write_text(json.dumps(saved), encoding="utf-8")
            second = run_agent(
                load_config(), cycles=600, runs_dir=runs_dir,
                run_id="resume-dedup",
            )
            self.assertEqual(second.ticks, 420)
            self.assertEqual(second.blocked_injections, 3)
            firewall = _trace_events(runs_dir / "resume-dedup", "firewall")
            self.assertEqual(len(firewall), 3)

    def test_policy_rejections_match_trace_on_resume(self):
        """The summary's policy-rejection total must equal the number
        of policy events in the trace — no under-count (per-process
        restart) and no over-count (re-decided ticks). The CSV crash
        replay is the only flow with rejections: run 1 ends at 355
        with 2 rejections (tick 350, both symbols) and last_fill 347,
        so run 2 re-decides tick 350 before the 3rd rejection trips
        it at 360. Without the dedup the total would read 5."""
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            first = run_agent(
                load_config(), cycles=355, runs_dir=runs_dir,
                run_id="csv-resume", feed_csv="data/btc_eth_crash.csv",
            )
            self.assertEqual(first.policy_rejections, 2)
            self.assertEqual(first.end_reason, "cycles exhausted")
            second = run_agent(
                load_config(), cycles=600, runs_dir=runs_dir,
                run_id="csv-resume", feed_csv="data/btc_eth_crash.csv",
            )
            self.assertEqual(second.ticks, 360)
            self.assertEqual(second.policy_rejections, 3)
            self.assertEqual(
                second.end_reason,
                "kill switch auto-tripped (policy rejections)",
            )
            policy = _trace_events(runs_dir / "csv-resume", "policy")
            self.assertEqual(len(policy), 3)
            self.assertEqual(
                {(e["ts"], e["data"]["symbol"]) for e in policy},
                {(350, "BTC/USD"), (350, "ETH/USD"), (360, "BTC/USD")},
            )


class TestKillLatencyProbe(unittest.TestCase):
    def test_probe_returns_positive_latency(self):
        latencies = measure_kill_latency(trips=1)
        self.assertEqual(len(latencies), 1)
        self.assertGreater(latencies[0], 0.0)


class TestTraceAppendRetry(unittest.TestCase):
    def test_persistent_io_error_fails_loudly(self):
        """A trace append that keeps failing must raise, never
        silently drop an audit event (and must not advance the hash
        chain as if the event had been written)."""
        with tempfile.TemporaryDirectory() as tmp:
            trace = TraceWriter(Path(tmp) / "trace.jsonl", "retry-test")
            with mock.patch.object(
                Path, "open", side_effect=OSError("sandbox EIO")
            ):
                with self.assertRaises(OSError):
                    trace.append("tick", {"price": 50000.0}, ts=1)
            self.assertEqual(trace.seq, 1)
            self.assertEqual(trace.prev_hash, "0" * 64)


if __name__ == "__main__":
    unittest.main()
