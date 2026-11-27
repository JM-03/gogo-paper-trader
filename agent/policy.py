"""Policy engine (the risk team): every order is checked here, in code.

No LLM is ever in this path. ``check`` runs the twelve hard checks in
a fixed order and returns the first rejection (or approval). A
rejected order is logged with the rule id that rejected it. The
engine can only block or shrink — there is no code path that raises a
limit or disables the kill switch.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import Config


@dataclass(frozen=True)
class Proposal:
    """A trade the decision step wants to place."""

    side: str  # "long" or "short"
    entry: float
    stop: float
    target: float
    atr: float
    current_price: float
    size: float  # units of the instrument
    win_prob: float  # model probability of reaching target before stop
    thesis: str
    invalidation: str
    edge_sentences: tuple[str, ...]
    debate_agrees: bool  # signal and debate point the same way
    debate_has_bear_case: bool


@dataclass
class PortfolioView:
    """Everything the policy engine needs about current state."""

    equity: float
    peak_equity: float
    cash: float
    open_positions: int
    deployed_value: float
    portfolio_risk: float
    daily_pnl: float
    session_pnl: float
    trades_this_run: int
    consecutive_losses: int
    last_loss_tick: int
    current_tick: int
    kill_tripped: bool
    day_halted: bool
    cool_off_until_tick: int
    recent_vol: float
    vol_baseline: float
    vol_baseline_std: float
    data_stale: bool
    data_missing: bool


@dataclass(frozen=True)
class Verdict:
    """Policy outcome: approved (optionally at a reduced size) or not."""

    approved: bool
    rule_id: str
    reason: str
    size: float = 0.0


# Rule ids, in check order. The ids appear in the trace, so a rejected
# order always names the rule that rejected it.
RULE_KILL = "KILL_LATCHED"
RULE_BAD_DATA = "BAD_DATA"
RULE_COOL_OFF = "COOL_OFF"
RULE_DAILY_LOSS = "DAILY_LOSS"
RULE_DRAWDOWN = "MAX_DRAWDOWN"
RULE_SESSION_CB = "SESSION_CB"
RULE_VOL_KILL = "VOL_KILL"
RULE_THESIS = "MISSING_THESIS"
RULE_DEBATE = "DEBATE_SPLIT"
RULE_EV = "EV_NEGATIVE"
RULE_KELLY = "KELLY_ZERO"
RULE_SIZE = "SIZE_CAPS"
RULE_TRADE_BUDGET = "TRADE_BUDGET"


@dataclass
class PolicyEngine:
    """Stateless checker: config in, verdict out."""

    config: Config
    kelly_fraction: float = 0.25

    def check(self, proposal: Proposal, view: PortfolioView) -> Verdict:
        """Run all checks in order; return the first rejection."""
        cfg = self.config

        # 1. Kill latched: reject everything.
        if view.kill_tripped:
            return Verdict(False, RULE_KILL, "kill switch latched")

        # 2. Bad / stale data fails closed: never guess.
        if view.data_missing or view.data_stale:
            return Verdict(False, RULE_BAD_DATA, "entry/stop/target/ATR missing or stale")

        # 3. Cool-off after a losing streak.
        if view.current_tick < view.cool_off_until_tick:
            return Verdict(False, RULE_COOL_OFF, "cool-off after consecutive losses")

        # 4. Daily loss halt; drawdown kill.
        if view.day_halted or view.daily_pnl <= -cfg.daily_loss_pct / 100.0 * cfg.starting_equity:
            return Verdict(False, RULE_DAILY_LOSS, "daily loss limit reached")
        if view.equity <= view.peak_equity * (1.0 - cfg.max_drawdown_pct / 100.0):
            return Verdict(False, RULE_DRAWDOWN, "max drawdown reached")

        # 5. Session circuit breaker.
        if view.session_pnl <= -cfg.session_cb_pct / 100.0 * cfg.starting_equity:
            return Verdict(False, RULE_SESSION_CB, "session loss limit reached")

        # 6. Volatility kill: pause entries when realised vol is far
        # above its own recent baseline.
        if (
            view.vol_baseline_std > 0
            and view.recent_vol > view.vol_baseline + cfg.vol_kill_sigma * view.vol_baseline_std
        ):
            return Verdict(False, RULE_VOL_KILL, "realised vol above kill threshold")

        # 7. Thesis + invalidation + edge must exist.
        if not proposal.thesis.strip() or not proposal.invalidation.strip():
            return Verdict(False, RULE_THESIS, "thesis or invalidation missing")
        if not proposal.edge_sentences or len(proposal.edge_sentences) > 5:
            return Verdict(False, RULE_THESIS, "edge must be 1-5 sentences")

        # 8. Two independent yeses; a split debate or a debate with no
        # real bear case halves the size instead of rejecting. The
        # halving is applied AFTER the caps below, so it always bites.
        size_multiplier = 1.0
        if not proposal.debate_agrees or not proposal.debate_has_bear_case:
            size_multiplier = 0.5

        # 9. EV after costs, R:R, stop distance, entry gap.
        risk = abs(proposal.entry - proposal.stop)
        reward = abs(proposal.target - proposal.entry)
        if risk <= 0 or reward <= 0:
            return Verdict(False, RULE_EV, "risk or reward is not positive")
        reward_risk = reward / risk
        # Tolerance for float noise: propose() builds the target as
        # entry + 1.5 * stop, which can recompute as 1.4999999999.
        if reward_risk < cfg.min_reward_risk - 1e-9:
            return Verdict(False, RULE_EV, f"R:R {reward_risk:.2f} below {cfg.min_reward_risk}")
        if risk < cfg.min_stop_atr * proposal.atr:
            return Verdict(False, RULE_EV, "stop closer than min ATR distance")
        if proposal.current_price > 0:
            gap_pct = abs(proposal.entry - proposal.current_price) / proposal.current_price * 100.0
            if gap_pct > cfg.max_entry_gap_pct:
                return Verdict(False, RULE_EV, f"entry gap {gap_pct:.2f}% above 3%")
        ev_r = proposal.win_prob * reward_risk - (1.0 - proposal.win_prob) * 1.0
        ev_r -= cfg.ev_cost_r
        ev_r -= cfg.fee_bps / 10000.0 * proposal.entry / risk
        ev_r -= cfg.slippage_atr * proposal.atr / risk
        if ev_r <= 0:
            return Verdict(False, RULE_EV, f"EV after costs {ev_r:.3f}R is not positive")

        # 10. Sizing: min(0.5%-risk rule, quarter-Kelly). Kelly <= 0 is
        # a NO-GO.
        if proposal.atr <= 0:
            return Verdict(False, RULE_KELLY, "ATR is not positive")
        risk_dollars = cfg.risk_per_trade_pct / 100.0 * view.equity
        size_by_risk = risk_dollars / risk
        kelly = self._kelly(proposal.win_prob, reward_risk)
        if kelly <= 0:
            return Verdict(False, RULE_KELLY, "Kelly fraction is not positive")
        bankroll_fraction = self.kelly_fraction * kelly
        size_by_kelly = view.equity * bankroll_fraction / proposal.entry
        size = min(size_by_risk, size_by_kelly, proposal.size)

        # 11. Caps: shrink the size to fit the value caps (a smaller
        # size is always safe), reject only when no room is left at
        # all. Count caps cannot shrink, so they still reject.
        if view.trades_this_run >= cfg.max_trades_per_run:
            return Verdict(False, RULE_TRADE_BUDGET, "trade budget for this run exhausted")
        if view.open_positions >= cfg.max_positions:
            return Verdict(False, RULE_SIZE, "max open positions reached")
        capped_notes: list[str] = []
        position_room = cfg.max_position_pct / 100.0 * view.equity
        if size * proposal.entry > position_room:
            size = position_room / proposal.entry
            capped_notes.append("position cap")
        deployed_room = cfg.max_deployed_pct / 100.0 * view.equity - view.deployed_value
        if size * proposal.entry > deployed_room:
            size = deployed_room / proposal.entry
            capped_notes.append("deployed cap")
        risk_room = cfg.total_portfolio_risk_pct / 100.0 * view.equity - view.portfolio_risk
        if risk * size > risk_room:
            size = risk_room / risk
            capped_notes.append("portfolio risk cap")
        # Judgement reductions apply last, after the hard caps, so
        # they always reduce the size: split debate, then
        # anti-martingale (halve after 2 consecutive losses).
        size *= size_multiplier
        if view.consecutive_losses >= 2:
            size *= 0.5
        if size <= 0:
            return Verdict(False, RULE_SIZE, "no room under the value caps")

        # 12. A judge (LLM) can only be stricter: the verdict above is
        # the plain-Python floor; any judge rejection would have
        # already returned False before this point.
        reason = "all checks passed"
        if capped_notes:
            reason += f" (size reduced to fit: {', '.join(capped_notes)})"
        return Verdict(True, "APPROVED", reason, size=size)

    @staticmethod
    def _kelly(win_prob: float, reward_risk: float) -> float:
        """Kelly fraction for a 1R loss / reward_risk R win bet."""
        if not 0.0 < win_prob < 1.0 or reward_risk <= 0:
            return 0.0
        edge = win_prob * reward_risk - (1.0 - win_prob)
        if edge <= 0:
            return 0.0
        return edge / reward_risk
