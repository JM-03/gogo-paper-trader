"""Tests for the offline CSV historical-replay feed (v0.2.5).

The default seeded run must not change: every number the README
quotes comes from it. The CSV path is an opt-in replay mode.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent.config import load_config
from agent.feed import CsvFeed, FeedExhausted, SeededFeed
from agent.run import run_agent

ROOT = Path(__file__).resolve().parents[1]
CRASH_CSV = ROOT / "data" / "btc_eth_crash.csv"


class TestCsvFeed(unittest.TestCase):
    def test_loads_bundled_crash_csv(self):
        feed = CsvFeed(symbol="BTC/USD", path=CRASH_CSV)
        self.assertEqual(feed.start_price, 64659.99)
        tick = feed.tick()
        self.assertEqual(tick.price, 64659.99)
        self.assertEqual(tick.symbol, "BTC/USD")
        self.assertEqual(tick.regime, "csv")

    def test_bars_close_every_10_ticks(self):
        feed = CsvFeed(symbol="ETH/USD", path=CRASH_CSV)
        for _ in range(25):
            feed.tick()
        self.assertEqual(len(feed.bars), 2)
        self.assertEqual(feed.closes(), [feed.bars[0].close, feed.bars[1].close])
        self.assertEqual(len(feed.bar_dicts()), 2)

    def test_two_symbols_stay_in_lockstep(self):
        btc = CsvFeed(symbol="BTC/USD", path=CRASH_CSV)
        eth = CsvFeed(symbol="ETH/USD", path=CRASH_CSV)
        for _ in range(50):
            tb, te = btc.tick(), eth.tick()
            self.assertEqual(tb.ts, te.ts)
        self.assertEqual(len(btc.bars), len(eth.bars))

    def test_exhaustion_raises(self):
        feed = CsvFeed(symbol="BTC/USD", path=CRASH_CSV)
        for _ in range(577):
            feed.tick()
        with self.assertRaises(FeedExhausted):
            feed.tick()

    def test_deterministic_replay(self):
        first = CsvFeed(symbol="BTC/USD", path=CRASH_CSV)
        second = CsvFeed(symbol="BTC/USD", path=CRASH_CSV)
        for _ in range(100):
            self.assertEqual(first.tick().price, second.tick().price)

    def test_bad_header_rejected(self):
        with tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False, encoding="utf-8"
        ) as fh:
            fh.write("ts,foo,bar\n1,2,3\n")
            name = fh.name
        with self.assertRaises(ValueError):
            CsvFeed(symbol="BTC/USD", path=name)

    def test_non_numeric_row_rejected(self):
        with tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False, encoding="utf-8"
        ) as fh:
            fh.write("ts,btc,eth\n1,50000,3000\n2,oops,3000\n")
            name = fh.name
        with self.assertRaises(ValueError):
            CsvFeed(symbol="BTC/USD", path=name)

    def test_empty_file_rejected(self):
        with tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False, encoding="utf-8"
        ) as fh:
            fh.write("ts,btc,eth\n")
            name = fh.name
        with self.assertRaises(ValueError):
            CsvFeed(symbol="BTC/USD", path=name)


class TestCsvRun(unittest.TestCase):
    def test_crash_replay_trips_on_policy_storm(self):
        # Real crash data: the agent trades 7 times (6W/1L), then the
        # policy gate rejects 3 proposals in a row in the crash
        # volatility and the storm rule trips the kill. It stops
        # itself; it does not keep trading into the crash.
        config = load_config(ROOT / "config.yaml")
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_agent(
                config, cycles=600, runs_dir=tmp, run_id="crash",
                feed_csv=CRASH_CSV,
            )
            self.assertEqual(
                summary.end_reason, "kill switch auto-tripped (policy rejections)"
            )
            self.assertEqual(summary.ticks, 360)
            self.assertEqual(summary.trades_opened, 7)
            self.assertEqual(summary.final_equity, 10017.52)
            trace = json.loads(
                (Path(tmp) / "crash" / "trace.jsonl").read_text(encoding="utf-8").splitlines()[0]
            )
            self.assertEqual(trace["data"]["feed"], "csv:btc_eth_crash.csv")

    def test_short_csv_ends_cleanly_on_exhaustion(self):
        config = load_config(ROOT / "config.yaml")
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "flat.csv"
            with open(csv_path, "w", encoding="utf-8") as fh:
                fh.write("ts,btc,eth\n")
                for i in range(30):
                    fh.write(f"{1700000000 + i * 900},50000.00,3000.00\n")
            summary = run_agent(
                config, cycles=600, runs_dir=tmp, run_id="flat",
                feed_csv=csv_path,
            )
            self.assertEqual(summary.end_reason, "csv exhausted (all rows replayed)")
            self.assertEqual(summary.ticks, 30)

    def test_crash_replay_is_deterministic(self):
        config = load_config(ROOT / "config.yaml")
        with tempfile.TemporaryDirectory() as tmp:
            a = run_agent(config, cycles=600, runs_dir=tmp, run_id="a",
                          feed_csv=CRASH_CSV)
            b = run_agent(config, cycles=600, runs_dir=tmp, run_id="b",
                          feed_csv=CRASH_CSV)
            self.assertEqual(a.final_equity, b.final_equity)
            self.assertEqual(a.trades_opened, b.trades_opened)

    def test_seeded_default_unchanged(self):
        # The documented example run still comes from the seeded feed.
        config = load_config(ROOT / "config.yaml")
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_agent(config, cycles=600, runs_dir=tmp, run_id="seeded")
            self.assertEqual(summary.ticks, 420)
            self.assertEqual(summary.trades_opened, 8)
            self.assertEqual(summary.final_equity, 9997.64)


if __name__ == "__main__":
    unittest.main()
