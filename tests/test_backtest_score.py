"""Backtest + score + decide + feed tests."""

import unittest
from dataclasses import replace

from agent.backtest import run_backtest
from agent.config import load_config
from agent.decide import compute_signal, debate, propose, volatility_state
from agent.feed import Bar, SeededFeed
from agent.score import Call, Journal


def _bars(n: int, start: float = 50000.0, step: float = 100.0) -> list[Bar]:
    bars = []
    price = start
    for i in range(n):
        price += step
        bars.append(Bar(ts=i, open=price - step, high=price + 50,
                        low=price - 50, close=price, volume=1.0))
    return bars


class TestFeed(unittest.TestCase):
    def test_same_seed_same_path(self):
        a = SeededFeed(seed=7)
        b = SeededFeed(seed=7)
        prices_a = [a.tick().price for _ in range(100)]
        prices_b = [b.tick().price for _ in range(100)]
        self.assertEqual(prices_a, prices_b)

    def test_different_seed_different_path(self):
        a = SeededFeed(seed=7)
        b = SeededFeed(seed=8)
        prices_a = [a.tick().price for _ in range(50)]
        prices_b = [b.tick().price for _ in range(50)]
        self.assertNotEqual(prices_a, prices_b)

    def test_bars_close_every_ten_ticks(self):
        feed = SeededFeed(seed=7)
        for _ in range(25):
            feed.tick()
        self.assertEqual(len(feed.bars), 2)

    def test_regimes_cycle(self):
        feed = SeededFeed(seed=7)
        regimes = {feed.tick().regime for _ in range(300)}
        self.assertIn("trend", regimes)
        self.assertIn("chop", regimes)
        self.assertIn("crash", regimes)


class TestDecide(unittest.TestCase):
    def setUp(self):
        self.config = load_config()

    def test_flat_with_too_few_bars(self):
        signal = compute_signal(_bars(5), self.config)
        self.assertEqual(signal.direction, "flat")

    def test_uptrend_signals_long(self):
        # Strong steady uptrend: fast EMA above slow EMA, ADX high.
        bars = _bars(60, step=150.0)
        signal = compute_signal(bars, self.config)
        self.assertEqual(signal.direction, "long")
        self.assertTrue(signal.trending)

    def test_chop_signals_flat(self):
        bars = []
        price = 50000.0
        for i in range(60):
            price += 20.0 if i % 2 == 0 else -20.0
            bars.append(Bar(ts=i, open=price, high=price + 10,
                            low=price - 10, close=price, volume=1.0))
        signal = compute_signal(bars, self.config)
        self.assertEqual(signal.direction, "flat")

    def test_propose_none_when_flat(self):
        signal = compute_signal(_bars(5), self.config)
        debate_result = debate(signal, [], self.config)
        self.assertIsNone(propose(signal, debate_result, 50000.0, _bars(5), self.config))

    def test_proposal_has_thesis_invalidation_edge(self):
        bars = _bars(60, step=150.0)
        signal = compute_signal(bars, self.config)
        debate_result = debate(signal, [], self.config)
        proposal = propose(signal, debate_result, bars[-1].close, bars, self.config)
        self.assertIsNotNone(proposal)
        assert proposal is not None
        self.assertTrue(proposal.thesis.strip())
        self.assertTrue(proposal.invalidation.strip())
        self.assertTrue(1 <= len(proposal.edge_sentences) <= 5)
        self.assertGreater(proposal.win_prob, 0.5)

    def test_volatility_state_needs_data(self):
        recent, base, std = volatility_state([50000.0] * 5, self.config)
        self.assertEqual((recent, base, std), (0.0, 0.0, 0.0))


class TestBacktest(unittest.TestCase):
    def test_same_seed_same_metrics(self):
        config = load_config()
        a = run_backtest(config, total_bars=120)
        b = run_backtest(config, total_bars=120)
        self.assertEqual(a, b)

    def test_metrics_are_sane(self):
        result = run_backtest(load_config(), total_bars=120)
        self.assertGreaterEqual(result.trades, 0)
        self.assertGreaterEqual(result.win_rate, 0.0)
        self.assertLessEqual(result.win_rate, 1.0)
        self.assertGreaterEqual(result.max_drawdown_pct, 0.0)

    def test_backtest_tracks_loss_streaks(self):
        """v0.2.6 (judge fix #4): the backtest used to pass
        consecutive_losses=0 and cool_off_until_tick=0, so the
        anti-martingale (halve after 2 straight losses) and the
        24h cool-off after 3 straight losses never fired — the
        backtest overstated what the live agent would have done.
        Seed 7 now locks the honest numbers: 17 trades (not 20),
        10 wins, 58.8% win rate, PF 1.93, final equity $10,016.32."""
        cfg = load_config()
        result = run_backtest(cfg)
        self.assertEqual(result.trades, 17)
        self.assertEqual(result.wins, 10)
        self.assertAlmostEqual(result.win_rate, 10 / 17, places=3)
        self.assertAlmostEqual(result.profit_factor, 1.93, places=2)
        self.assertAlmostEqual(result.final_equity, 10016.32, places=2)
        self.assertAlmostEqual(result.roi_pct, 0.16, places=2)

    def test_cool_off_off_restores_trade_count(self):
        """With cool-off disabled (cool_off_losses=99) the seed-7
        backtest opens 20 trades again — the 3 missing trades were
        cut by the cool-off, not by chance. The halving still
        applies, so ROI/PF still differ from the pre-fix numbers
        (+0.05% / 1.28): the two rules are independently real."""
        cfg = load_config()
        result = run_backtest(replace(cfg, cool_off_losses=99))
        self.assertEqual(result.trades, 20)
        self.assertEqual(result.wins, 10)
        self.assertAlmostEqual(result.profit_factor, 1.64, places=2)
        self.assertAlmostEqual(result.final_equity, 10012.30, places=2)

    def test_backtest_applies_drawdown_kill(self):
        # U31: the backtest applies the same kill rules as a live run.
        # Default seed-7 run peaks at ~0.21% drawdown, so a 0.1%
        # limit must trip; the default 5% limit must not.
        tripped = run_backtest(replace(load_config(), max_drawdown_pct=0.1),
                               total_bars=120)
        self.assertGreaterEqual(tripped.kill_trips, 1)
        self.assertIn("drawdown", tripped.kill_reasons)
        calm = run_backtest(load_config(), total_bars=120)
        self.assertEqual(calm.kill_trips, 0)


class TestScore(unittest.TestCase):
    def _bars_dicts(self):
        # Bars: price rises steadily, so a long target-first wins.
        return [
            {"high": 51000 + i * 100, "low": 50000 + i * 100, "close": 50500 + i * 100}
            for i in range(10)
        ]

    def test_target_before_stop_is_win(self):
        call = Call(side="long", entry=50000, stop=49000, target=51000,
                    predicted_prob=0.6, opened_bar=0)
        journal = Journal(calls=[call], bars=self._bars_dicts())
        resolutions = journal.resolutions()
        self.assertEqual(resolutions[0].outcome, "win")

    def test_stop_first_is_loss(self):
        bars = [
            {"high": 50500, "low": 49500, "close": 50000},  # opening bar
            {"high": 50500, "low": 48500, "close": 49000},  # stop touched
            {"high": 52000, "low": 50000, "close": 51500},  # target later
        ]
        call = Call(side="long", entry=50000, stop=49000, target=51000,
                    predicted_prob=0.6, opened_bar=0)
        journal = Journal(calls=[call], bars=bars)
        self.assertEqual(journal.resolutions()[0].outcome, "loss")

    def test_both_in_one_bar_is_loss(self):
        bars = [{"high": 52000, "low": 48000, "close": 50000}]
        # opened_bar=-1 so resolution considers bar 0.
        call = Call(side="long", entry=50000, stop=49000, target=51000,
                    predicted_prob=0.6, opened_bar=-1)
        journal = Journal(calls=[call], bars=bars)
        self.assertEqual(journal.resolutions()[0].outcome, "loss")

    def test_unresolved_when_neither_touched(self):
        bars = [{"high": 50500, "low": 49500, "close": 50000}]
        call = Call(side="long", entry=50000, stop=49000, target=51000,
                    predicted_prob=0.6, opened_bar=-1)
        journal = Journal(calls=[call], bars=bars)
        self.assertEqual(journal.resolutions()[0].outcome, "unresolved")

    def test_calibration_only_scales_down_after_twenty(self):
        bars = self._bars_dicts()
        calls = [
            Call(side="long", entry=50000, stop=49000, target=51000,
                 predicted_prob=0.9, opened_bar=-1)
            for _ in range(10)
        ]
        journal = Journal(calls=calls, bars=bars)
        self.assertEqual(journal.calibration_factor(), 1.0)


if __name__ == "__main__":
    unittest.main()
