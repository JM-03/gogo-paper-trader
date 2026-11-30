"""Tests for live-paper runs (v0.2.8).

run_agent with feed_live=True uses stub fetchers (no network): a
rising price series completes a run, a dying feed trips the kill
switch fail-closed, and a live feed is never fast-forwarded on a
crash restart (its past is gone).
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import agent.feed as feed_module
from agent.broker import PaperBroker
from agent.config import load_config
from agent.feed import FeedError, LiveFeed, SeededFeed
from agent.run import _replay_restored, run_agent
from agent.trace import TraceWriter

ROOT = Path(__file__).resolve().parents[1]


def _row(price: float) -> list:
    return [0, str(price), str(price), str(price), str(price),
            "10", 0, "0", 0, "0", "0", "0"]


def _failing_fetcher(pair: str) -> list[list]:
    """Fallback stub that fails: models BOTH venues down (U56)."""
    raise ConnectionError("all venues down")


class _RisingFetcher:
    def __init__(self, start: float = 50000.0, step: float = 10.0) -> None:
        self.price = start
        self.step = step
        self.calls = 0

    def __call__(self, pair: str) -> list[list]:
        self.calls += 1
        row = _row(self.price)
        self.price += self.step
        return [row]


class _FakeClock:
    """Wall time jumps 200 s per read: a cached price goes stale fast."""

    def __init__(self) -> None:
        self.now = 1000.0

    def time(self) -> float:
        self.now += 200.0
        return self.now

    def monotonic(self) -> float:
        return self.now


class TestRunLive(unittest.TestCase):
    def test_live_run_completes_on_rising_prices(self):
        config = load_config(ROOT / "config.yaml")
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_agent(
                config, cycles=30, runs_dir=tmp, run_id="live-test",
                feed_live=True, live_fetcher=_RisingFetcher(),
                live_poll_seconds=0.0,
            )
            self.assertEqual(summary.ticks, 30)
            self.assertEqual(summary.end_reason, "cycles exhausted")
            self.assertFalse(summary.kill_tripped)
            run_dir = Path(tmp) / "live-test"
            start = [
                json.loads(line) for line in
                (run_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()
                if json.loads(line).get("type") == "run_start"
            ]
            self.assertEqual(len(start), 1)
            self.assertEqual(start[0]["data"]["feed"], "live:binance-vision")

    def test_dying_feed_trips_kill_fail_closed(self):
        calls = {"n": 0}

        def flaky(pair: str) -> list[list]:
            calls["n"] += 1
            if calls["n"] == 1:
                return [_row(50000.0)]
            raise ConnectionError("network down")

        config = load_config(ROOT / "config.yaml")
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(feed_module, "time", _FakeClock()):
            summary = run_agent(
                config, cycles=600, runs_dir=tmp, run_id="live-dead",
                feed_live=True, live_fetcher=flaky,
                live_fallback_fetcher=_failing_fetcher,
                live_poll_seconds=0.0,
            )
            self.assertTrue(summary.kill_tripped)
            self.assertIn("live feed down", summary.end_reason)
            run_dir = Path(tmp) / "live-dead"
            kills = [
                json.loads(line) for line in
                (run_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()
                if json.loads(line).get("type") == "kill"
            ]
            self.assertEqual(len(kills), 1)
            self.assertIn("live feed down", kills[0]["data"]["reason"])

    def test_stop_mid_fetch_aborts_at_next_venue(self):
        """U58: a STOP pressed while the live poll is in flight ends
        the run as a kill trip — and the fallback venue is never
        tried after the stop is seen (without U58 the poll would
        complete first and only the next loop-top check would trip).
        """
        from agent.kill import KILL_FILE

        fallback_calls = {"n": 0}

        def fallback(pair: str) -> list[list]:
            fallback_calls["n"] += 1
            return [_row(50000.0)]

        config = load_config(ROOT / "config.yaml")
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "live-abort"

            def primary(pair: str) -> list[list]:
                # BTC's poll writes the KILL flag mid-fetch, as a
                # manual STOP pressed during the live poll would.
                (run_dir / KILL_FILE).write_text(
                    "manual stop\n", encoding="utf-8")
                return [_row(50000.0)]

            summary = run_agent(
                config, cycles=30, runs_dir=tmp, run_id="live-abort",
                feed_live=True, live_fetcher=primary,
                live_fallback_fetcher=fallback,
                live_poll_seconds=0.0,
            )
            self.assertTrue(summary.kill_tripped)
            self.assertEqual(summary.end_reason,
                             "kill switch tripped (file)")
            self.assertEqual(fallback_calls["n"], 0)
            self.assertEqual(summary.trades_opened, 0)
            kills = [
                json.loads(line) for line in
                (run_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()
                if json.loads(line).get("type") == "kill"
            ]
            self.assertEqual(len(kills), 1)
            self.assertEqual(kills[0]["data"]["layer"], "file")

    def test_fallback_keeps_run_alive_when_primary_dies(self):
        """U56: Vision dies after tick 1 but the fallback serves, so
        the run completes instead of tripping — and the trace records
        the venue switch (tick events carry source "coinbase")."""
        calls = {"n": 0}

        def flaky(pair: str) -> list[list]:
            calls["n"] += 1
            if calls["n"] == 1:
                return [_row(50000.0)]
            raise ConnectionError("vision down")

        config = load_config(ROOT / "config.yaml")
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_agent(
                config, cycles=30, runs_dir=tmp, run_id="live-fallback",
                feed_live=True, live_fetcher=flaky,
                live_fallback_fetcher=_RisingFetcher(),
                live_poll_seconds=0.0,
            )
            self.assertEqual(summary.ticks, 30)
            self.assertEqual(summary.end_reason, "cycles exhausted")
            self.assertFalse(summary.kill_tripped)
            run_dir = Path(tmp) / "live-fallback"
            sources = {
                json.loads(line)["data"].get("source")
                for line in
                (run_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()
                if json.loads(line).get("type") == "tick"
            }
            self.assertIn("coinbase", sources)

    def test_replay_skips_non_replayable_feeds(self):
        class _CountingFeed:
            replayable = False

            def __init__(self) -> None:
                self.ticks = 0
                self.bars: list = []

            def tick(self):
                self.ticks += 1

        class _ReplayableFeed(_CountingFeed):
            replayable = True

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "r"
            run_dir.mkdir()
            trace = TraceWriter(run_dir / "trace.jsonl", "r")
            broker = PaperBroker(starting_equity=10000.0)
            live = _CountingFeed()
            seeded = _ReplayableFeed()
            _replay_restored(
                {"BTC/USD": live, "ETH/USD": seeded},
                broker, trace, restored_tick=42,
            )
        self.assertEqual(live.ticks, 0)
        self.assertEqual(seeded.ticks, 42)

    def test_live_feed_never_replays(self):
        self.assertFalse(LiveFeed(symbol="BTC/USD").replayable)
        self.assertTrue(SeededFeed().replayable)


if __name__ == "__main__":
    unittest.main()
