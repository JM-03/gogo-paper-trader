"""U44: max-hold rule — a position that outlives its thesis closes.

A position open for more than ``max_hold_bars`` closed bars is
closed with a reduce-only order at the current price, reason
"hold-limit", and its thesis is marked expired in the trace. A time
exit is not a signal outcome: it does not feed the win/loss streak
counters.
"""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from agent.broker import PaperBroker
from agent.config import load_config
from agent.feed import SeededFeed
from agent.run import _hold_limit_closes, run_agent
from agent.trace import TraceWriter


class TestMaxHold(unittest.TestCase):
    def test_hold_limit_closes_stale_position(self):
        config = replace(load_config(), max_hold_bars=1)
        with tempfile.TemporaryDirectory() as tmp:
            feeds = {"BTC/USD": SeededFeed(symbol="BTC/USD", seed=7)}
            for _ in range(20):
                feeds["BTC/USD"].tick()  # 2 closed bars
            broker = PaperBroker(starting_equity=10000.0)
            broker.open_position(
                symbol="BTC/USD", side="long", size=0.05, price=50000.0,
                stop=49000.0, target=51500.0, tick=20, atr=1000.0,
            )
            trace = TraceWriter(Path(tmp) / "trace.jsonl", "hold-test")
            # One more bar: bars_held is still 1, no close yet.
            for _ in range(10):
                feeds["BTC/USD"].tick()
            closed = _hold_limit_closes(feeds, broker, trace, config, tick=30)
            self.assertEqual(closed, [])
            # Two more bars: bars_held is 2 > 1, the position closes.
            for _ in range(10):
                feeds["BTC/USD"].tick()
            closed = _hold_limit_closes(feeds, broker, trace, config, tick=40)
            self.assertEqual(len(closed), 1)
            self.assertEqual(closed[0].reason, "hold-limit")
            self.assertEqual(len(broker.positions), 0)
            events = [
                json.loads(line)
                for line in (Path(tmp) / "trace.jsonl").read_text(
                    encoding="utf-8"
                ).splitlines()
            ]
            fills = [e for e in events if e["type"] == "fill"]
            self.assertEqual(len(fills), 1)
            self.assertEqual(fills[0]["data"]["kind"], "hold-limit")
            self.assertEqual(fills[0]["data"]["thesis"], "expired")
            self.assertEqual(fills[0]["data"]["bars_held"], 2)

    def test_hold_clock_survives_live_restart(self):
        """U59: on a live resume the feed's bars restart empty, but
        the tick is restored — so the hold clock must come from the
        tick, not from len(bars). A position opened at tick 150,
        dead at 192, resumed to tick 800 has held 65 bars: it must
        close, at the CURRENT price (no closed bar exists yet on a
        fresh resume, so the old entry-price fallback would be a
        P&L-0 mis-price)."""
        config = replace(load_config(), max_hold_bars=60)
        with tempfile.TemporaryDirectory() as tmp:
            feeds = {"BTC/USD": SeededFeed(symbol="BTC/USD", seed=7)}
            # Empty bar list: the shape of a live feed just resumed.
            broker = PaperBroker(starting_equity=10000.0)
            broker.open_position(
                symbol="BTC/USD", side="long", size=0.05, price=50000.0,
                stop=49000.0, target=51500.0, tick=150, atr=1000.0,
            )
            trace = TraceWriter(Path(tmp) / "trace.jsonl", "hold-resume")
            closed = _hold_limit_closes(
                feeds, broker, trace, config, tick=800,
                prices={"BTC/USD": 50500.0},
            )
            self.assertEqual(len(closed), 1)
            self.assertEqual(closed[0].reason, "hold-limit")
            self.assertEqual(closed[0].exit, 50500.0)
            self.assertEqual(len(broker.positions), 0)
            events = [
                json.loads(line)
                for line in (Path(tmp) / "trace.jsonl").read_text(
                    encoding="utf-8"
                ).splitlines()
            ]
            fills = [e for e in events if e["type"] == "fill"]
            self.assertEqual(len(fills), 1)
            self.assertEqual(fills[0]["data"]["bars_held"], 65)

    def test_hold_limit_fires_in_a_live_run(self):
        config = replace(load_config(), max_hold_bars=1)
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_agent(config, cycles=600, runs_dir=tmp)
            self.assertGreater(summary.trades_opened, 0)
            run_dir = Path(tmp) / summary.run_id
            events = [
                json.loads(line)
                for line in (run_dir / "trace.jsonl").read_text(
                    encoding="utf-8"
                ).splitlines()
            ]
            hold_fills = [
                e for e in events
                if e["type"] == "fill" and e["data"].get("kind") == "hold-limit"
            ]
            self.assertGreater(len(hold_fills), 0)
            for fill in hold_fills:
                self.assertEqual(fill["data"]["thesis"], "expired")


if __name__ == "__main__":
    unittest.main()
