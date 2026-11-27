"""Technical indicators, pure functions over price bars.

No I/O, no state: every function takes plain lists and returns plain
numbers, so each one is trivially unit-testable and reproducible.
"""

from __future__ import annotations

import math


def ema(prices: list[float], period: int) -> list[float]:
    """Exponential moving average, seeded with the first price."""
    if not prices or period < 1:
        raise ValueError("ema needs a non-empty price list and period >= 1")
    alpha = 2.0 / (period + 1)
    out: list[float] = [prices[0]]
    for price in prices[1:]:
        out.append(alpha * price + (1.0 - alpha) * out[-1])
    return out


def atr(bars: list[dict[str, float]], period: int) -> float:
    """Average True Range (Wilder smoothing) over the last ``period`` bars.

    Each bar needs ``high``, ``low`` and ``close`` keys. Returns 0.0
    when there are too few bars to compute a value.
    """
    if len(bars) < 2 or period < 1:
        return 0.0
    trs: list[float] = []
    for prev, bar in zip(bars, bars[1:]):
        trs.append(
            max(
                bar["high"] - bar["low"],
                abs(bar["high"] - prev["close"]),
                abs(bar["low"] - prev["close"]),
            )
        )
    if not trs:
        return 0.0
    window = trs[-period:]
    return sum(window) / len(window)


def adx(bars: list[dict[str, float]], period: int) -> float:
    """Average Directional Index (Wilder), 0-100. Above 20 = trending.

    Returns 0.0 when there are too few bars. Implemented from the
    standard +DM / -DM / TR smoothing so the value matches textbook
    definitions; the strategy only needs the 20 threshold, not an
    exchange-grade decimal.
    """
    if len(bars) < period + 1 or period < 1:
        return 0.0
    plus_dm: list[float] = []
    minus_dm: list[float] = []
    trs: list[float] = []
    for prev, bar in zip(bars, bars[1:]):
        up = bar["high"] - prev["high"]
        down = prev["low"] - bar["low"]
        plus_dm.append(up if up > down and up > 0 else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)
        trs.append(
            max(
                bar["high"] - bar["low"],
                abs(bar["high"] - prev["close"]),
                abs(bar["low"] - prev["close"]),
            )
        )

    def _wilder(values: list[float]) -> list[float]:
        out = [sum(values[:period])]
        for value in values[period:]:
            out.append(out[-1] - out[-1] / period + value)
        return out

    tr_s = _wilder(trs)
    plus_s = _wilder(plus_dm)
    minus_s = _wilder(minus_dm)
    dx: list[float] = []
    for tr, plus, minus in zip(tr_s, plus_s, minus_s):
        if tr == 0:
            dx.append(0.0)
            continue
        plus_di = 100.0 * plus / tr
        minus_di = 100.0 * minus / tr
        denom = plus_di + minus_di
        dx.append(0.0 if denom == 0 else 100.0 * abs(plus_di - minus_di) / denom)
    if not dx:
        return 0.0
    window = dx[-period:]
    return sum(window) / len(window)


def realised_volatility(closes: list[float], window: int) -> float:
    """Annualised-free realised volatility: std of log returns, per bar.

    Returns 0.0 when there are too few closes. Used by the volatility
    kill switch, which compares the latest value against its own
    recent baseline in standard deviations.
    """
    if len(closes) < window + 1 or window < 2:
        return 0.0
    rets = [
        math.log(closes[i] / closes[i - 1])
        for i in range(1, len(closes))
        if closes[i - 1] > 0 and closes[i] > 0
    ]
    recent = rets[-window:]
    if len(recent) < 2:
        return 0.0
    mean = sum(recent) / len(recent)
    var = sum((r - mean) ** 2 for r in recent) / (len(recent) - 1)
    return math.sqrt(var)


def kelly_fraction(win_prob: float, win_payoff_r: float, loss_payoff_r: float) -> float:
    """Kelly fraction for a bet paying ``win_payoff_r`` R on a win and
    losing ``loss_payoff_r`` R on a loss. Returns 0.0 (never negative)
    when the edge is absent: a negative Kelly is a NO-GO, not a short.
    """
    if not 0.0 < win_prob < 1.0 or win_payoff_r <= 0 or loss_payoff_r <= 0:
        return 0.0
    edge = win_prob * win_payoff_r - (1.0 - win_prob) * loss_payoff_r
    if edge <= 0:
        return 0.0
    return edge / (win_payoff_r * loss_payoff_r)
