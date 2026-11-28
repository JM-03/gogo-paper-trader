"""Journal scoring: resolve past calls against later bars.

A call is a prediction (target before stop = win). Resolution rules,
kept identical to the broker's exit rules so the score and the P&L
agree:
- Target touched before the stop = win.
- Stop touched first, or both touched in one bar = loss.
- Neither touched within the look-ahead window = unresolved.

After 20 resolved calls, the judge probability is scaled down by
hit rate / mean predicted probability — only ever down. This is
calibration, not optimism.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Call:
    """One recorded prediction to resolve later."""

    side: str  # "long" or "short"
    entry: float
    stop: float
    target: float
    predicted_prob: float
    opened_bar: int
    symbol: str = "BTC/USD"  # which feed's bars resolve this call


@dataclass(frozen=True)
class Resolution:
    """Outcome of resolving one call."""

    call: Call
    outcome: str  # "win", "loss", or "unresolved"
    resolved_bar: int | None


def resolve_call(call: Call, bars: list[dict[str, float]]) -> Resolution:
    """Resolve one call against bars after its opening bar."""
    for idx, bar in enumerate(bars):
        if idx <= call.opened_bar:
            continue
        high, low = bar["high"], bar["low"]
        if call.side == "long":
            stop_hit = low <= call.stop
            target_hit = high >= call.target
        else:
            stop_hit = high >= call.stop
            target_hit = low <= call.target
        if stop_hit and target_hit:
            return Resolution(call, "loss", idx)  # both in one bar = loss
        if stop_hit:
            return Resolution(call, "loss", idx)
        if target_hit:
            return Resolution(call, "win", idx)
    return Resolution(call, "unresolved", None)


@dataclass
class Journal:
    """Resolved-call history with hit rate and calibration."""

    calls: list[Call]
    bars: list[dict[str, float]]

    def resolutions(self) -> list[Resolution]:
        """Resolve every call recorded so far."""
        return [resolve_call(call, self.bars) for call in self.calls]

    def hit_rate(self) -> float:
        """Wins / resolved calls, 0.0 when nothing is resolved yet."""
        resolved = [r for r in self.resolutions() if r.outcome != "unresolved"]
        if not resolved:
            return 0.0
        wins = sum(1 for r in resolved if r.outcome == "win")
        return wins / len(resolved)

    def mean_predicted_prob(self) -> float:
        """Mean predicted probability over resolved calls."""
        resolved = [r for r in self.resolutions() if r.outcome != "unresolved"]
        if not resolved:
            return 0.0
        return sum(r.call.predicted_prob for r in resolved) / len(resolved)

    def calibration_factor(self) -> float:
        """Scale-down for judge probabilities after 20 resolved calls.

        Returns 1.0 before 20 resolved calls (not enough data), and
        min(1.0, hit_rate / mean_predicted_prob) after — only ever
        down, never up.
        """
        resolved = [r for r in self.resolutions() if r.outcome != "unresolved"]
        if len(resolved) < 20:
            return 1.0
        mean_pred = self.mean_predicted_prob()
        if mean_pred <= 0:
            return 1.0
        return min(1.0, self.hit_rate() / mean_pred)
