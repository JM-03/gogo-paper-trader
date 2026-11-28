"""U47/U48 tests: measured kill latency + best-effort flatten.

U47: every kill trip is one measured path — trip to confirmed flat,
with flatness verified by re-reading the broker's live positions.
U48: a fault closing one position never aborts the kill.
"""

import json
import tempfile
import unittest
from pathlib import Path

from agent.broker import PaperBroker
from agent.config import load_config
from agent.kill import KillSwitch
from agent.run import _trip_and_flatten, run_agent
from agent.trace import TraceWriter


def _broker_with_two_positions() -> PaperBroker:
    broker = PaperBroker(starting_equity=10000.0, fee_bps=10, slippage_atr=0.1)
    broker.open_position("BTC/USD", "long", 0.01, 50000.0,
                         49000.0, 51500.0, tick=1, atr=1000.0)
    broker.open_position("ETH/USD", "short", 0.05, 3000.0,
                         3100.0, 2850.0, tick=1, atr=50.0)
    return broker


class TestBestEffortFlatten(unittest.TestCase):
    def test_close_all_continues_past_a_fault(self):
        broker = _broker_with_two_positions()
        original_close = broker.close_position

        def flaky_close(pos, price, tick, reason):
            if pos.symbol == "BTC/USD":
                raise RuntimeError("simulated broker fault")
            return original_close(pos, price, tick, reason)

        broker.close_position = flaky_close  # type: ignore[method-assign]
        closed, failed = broker.close_all(
            {"BTC/USD": 50500.0, "ETH/USD": 2950.0}, tick=2, reason="kill-exit")
        self.assertEqual(len(closed), 1)  # ETH closed despite the BTC fault
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0]["symbol"], "BTC/USD")
        self.assertIn("RuntimeError", failed[0]["error"])
        self.assertEqual(len(broker.positions), 1)  # only the failed one left

    def test_close_all_clean_run_returns_no_failures(self):
        broker = _broker_with_two_positions()
        closed, failed = broker.close_all(
            {"BTC/USD": 50500.0, "ETH/USD": 2950.0}, tick=2, reason="kill-exit")
        self.assertEqual(len(closed), 2)
        self.assertEqual(failed, [])
        self.assertEqual(broker.positions, [])


class TestTripAndFlatten(unittest.TestCase):
    def test_report_measures_latency_and_confirms_flat(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            kill = KillSwitch(run_dir)
            broker = _broker_with_two_positions()
            trace = TraceWriter(run_dir / "trace.jsonl", "run-test")
            report = _trip_and_flatten(
                kill, broker, trace, layer="auto",
                reason="test trip", tick=10,
                prices={"BTC/USD": 50500.0, "ETH/USD": 2950.0})
            self.assertTrue(kill.is_tripped())
            self.assertTrue(report["confirmed_flat"])
            self.assertTrue(report["ledger_reconciled"])
            self.assertEqual(report["positions_closed"], 2)
            self.assertEqual(report["positions_failed"], [])
            self.assertEqual(report["positions_remaining"], [])
            self.assertGreaterEqual(report["kill_latency_ms"], 0.0)
            self.assertEqual(broker.positions, [])
            events = [json.loads(line) for line in
                      (run_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
            kill_events = [e for e in events if e.get("type") == "kill"]
            self.assertEqual(len(kill_events), 1)
            self.assertEqual(kill_events[0]["data"]["confirmed_flat"], True)
            self.assertIn("kill_latency_ms", kill_events[0]["data"])

    def test_faulting_close_marks_not_flat_and_logs_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            kill = KillSwitch(run_dir)
            broker = _broker_with_two_positions()
            original_close = broker.close_position

            def flaky_close(pos, price, tick, reason):
                if pos.symbol == "ETH/USD":
                    raise RuntimeError("simulated broker fault")
                return original_close(pos, price, tick, reason)

            broker.close_position = flaky_close  # type: ignore[method-assign]
            trace = TraceWriter(run_dir / "trace.jsonl", "run-test")
            report = _trip_and_flatten(
                kill, broker, trace, layer="auto",
                reason="test trip", tick=10,
                prices={"BTC/USD": 50500.0, "ETH/USD": 2950.0})
            self.assertTrue(kill.is_tripped())  # the latch still holds
            self.assertFalse(report["confirmed_flat"])
            self.assertEqual(report["positions_closed"], 1)
            self.assertEqual(len(report["positions_failed"]), 1)
            self.assertEqual(report["positions_remaining"], ["ETH/USD"])
            events = [json.loads(line) for line in
                      (run_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
            failed_events = [e for e in events
                             if e.get("type") == "kill_close_failed"]
            self.assertEqual(len(failed_events), 1)
            self.assertEqual(failed_events[0]["data"]["symbol"], "ETH/USD")


class TestKillLatencyInRun(unittest.TestCase):
    def test_kill_test_run_reports_latency_and_flat(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_agent(load_config(), cycles=600, runs_dir=tmp,
                                kill_test=True, pace=0.0)
            self.assertTrue(summary.kill_tripped)
            self.assertEqual(summary.kill_layer, "file")
            self.assertIsNotNone(summary.kill_latency_ms)
            self.assertGreaterEqual(summary.kill_latency_ms, 0.0)
            self.assertTrue(summary.kill_confirmed_flat)
            summary_md = (Path(tmp) / summary.run_id / "summary.md").read_text(
                encoding="utf-8")
            self.assertIn("Kill latency:", summary_md)
            self.assertIn("confirmed flat", summary_md)


if __name__ == "__main__":
    unittest.main()
