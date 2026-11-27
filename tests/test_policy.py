"""Policy engine tests: every hard limit, approve + reject cases."""

import unittest

from agent.config import Config, load_config
from agent.policy import PolicyEngine, PortfolioView, Proposal


def _proposal(**overrides) -> Proposal:
    base = dict(
        side="long",
        entry=50000.0,
        stop=49000.0,
        target=51500.0,
        atr=1000.0,
        current_price=50000.0,
        size=0.05,
        win_prob=0.60,
        thesis="Long: EMA trend confirmed.",
        invalidation="Close below the stop.",
        edge_sentences=("Trend confirmed by ADX.", "R:R 1.5 at 0.5% risk."),
        debate_agrees=True,
        debate_has_bear_case=True,
    )
    base.update(overrides)
    return Proposal(**base)


def _view(**overrides) -> PortfolioView:
    base = dict(
        equity=10000.0,
        peak_equity=10000.0,
        cash=10000.0,
        open_positions=0,
        deployed_value=0.0,
        portfolio_risk=0.0,
        daily_pnl=0.0,
        session_pnl=0.0,
        trades_this_run=0,
        consecutive_losses=0,
        last_loss_tick=0,
        current_tick=100,
        kill_tripped=False,
        day_halted=False,
        cool_off_until_tick=0,
        recent_vol=0.001,
        vol_baseline=0.001,
        vol_baseline_std=0.0005,
        data_stale=False,
        data_missing=False,
    )
    base.update(overrides)
    return PortfolioView(**base)


class TestPolicyEngine(unittest.TestCase):
    def setUp(self):
        self.engine = PolicyEngine(load_config())

    def test_clean_proposal_approved(self):
        verdict = self.engine.check(_proposal(), _view())
        self.assertTrue(verdict.approved, verdict.reason)
        self.assertEqual(verdict.rule_id, "APPROVED")
        self.assertGreater(verdict.size, 0)

    def test_kill_latched_rejects_everything(self):
        verdict = self.engine.check(_proposal(), _view(kill_tripped=True))
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "KILL_LATCHED")

    def test_stale_data_fails_closed(self):
        verdict = self.engine.check(_proposal(), _view(data_stale=True))
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "BAD_DATA")

    def test_missing_data_fails_closed(self):
        verdict = self.engine.check(_proposal(), _view(data_missing=True))
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "BAD_DATA")

    def test_cool_off_blocks(self):
        verdict = self.engine.check(_proposal(), _view(cool_off_until_tick=200))
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "COOL_OFF")

    def test_daily_loss_halts(self):
        verdict = self.engine.check(_proposal(), _view(day_halted=True))
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "DAILY_LOSS")

    def test_drawdown_kills(self):
        verdict = self.engine.check(_proposal(), _view(equity=9400.0, peak_equity=10000.0))
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "MAX_DRAWDOWN")

    def test_session_circuit_breaker(self):
        verdict = self.engine.check(_proposal(), _view(session_pnl=-600.0))
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "SESSION_CB")

    def test_volatility_kill(self):
        verdict = self.engine.check(
            _proposal(), _view(recent_vol=0.01, vol_baseline=0.001, vol_baseline_std=0.0005)
        )
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "VOL_KILL")

    def test_missing_thesis_rejected(self):
        verdict = self.engine.check(_proposal(thesis="  "), _view())
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "MISSING_THESIS")

    def test_edge_over_five_sentences_rejected(self):
        verdict = self.engine.check(
            _proposal(edge_sentences=tuple(f"Sentence {i}." for i in range(6))), _view()
        )
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "MISSING_THESIS")

    def test_split_debate_halves_size(self):
        full = self.engine.check(_proposal(), _view())
        half = self.engine.check(_proposal(debate_agrees=False), _view())
        self.assertTrue(half.approved)
        self.assertAlmostEqual(half.size, full.size / 2, places=6)

    def test_negative_ev_rejected(self):
        # win_prob 0.4 with R:R 1.5 gives EV 0.4*1.5 - 0.6 = 0.0, minus costs < 0.
        verdict = self.engine.check(_proposal(win_prob=0.40), _view())
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "EV_NEGATIVE")

    def test_low_reward_risk_rejected(self):
        verdict = self.engine.check(_proposal(target=50500.0), _view())
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "EV_NEGATIVE")

    def test_stop_too_close_rejected(self):
        verdict = self.engine.check(_proposal(stop=49800.0), _view())
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "EV_NEGATIVE")

    def test_max_positions_rejects(self):
        verdict = self.engine.check(_proposal(), _view(open_positions=3))
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "SIZE_CAPS")

    def test_trade_budget_exhausted(self):
        verdict = self.engine.check(_proposal(), _view(trades_this_run=20))
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "TRADE_BUDGET")

    def test_portfolio_risk_cap(self):
        # Portfolio risk already at the 2% cap: no room for any size.
        verdict = self.engine.check(_proposal(), _view(portfolio_risk=200.0))
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "SIZE_CAPS")

    def test_deployed_cap(self):
        # Deployed already at the 30% cap: no room for any size.
        verdict = self.engine.check(_proposal(), _view(deployed_value=3000.0))
        self.assertFalse(verdict.approved)
        self.assertEqual(verdict.rule_id, "SIZE_CAPS")

    def test_value_caps_shrink_instead_of_reject(self):
        # A proposal over the 2% position cap is approved at the capped
        # size ($200 notional = 0.004 units at $50,000), not rejected.
        verdict = self.engine.check(_proposal(), _view())
        self.assertTrue(verdict.approved, verdict.reason)
        self.assertAlmostEqual(verdict.size, 0.004, places=6)
        self.assertIn("position cap", verdict.reason)

    def test_config_is_frozen(self):
        config = load_config()
        with self.assertRaises(Exception):
            config.seed = 99  # frozen dataclass: no runtime mutation

    def test_no_limit_raising_path(self):
        # The engine exposes no method that changes a limit.
        self.assertFalse(hasattr(self.engine, "set_limit"))
        self.assertFalse(hasattr(self.engine, "disable_kill"))


if __name__ == "__main__":
    unittest.main()
