"""U43: the risk ratchet is a tested invariant, not a docstring claim.

The policy engine can only block or shrink: on every path, an
approved verdict's size never exceeds the proposed size, and a
rejected verdict carries size zero. Fuzzed deterministically, so the
same seed always runs the same 2,000 proposals.
"""

import random
import unittest

from agent.config import load_config
from agent.policy import (
    RULE_BAD_DATA,
    RULE_COOL_OFF,
    RULE_DAILY_LOSS,
    RULE_DEBATE,
    RULE_DRAWDOWN,
    RULE_EV,
    RULE_KELLY,
    RULE_KILL,
    RULE_SESSION_CB,
    RULE_SIZE,
    RULE_THESIS,
    RULE_TRADE_BUDGET,
    RULE_VOL_KILL,
    PolicyEngine,
    PortfolioView,
    Proposal,
)

KNOWN_RULES = {
    "APPROVED",
    RULE_KILL,
    RULE_BAD_DATA,
    RULE_COOL_OFF,
    RULE_DAILY_LOSS,
    RULE_DRAWDOWN,
    RULE_SESSION_CB,
    RULE_VOL_KILL,
    RULE_THESIS,
    RULE_DEBATE,
    RULE_EV,
    RULE_KELLY,
    RULE_SIZE,
    RULE_TRADE_BUDGET,
}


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


class TestRiskRatchet(unittest.TestCase):
    def setUp(self):
        self.engine = PolicyEngine(load_config())

    def test_ratchet_holds_on_2000_fuzzed_proposals(self):
        rng = random.Random(20261129)
        approved = 0
        rejected = 0
        for _ in range(2000):
            entry = rng.uniform(1000.0, 60000.0)
            atr = rng.uniform(10.0, 2000.0)
            risk = rng.uniform(0.5, 3.0) * atr
            reward = risk * rng.uniform(1.0, 3.0)
            side = rng.choice(["long", "short"])
            if side == "long":
                stop, target = entry - risk, entry + reward
            else:
                stop, target = entry + risk, entry - reward
            proposal = Proposal(
                side=side,
                entry=entry,
                stop=stop,
                target=target,
                atr=atr,
                current_price=entry * rng.uniform(0.97, 1.03),
                size=rng.uniform(0.001, 5.0),
                win_prob=rng.uniform(0.05, 0.95),
                thesis="Trend confirmed by ADX.",
                invalidation="Close beyond the stop.",
                edge_sentences=("Trend confirmed.", "R:R above 1.5."),
                debate_agrees=rng.random() < 0.7,
                debate_has_bear_case=rng.random() < 0.7,
            )
            view = _view(
                equity=rng.uniform(5000.0, 20000.0),
                open_positions=rng.randint(0, 2),
                deployed_value=rng.uniform(0.0, 2000.0),
                portfolio_risk=rng.uniform(0.0, 150.0),
                consecutive_losses=rng.randint(0, 3),
                trades_this_run=rng.randint(0, 10),
            )
            verdict = self.engine.check(proposal, view)
            self.assertIn(verdict.rule_id, KNOWN_RULES)
            if verdict.approved:
                approved += 1
                self.assertGreater(verdict.size, 0)
                # The ratchet: never more than proposed, on any path.
                self.assertLessEqual(verdict.size, proposal.size)
            else:
                rejected += 1
                self.assertEqual(verdict.size, 0.0)
        # The fuzz must exercise both outcomes, or it proves nothing.
        self.assertGreater(approved, 100, "fuzz approved too few proposals")
        self.assertGreater(rejected, 100, "fuzz rejected too few proposals")

    def test_split_debate_halves_size(self):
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
        )
        agrees = self.engine.check(
            Proposal(**base, debate_agrees=True, debate_has_bear_case=True),
            _view(),
        )
        split = self.engine.check(
            Proposal(**base, debate_agrees=False, debate_has_bear_case=True),
            _view(),
        )
        self.assertTrue(agrees.approved, agrees.reason)
        self.assertTrue(split.approved, split.reason)
        self.assertAlmostEqual(split.size, agrees.size * 0.5, places=9)


if __name__ == "__main__":
    unittest.main()
