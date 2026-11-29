"""v0.2.10 (U53, judge #4): a STOP landing mid-tick must flatten.

The loop had bare ``if kill.is_tripped(): break`` checks (start of
loop, mid-loop after the firewall, end of loop). A KILL file written
after the start-of-loop trip check but before one of the later checks
exited through the bare break — positions left open, no kill event
traced, no latch written, and the summary mislabelled it "tripped
before this run started" (judge #4 reproduced it 1/2: run
judge4-midpos2 exited at tick 150 with 2 positions still open,
kill_confirmed_flat False, restart refused with an empty layer).

The invariant these tests lock: whenever KILL is written while
positions are open, the run exits flat, with a kill event in the
trace and the latch set — whatever tick phase the write lands in.
"""

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from agent.broker import PaperBroker
from agent.kill import KillSwitch
from agent.run import RunSummary, _flatten_on_flag, _write_summary
from agent.trace import TraceWriter

REPO_ROOT = Path(__file__).resolve().parent.parent
PRICES = {"BTC/USD": 50000.0, "ETH/USD": 3000.0}


class TestFlattenOnFlag(unittest.TestCase):
    def test_file_flag_with_open_positions_flattens(self):
        """KILL file + open positions -> flat, kill event, latched."""
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            kill = KillSwitch(run_dir)
            broker = PaperBroker(
                starting_equity=10000.0, state_path=run_dir / "positions.json"
            )
            broker.open_position(
                "BTC/USD", "long", 0.01, 50000.0, 49000.0, 52000.0,
                tick=10, atr=100.0)
            broker.open_position(
                "ETH/USD", "short", 0.05, 3000.0, 3100.0, 2800.0,
                tick=10, atr=50.0)
            trace = TraceWriter(run_dir / "trace.jsonl", "u53-unit")
            (run_dir / "KILL").write_text("test stop\n", encoding="utf-8")
            report, reason = _flatten_on_flag(
                kill, broker, trace, 10, PRICES, None)
            self.assertIsNotNone(report)
            self.assertTrue(report["confirmed_flat"])
            self.assertEqual(report["positions_closed"], 2)
            self.assertEqual(len(broker.positions), 0)
            self.assertTrue(kill.is_tripped())
            self.assertEqual(reason, "kill switch tripped (file)")
            events = [json.loads(l) for l in
                      (run_dir / "trace.jsonl").read_text().splitlines()]
            self.assertEqual([e["type"] for e in events], ["kill"])

    def test_already_flattened_is_a_noop(self):
        """A second call after a flatten must not add a kill event."""
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            kill = KillSwitch(run_dir)
            broker = PaperBroker(
                starting_equity=10000.0, state_path=run_dir / "positions.json"
            )
            trace = TraceWriter(run_dir / "trace.jsonl", "u53-unit")
            (run_dir / "KILL").write_text("test stop\n", encoding="utf-8")
            report, _ = _flatten_on_flag(kill, broker, trace, 10, PRICES, None)
            self.assertIsNotNone(report)
            report2, reason2 = _flatten_on_flag(
                kill, broker, trace, 11, PRICES, report)
            self.assertIs(report2, report)
            self.assertIsNone(reason2)
            events = [json.loads(l) for l in
                      (run_dir / "trace.jsonl").read_text().splitlines()]
            self.assertEqual(len([e for e in events if e["type"] == "kill"]), 1)

    def test_summary_label_no_longer_claims_pre_run_trip(self):
        """kill_tripped with no latency must not say 'before this run'."""
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            summary = RunSummary(
                run_id="u53-label", ticks=10, trades_opened=0,
                trades_closed=0, wins=0, losses=0, final_equity=10000.0,
                pnl=0.0, max_drawdown_pct=0.0, blocked_injections=0,
                policy_rejections=0, kill_tripped=True, kill_layer="",
                kill_reason="", end_reason="kill switch tripped ()",
                trace_path=str(run_dir / "trace.jsonl"),
                kill_latency_ms=None)
            _write_summary(run_dir, summary)
            text = (run_dir / "summary.md").read_text(encoding="utf-8")
            self.assertNotIn("before this run started", text)
            self.assertIn("this run performed no flatten", text)


class TestMidTickKillIntegration(unittest.TestCase):
    def test_kill_written_with_positions_open_exits_flat(self):
        """End-to-end: write KILL the moment 2 positions open.

        The seeded run opens its first 2 positions at tick ~150.
        Whichever tick phase the write lands in (before the
        start-of-loop check or mid-tick), the run must exit flat
        with a kill event and the latch set. Before the fix this
        failed about half the time (judge #4: 1/2 reproductions).
        """
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp)
            run_dir = runs_dir / "u53-midtick"
            proc = subprocess.Popen(
                [sys.executable, "-m", "agent", "run",
                 "--run-id", "u53-midtick", "--cycles", "200",
                 "--pace", "0.05", "--runs-dir", str(runs_dir)],
                cwd=REPO_ROOT, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True)
            try:
                deadline = time.time() + 120
                wrote = False
                while time.time() < deadline:
                    if proc.poll() is not None:
                        break
                    pos_path = run_dir / "positions.json"
                    if pos_path.exists():
                        try:
                            data = json.loads(pos_path.read_text())
                        except (OSError, json.JSONDecodeError):
                            data = {}
                        if len(data.get("positions", [])) >= 2:
                            (run_dir / "KILL").write_text(
                                "u53 test stop\n", encoding="utf-8")
                            wrote = True
                            break
                    time.sleep(0.02)
                self.assertTrue(wrote, "never saw 2 open positions")
                out, _ = proc.communicate(timeout=120)
            finally:
                if proc.poll() is None:
                    proc.kill()
            self.assertEqual(proc.returncode, 0, out)
            positions = json.loads(
                (run_dir / "positions.json").read_text())["positions"]
            self.assertEqual(positions, [])
            events = [json.loads(l) for l in
                      (run_dir / "trace.jsonl").read_text().splitlines()]
            kills = [e for e in events if e["type"] == "kill"]
            self.assertEqual(len(kills), 1)
            self.assertTrue(kills[0]["data"]["confirmed_flat"])
            self.assertEqual(kills[0]["data"]["positions_closed"], 2)
            state = json.loads((run_dir / "state.json").read_text())
            self.assertTrue(state["tripped"])
            summary = (run_dir / "summary.md").read_text(encoding="utf-8")
            self.assertIn("confirmed flat", summary)
            self.assertNotIn("before this run started", summary)


if __name__ == "__main__":
    unittest.main()
