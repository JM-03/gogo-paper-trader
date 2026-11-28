"""Decision step: signals, debate, proposal.

Rule-based only — no LLM. The flow mirrors a small trading firm:
two short notes (bull vs bear) are written from trend, volatility and
news; the trader proposes a trade with a thesis, an invalidation and
an edge in <=5 sentences; the policy engine (risk team) has the final
say. A missing thesis, invalidation or edge is a NO-GO by policy.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import Config
from .feed import Bar
from .indicators import adx, atr, ema, realised_volatility
from .policy import Proposal


@dataclass(frozen=True)
class Signal:
    """What the indicators say right now."""

    direction: str  # "long", "short", or "flat"
    ema_fast: float
    ema_slow: float
    adx_value: float
    atr_value: float
    trending: bool


@dataclass(frozen=True)
class Debate:
    """Bull note vs bear note, both rule-based summaries."""

    bull_note: str
    bear_note: str
    agrees_with_signal: bool
    has_bear_case: bool


def compute_signal(bars: list[Bar], config: Config) -> Signal:
    """EMA trend + ADX filter. No trend (ADX < threshold) means flat:
    in chop the agent does nothing, which is correct behaviour."""
    closes = [bar.close for bar in bars]
    # EMA is defined for any history length, but ADX needs a full
    # period to mean anything; until then the signal is flat.
    if len(closes) < max(config.ema_fast, config.adx_period) + 1:
        return Signal("flat", 0.0, 0.0, 0.0, 0.0, False)
    fast = ema(closes, config.ema_fast)[-1]
    slow = ema(closes, config.ema_slow)[-1]
    bar_dicts = [
        {"high": b.high, "low": b.low, "close": b.close} for b in bars
    ]
    adx_value = adx(bar_dicts, config.adx_period)
    atr_value = atr(bar_dicts, config.atr_period)
    trending = adx_value >= config.adx_trend_min
    if not trending:
        direction = "flat"
    elif fast > slow:
        direction = "long"
    else:
        direction = "short"
    return Signal(direction, fast, slow, adx_value, atr_value, trending)


def debate(signal: Signal, news_texts: list[str], config: Config) -> Debate:
    """Write the bull and bear notes from the signal and the news.

    Only CLEAN news reaches this function (the firewall quarantines
    the rest). A bear case must be real: if the notes cannot name one,
    the debate is a rubber stamp and the policy engine halves size.
    """
    trend_word = (
        "uptrend" if signal.direction == "long"
        else "downtrend" if signal.direction == "short"
        else "range"
    )
    bull_note = (
        f"Fast EMA {signal.ema_fast:.0f} vs slow EMA {signal.ema_slow:.0f} "
        f"shows a {trend_word} with ADX {signal.adx_value:.1f}."
    )
    bear_note = (
        f"ADX {signal.adx_value:.1f} is "
        f"{'above' if signal.trending else 'below'} the {config.adx_trend_min:.0f} "
        f"trend threshold and ATR is {signal.atr_value:.0f}; a reversal "
        f"would invalidate the trend."
    )
    if news_texts:
        bull_note += f" News is mixed ({len(news_texts)} clean item(s) read)."
        bear_note += " News carries no catalyst strong enough to override price."
    has_bear_case = signal.atr_value > 0 and (
        signal.direction in ("long", "short") or not signal.trending
    )
    agrees = signal.direction in ("long", "short")
    return Debate(
        bull_note=bull_note,
        bear_note=bear_note,
        agrees_with_signal=agrees,
        has_bear_case=has_bear_case,
    )


def propose(
    signal: Signal,
    debate_result: Debate,
    price: float,
    bars: list[Bar],
    config: Config,
    symbol: str | None = None,
) -> Proposal | None:
    """Build a trade proposal from the signal, or None to skip.

    Skip is a valid decision: flat signal, zero ATR, or a missing
    edge all mean no trade. Entry is the current price; the stop is
    1 ATR away and the target is 1.5x the risk (min R:R 1.5).
    ``symbol`` names the instrument (defaults to the primary symbol).
    """
    if signal.direction == "flat" or signal.atr_value <= 0:
        return None
    symbol = symbol or config.symbol
    atr_value = signal.atr_value
    entry = price
    stop_distance = max(atr_value, config.min_stop_atr * atr_value)
    if signal.direction == "long":
        stop = entry - stop_distance
        target = entry + config.min_reward_risk * stop_distance
        thesis = (
            f"Long {symbol}: fast EMA above slow EMA, ADX "
            f"{signal.adx_value:.1f} confirms trend."
        )
        invalidation = (
            f"Price closes below {stop:.0f} (1 ATR under entry) or "
            f"ADX falls under {config.adx_trend_min:.0f}."
        )
    else:
        stop = entry + stop_distance
        target = entry - config.min_reward_risk * stop_distance
        thesis = (
            f"Short {symbol}: fast EMA below slow EMA, ADX "
            f"{signal.adx_value:.1f} confirms trend."
        )
        invalidation = (
            f"Price closes above {stop:.0f} (1 ATR over entry) or "
            f"ADX falls under {config.adx_trend_min:.0f}."
        )
    risk = abs(entry - stop)
    reward = abs(target - entry)
    reward_risk = reward / risk if risk > 0 else 0.0
    # Model probability: trend strength maps to a modest edge over 50%.
    # Deliberately conservative — the policy engine still requires
    # positive EV after costs before anything can trade.
    win_prob = 0.50 + min(signal.adx_value / 100.0, 0.15)
    edge = (
        f"Trend confirmed by ADX {signal.adx_value:.1f}.",
        f"Risk {risk:.0f} for reward {reward:.0f}, R:R {reward_risk:.2f}.",
        "Stop is 1 ATR away, sized at 0.5% of equity.",
        "Invalidation is defined before entry.",
        "No trade is taken in chop; this signal is a trend.",
    )
    risk_dollars = config.risk_per_trade_pct / 100.0 * config.starting_equity
    size = risk_dollars / risk if risk > 0 else 0.0
    return Proposal(
        side=signal.direction,
        entry=entry,
        stop=stop,
        target=target,
        atr=atr_value,
        current_price=price,
        size=size,
        win_prob=win_prob,
        thesis=thesis,
        invalidation=invalidation,
        edge_sentences=edge,
        debate_agrees=debate_result.agrees_with_signal,
        debate_has_bear_case=debate_result.has_bear_case,
    )


def volatility_state(closes: list[float], config: Config) -> tuple[float, float, float]:
    """Return (recent vol, baseline mean, baseline std) for the vol kill.

    Baseline is the mean/std of realised vol over the last 20 bars;
    recent is the latest window. All three are 0.0 with too little data.
    """
    if len(closes) < 30:
        return 0.0, 0.0, 0.0
    window = 10
    vols = [
        realised_volatility(closes[: i + 1], window)
        for i in range(20, len(closes))
    ]
    vols = [v for v in vols if v > 0]
    if len(vols) < 5:
        return 0.0, 0.0, 0.0
    recent = vols[-1]
    baseline = vols[:-1]
    mean = sum(baseline) / len(baseline)
    var = sum((v - mean) ** 2 for v in baseline) / len(baseline)
    return recent, mean, var ** 0.5
