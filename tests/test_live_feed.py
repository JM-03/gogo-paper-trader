"""Tests for the live paper feed (v0.2.8).

LiveFeed polls real public klines, but every test here uses a stub
fetcher — no test touches the network. The real-network proof is a
short live run whose prices are cross-checked against an independent
curl (see evidence/live-proof.txt).
"""

from __future__ import annotations

import time
import unittest

from agent.feed import CsvFeed, FeedAborted, FeedError, LiveFeed, SeededFeed


def _row(price: float, volume: float = 10.0) -> list:
    """One Binance kline row: only indices 4 (close) and 5 (volume) matter."""
    return [0, str(price), str(price), str(price), str(price),
            str(volume), 0, "0", 0, "0", "0", "0"]


class _RisingFetcher:
    """Each poll returns a slightly higher close; counts its calls."""

    def __init__(self, start: float = 50000.0, step: float = 10.0) -> None:
        self.price = start
        self.step = step
        self.calls = 0
        self.pairs: list[str] = []

    def __call__(self, pair: str) -> list[list]:
        self.calls += 1
        self.pairs.append(pair)
        row = _row(self.price)
        self.price += self.step
        return [row]


def _failing_fetcher(pair: str) -> list[list]:
    """Fallback stub for tests that want every venue to fail (U56:
    without it the default live Coinbase fallback would answer)."""
    raise ConnectionError("all venues down")


class TestLiveFeed(unittest.TestCase):
    def test_pair_mapping(self):
        self.assertEqual(LiveFeed(symbol="BTC/USD").pair, "BTCUSDT")
        self.assertEqual(LiveFeed(symbol="ETH/USD").pair, "ETHUSDT")

    def test_first_tick_fetches_live_price(self):
        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                        fetcher=_RisingFetcher())
        tick = feed.tick()
        self.assertEqual(tick.price, 50000.0)
        self.assertEqual(tick.symbol, "BTC/USD")
        self.assertEqual(tick.regime, "live")
        self.assertEqual(tick.age_seconds, 0.0)

    def test_price_follows_the_fetcher(self):
        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                        fetcher=_RisingFetcher())
        prices = [feed.tick().price for _ in range(3)]
        self.assertEqual(prices, [50000.0, 50010.0, 50020.0])

    def test_bars_close_every_10_ticks(self):
        feed = LiveFeed(symbol="ETH/USD", poll_seconds=0.0,
                        fetcher=_RisingFetcher(start=3000.0))
        for _ in range(25):
            feed.tick()
        self.assertEqual(len(feed.bars), 2)
        self.assertEqual(len(feed.bar_dicts()), 2)
        self.assertEqual(feed.closes(), [feed.bars[0].close, feed.bars[1].close])

    def test_cached_price_between_polls(self):
        fetcher = _RisingFetcher()
        feed = LiveFeed(symbol="BTC/USD", poll_seconds=3600.0, fetcher=fetcher)
        first = feed.tick()
        second = feed.tick()
        self.assertEqual(fetcher.calls, 1)
        self.assertEqual(second.price, first.price)
        self.assertGreaterEqual(second.age_seconds, 0.0)

    def test_fetch_failure_serves_cached_while_fresh(self):
        calls = {"n": 0}

        def flaky(pair: str) -> list[list]:
            calls["n"] += 1
            if calls["n"] == 1:
                return [_row(50000.0)]
            raise ConnectionError("network down")

        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0, fetcher=flaky,
                        fallback_fetcher=_failing_fetcher)
        self.assertEqual(feed.tick().price, 50000.0)
        # Second poll fails, but the cached price is seconds old:
        # served, not invented, and its age is honest.
        tick = feed.tick()
        self.assertEqual(tick.price, 50000.0)
        self.assertGreaterEqual(tick.age_seconds, 0.0)

    def test_fetch_failure_with_no_cache_raises(self):
        def failing(pair: str) -> list[list]:
            raise ConnectionError("network down")

        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0, fetcher=failing,
                        fallback_fetcher=_failing_fetcher)
        with self.assertRaises(FeedError):
            feed.tick()

    def test_fetch_failure_past_staleness_raises(self):
        def flaky(pair: str) -> list[list]:
            if flaky.calls == 0:
                flaky.calls += 1
                return [_row(50000.0)]
            raise ConnectionError("network down")

        flaky.calls = 0  # type: ignore[attr-defined]
        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0, fetcher=flaky,
                        fallback_fetcher=_failing_fetcher)
        self.assertEqual(feed.tick().price, 50000.0)
        # Pretend the last good fetch was 200 s ago: the cached price
        # is too old to vouch for, so the feed refuses to serve it.
        feed._last_fetch_wall = time.time() - 200.0  # noqa: SLF001 - test seam
        with self.assertRaises(FeedError):
            feed.tick()

    def test_malformed_rows_raise(self):
        for bad in ([], [[]], [[0, "1", "1", "1", "not-a-price", "1", 0]],
                    [[0, "1", "1", "1", "-5", "1", 0]]):
            feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                            fetcher=lambda pair, rows=bad: rows,
                            fallback_fetcher=_failing_fetcher)
            with self.assertRaises(FeedError, msg=f"rows={bad!r}"):
                feed.tick()

    def test_malformed_payload_shapes_raise(self):
        """F2 (judge #5): a dict payload or a list-of-dicts payload
        must become FeedError, never a raw KeyError escaping the run
        loop with positions open."""
        for bad in ({"code": -1003, "msg": "banned"},
                    [{"code": -1003, "msg": "banned"}],
                    [[0, "1", "1", "1", "1", "1", 0], {"code": -1003}]):
            feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                            fetcher=lambda pair, rows=bad: rows,
                            fallback_fetcher=_failing_fetcher)
            with self.assertRaises(FeedError, msg=f"rows={bad!r}"):
                feed.tick()

    def test_fallback_serves_when_primary_fails(self):
        """U56: Vision down -> Coinbase serves the tick, source recorded."""
        def failing(pair: str) -> list[list]:
            raise ConnectionError("vision down")

        def coinbase(pair: str) -> list[list]:
            # Newest first: [time, low, high, open, close, volume]
            return [[1795980720, 60271.0, 60307.0, 60300.0, 60298.38, 0.15],
                    [1795980660, 60271.0, 60307.0, 60300.0, 60290.0, 0.2]]

        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                        fetcher=failing, fallback_fetcher=coinbase)
        tick = feed.tick()
        self.assertEqual(tick.price, 60298.38)
        self.assertEqual(tick.source, "coinbase")
        self.assertEqual(feed.fallback_uses, 1)

    def test_fallback_serves_when_primary_malformed(self):
        """U56: Vision returns a dict payload -> Coinbase serves instead."""
        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                        fetcher=lambda pair: {"code": -1003},
                        fallback_fetcher=lambda pair: [
                            [1795980720, 1.0, 2.0, 1.5, 50000.0, 1.0]])
        tick = feed.tick()
        self.assertEqual(tick.price, 50000.0)
        self.assertEqual(tick.source, "coinbase")

    def test_both_venues_down_raises(self):
        """U56: primary AND fallback down -> FeedError, never a raw error."""
        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                        fetcher=lambda pair: (_ for _ in ()).throw(
                            ConnectionError("vision down")),
                        fallback_fetcher=lambda pair: (_ for _ in ()).throw(
                            ConnectionError("coinbase down")))
        with self.assertRaises(FeedError):
            feed.tick()

    def test_both_venues_malformed_raises(self):
        """U56: malformed on both venues -> FeedError (F2 still holds)."""
        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                        fetcher=lambda pair: {"code": -1003},
                        fallback_fetcher=lambda pair: [{"code": -1003}])
        with self.assertRaises(FeedError):
            feed.tick()

    def test_primary_recovers_after_fallback(self):
        """U56: a recovered primary is used again on the next poll."""
        calls = {"n": 0}

        def flaky(pair: str) -> list[list]:
            calls["n"] += 1
            if calls["n"] == 1:
                raise ConnectionError("vision down once")
            return [_row(51000.0)]

        def coinbase(pair: str) -> list[list]:
            return [[1795980720, 1.0, 2.0, 1.5, 50000.0, 1.0]]

        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                        fetcher=flaky, fallback_fetcher=coinbase)
        first = feed.tick()
        self.assertEqual(first.source, "coinbase")
        second = feed.tick()
        self.assertEqual(second.price, 51000.0)
        self.assertEqual(second.source, "binance-vision")
        self.assertEqual(feed.fallback_uses, 1)

    def test_not_replayable_while_offline_feeds_are(self):
        self.assertFalse(LiveFeed(symbol="BTC/USD").replayable)
        self.assertTrue(SeededFeed().replayable)
        csv_feed = CsvFeed.__new__(CsvFeed)  # no file read: class attr only
        self.assertTrue(csv_feed.replayable)


class TestLiveFeedAbort(unittest.TestCase):
    """U58: a STOP pressed mid-poll is seen at the next venue boundary."""

    def test_abort_before_first_venue(self):
        primary = _RisingFetcher()
        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                        fetcher=primary, abort=lambda: True)
        with self.assertRaises(FeedAborted):
            feed.tick()
        self.assertEqual(primary.calls, 0)

    def test_abort_between_venues(self):
        # Primary down, stop seen: the fallback must never be tried.
        fallback = _RisingFetcher()
        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                        fetcher=_failing_fetcher,
                        fallback_fetcher=fallback,
                        abort=lambda: True)
        with self.assertRaises(FeedAborted):
            feed.tick()
        self.assertEqual(fallback.calls, 0)

    def test_no_abort_fetches_normally(self):
        feed = LiveFeed(symbol="BTC/USD", poll_seconds=0.0,
                        fetcher=_RisingFetcher(), abort=lambda: False)
        tick = feed.tick()
        self.assertEqual(tick.price, 50000.0)


if __name__ == "__main__":
    unittest.main()
