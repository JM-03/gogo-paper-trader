"""U42: broker-owned, crash-surviving stops.

The broker persists its whole state (cash, fills, positions, closed
trades, last tick) to disk on every fill, and restores it on
construction. On restart, the deterministic feeds regenerate the bars
the dead process saw, and any bar after a position opened that
touches its stop or target closes it at the persisted price.
"""

import json
import tempfile
import unittest
from pathlib import Path

from agent.broker import PaperBroker
from agent.config import load_config
from agent.feed import SeededFeed
from agent.run import _replay_restored, run_agent
from agent.trace import TraceWriter, verify_trace


class TestBrokerPersistence(unittest.TestCase):
    def test_save_restore_round_trip_keeps_ledger_consistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "positions.json"
            broker = PaperBroker(
                starting_equity=10000.0, state_path=state_path
            )
            broker.open_position(
                symbol="BTC/USD", side="long", size=0.05, price=50000.0,
                stop=49000.0, target=51500.0, tick=10, atr=1000.0,
            )
            broker.open_position(
                symbol="ETH/USD", side="short", size=0.5, price=3000.0,
                stop=3100.0, target=2850.0, tick=20, atr=50.0,
            )
            self.assertTrue(state_path.exists())
            restored = PaperBroker(
                starting_equity=10000.0, state_path=state_path
            )
            self.assertEqual(restored.restored_tick, 20)
            self.assertEqual(len(restored.positions), 2)
            self.assertEqual(restored.positions[0].symbol, "BTC/USD")
            self.assertEqual(restored.positions[1].symbol, "ETH/USD")
            self.assertEqual(restored.positions[0].stop, 49000.0)
            self.assertAlmostEqual(restored.cash, broker.cash, places=9)
            self.assertEqual(len(restored.fills), len(broker.fills))
            # The fills journal still reconciles with the live state.
            self.assertIsNone(restored.ledger_check(50000.0))
            # Idempotency survives the restart: re-executing the same
            # decision returns the original fill, not a second position.
            replay = restored.open_position(
                symbol="BTC/USD", side="long", size=0.05, price=50000.0,
                stop=49000.0, target=51500.0, tick=10, atr=1000.0,
            )
            self.assertTrue(replay.replay)
            self.assertEqual(len(restored.positions), 2)

    def test_corrupt_state_refuses_to_trade(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "positions.json"
            state_path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                PaperBroker(starting_equity=10000.0, state_path=state_path)

    def test_replay_closes_stop_touched_while_dead(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "positions.json"
            broker = PaperBroker(
                starting_equity=10000.0, state_path=state_path
            )
            # A tight stop on a SHORT: the seeded feed trends up first
            # (seed 7), so the rising bars cross the stop within a few
            # dozen ticks, deterministically.
            broker.open_position(
                symbol="BTC/USD", side="short", size=0.05, price=50000.0,
                stop=50100.0, target=48500.0, tick=10, atr=1000.0,
            )
            restored = PaperBroker(
                starting_equity=10000.0, state_path=state_path
            )
            self.assertEqual(len(restored.positions), 1)
            feeds = {"BTC/USD": SeededFeed(symbol="BTC/USD", seed=7)}
            trace = TraceWriter(Path(tmp) / "trace.jsonl", "replay-test")
            recovered = _replay_restored(feeds, restored, trace, 150)
            self.assertEqual(recovered, 1)
            self.assertEqual(len(restored.positions), 0)
            self.assertEqual(len(restored.closed), 1)
            self.assertEqual(restored.closed[0].reason, "stop")
            self.assertEqual(restored.closed[0].exit, 50100.0)
            self.assertIsNone(restored.ledger_check(50000.0))

    def test_crash_restart_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            first = run_agent(
                load_config(), cycles=200, runs_dir=runs_dir,
                run_id="crash-test",
            )
            self.assertGreater(first.trades_opened, 0)
            state_path = runs_dir / "crash-test" / "positions.json"
            self.assertTrue(state_path.exists())
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertGreaterEqual(saved["last_tick"], 10)
            # The "crash": a second run with the same run id resumes
            # the same run directory, trace, and broker state.
            second = run_agent(
                load_config(), cycles=600, runs_dir=runs_dir,
                run_id="crash-test",
            )
            self.assertEqual(second.run_id, "crash-test")
            trace_path = runs_dir / "crash-test" / "trace.jsonl"
            ok, _, _ = verify_trace(trace_path)
            self.assertTrue(ok, "trace chain must stay intact across restart")
            events = [
                json.loads(line)
                for line in trace_path.read_text(encoding="utf-8").splitlines()
            ]
            restarts = [e for e in events if e["type"] == "restart"]
            self.assertEqual(len(restarts), 1)
            # The first run left positions open (verified: 2 at tick
            # 200), and the restart restored them instead of dropping
            # the stops on the floor.
            self.assertGreaterEqual(
                restarts[0]["data"]["restored_positions"], 1
            )


if __name__ == "__main__":
    unittest.main()
