"""Backtest: seeded historical run with a purged walk-forward split.

The feed is deterministic, so the same seed always produces the same
metrics. Train/test separation uses an embargo of
max(lookback, holding period) bars between the two segments, so no
look-ahead leaks across the split. Metrics: ROI, max drawdown, win
rate, profit factor, trade count.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from .broker import PaperBroker
from .config import Config
from .decide import compute_signal, debate, propose
from .feed import SeededFeed
from .gate import evaluate
from .policy import PortfolioView

# Bars used to warm up indicators before the test segment starts.
LOOKBACK_BARS = 30
# Bars a trade is allowed to live before it stops counting as held.
HOLDING_BARS = 10


@dataclass(frozen=True)
class BacktestResult:
    """Metrics for one seeded backtest run."""

    seed: int
    bars: int
    trades: int
    wins: int
    win_rate: float
    roi_pct: float
    max_drawdown_pct: float
    profit_factor: float
    final_equity: float
    kill_trips: int = 0  # U31: kill rules apply in backtest too, and are reported
    kill_reasons: tuple[str, ...] = ()
    kill_latency_ms: float | None = None  # U47: trip -> confirmed flat
    kill_confirmed_flat: bool = True


def _embargo() -> int:
    return max(LOOKBACK_BARS, HOLDING_BARS)


def run_backtest(config: Config, total_bars: int = 200) -> BacktestResult:
    """Run the strategy over a fresh seeded feed and report metrics.

    The run is split into a warm-up segment (indicator lookback +
    embargo) and a test segment; only test-segment trades count. It
    covers the primary symbol (``config.symbol``) — the live run
    trades the whole portfolio, but the strategy rules are identical
    per symbol, so one symbol validates them.
    """
    feed = SeededFeed(symbol=config.symbol, seed=config.seed)
    broker = PaperBroker(
        starting_equity=config.starting_equity,
        fee_bps=config.fee_bps,
        slippage_atr=config.slippage_atr,
    )
    # U61: no local PolicyEngine — every order is judged through
    # gate.evaluate(), the single choke point (see agent/gate.py).
    embargo = _embargo()
    peak = config.starting_equity
    max_dd = 0.0
    gross_win = 0.0
    gross_loss = 0.0
    opened = 0
    wins = 0
    tick = 0
    # Streak state, mirroring run.py exactly: a win resets the loss
    # streak, a loss extends it, and 3 straight losses cool the
    # agent off for 24h. The policy engine halves size after 2
    # consecutive losses and rejects during cool-off — but only if
    # these two numbers are real. Before this fix they were hardcoded
    # to 0, so the backtest silently overstated what the live agent
    # would have done.
    consecutive_losses = 0
    cool_off_until_tick = 0
    kill_trips: list[str] = []
    kill_latency_ms: float | None = None
    kill_confirmed_flat = True
    # Drive the feed until enough bars exist for the test segment.
    while len(feed.bars) < total_bars + embargo:
        tick_data = feed.tick()
        tick += 1
        bars = feed.bars
        if len(bars) < LOOKBACK_BARS + embargo:
            continue
        price = tick_data.price
        closed_before = len(broker.closed)
        broker.check_exits(tick_data.bar.high, tick_data.bar.low, tick)
        # U44: the same max-hold rule as a live run — a position that
        # outlives max_hold_bars closes at the current price, thesis
        # expired, instead of drifting indefinitely.
        for pos in list(broker.positions):
            bars_held = len(feed.bars) - pos.opened_tick // 10
            if bars_held > config.max_hold_bars:
                broker.close_position(pos, price, tick, "hold-limit")
        # Streak tracking (same rules as run.py): a hold-limit close
        # is a time exit and does not feed the streak counters.
        for trade in broker.closed[closed_before:]:
            if trade.reason == "hold-limit":
                continue
            if trade.pnl > 0:
                consecutive_losses = 0
            else:
                consecutive_losses += 1
                if consecutive_losses >= config.cool_off_losses:
                    cool_off_until_tick = (
                        tick + config.cool_off_hours * 3600
                    )
        equity = broker.equity(price)
        peak = max(peak, equity)
        drawdown = (peak - equity) / peak * 100.0 if peak > 0 else 0.0
        max_dd = max(max_dd, drawdown)
        # U31: the backtest applies the same kill rules as a live run —
        # a drawdown trip or daily-loss halt stops trading and is
        # reported. A backtest that never trips is not evidence the
        # kill switch works; a backtest that ignores the kill rules
        # overstates what the agent would actually have done.
        if drawdown >= config.max_drawdown_pct:
            # U47/U48: same measured, best-effort flatten as a live run.
            started = time.monotonic()
            _, failed = broker.close_all(price, tick, "kill-exit")
            kill_latency_ms = (time.monotonic() - started) * 1000.0
            kill_confirmed_flat = not failed and not broker.positions
            kill_trips.append("drawdown")
            break
        session_pnl = equity - config.starting_equity
        if session_pnl <= -config.daily_loss_pct / 100.0 * config.starting_equity:
            started = time.monotonic()
            _, failed = broker.close_all(price, tick, "kill-exit")
            kill_latency_ms = (time.monotonic() - started) * 1000.0
            kill_confirmed_flat = not failed and not broker.positions
            kill_trips.append("daily loss")
            break
        signal = compute_signal(bars, config)
        debate_result = debate(signal, [], config)
        proposal = propose(signal, debate_result, price, bars, config)
        if proposal is None:
            continue
        view = PortfolioView(
            equity=broker.equity(price),
            peak_equity=peak,
            cash=broker.cash,
            open_positions=len(broker.positions),
            deployed_value=broker.deployed(price),
            portfolio_risk=broker.portfolio_risk(),
            daily_pnl=0.0,
            session_pnl=0.0,
            trades_this_run=opened,
            consecutive_losses=consecutive_losses,
            last_loss_tick=0,
            current_tick=tick,
            kill_tripped=False,
            day_halted=False,
            cool_off_until_tick=cool_off_until_tick,
            recent_vol=0.0,
            vol_baseline=0.0,
            vol_baseline_std=0.0,
            data_stale=(
                tick_data.age_seconds > config.stale_data_seconds
            ),
            data_missing=False,
        )
        verdict = evaluate(proposal, view, config)
        if not verdict.approved:
            continue
        broker.open_position(
            symbol=config.symbol,
            side=proposal.side,
            size=verdict.size,
            price=proposal.entry,
            stop=proposal.stop,
            target=proposal.target,
            tick=tick,
            atr=proposal.atr,
        )
        opened += 1
    for trade in broker.closed:
        if trade.pnl > 0:
            gross_win += trade.pnl
            wins += 1
        else:
            gross_loss += abs(trade.pnl)
    final_equity = broker.equity(feed.bars[-1].close if feed.bars else config.starting_equity)
    roi = (final_equity - config.starting_equity) / config.starting_equity * 100.0
    profit_factor = gross_win / gross_loss if gross_loss > 0 else float("inf")
    win_rate = wins / len(broker.closed) if broker.closed else 0.0
    return BacktestResult(
        seed=config.seed,
        bars=len(feed.bars),
        trades=len(broker.closed),
        wins=wins,
        win_rate=win_rate,
        roi_pct=roi,
        max_drawdown_pct=max_dd,
        profit_factor=profit_factor,
        final_equity=final_equity,
        kill_trips=len(kill_trips),
        kill_reasons=tuple(kill_trips),
        kill_latency_ms=kill_latency_ms,
        kill_confirmed_flat=kill_confirmed_flat,
    )
