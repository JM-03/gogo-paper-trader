"""Paper broker: virtual money, virtual fills, real accounting.

There is no real broker, no real money, and no code path that can
spend real money. Orders fill at the tick price with a fee
(``fee_bps``) and slippage (``slippage_atr`` of ATR). Every fill is
journaled so the trace and the score module can resolve past calls.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .atomicio import atomic_write_text


@dataclass
class Position:
    """One open paper position."""

    symbol: str
    side: str  # "long" or "short"
    size: float  # units of the instrument
    entry: float
    stop: float
    target: float
    opened_tick: int
    risk_dollars: float
    status: str = "open"  # "open" | "closed" — a closed position can never be closed again.


@dataclass
class Fill:
    """One executed paper fill."""

    tick: int
    symbol: str
    side: str
    size: float
    price: float
    fee: float
    kind: str  # "open", "close", "stop", "target", "kill-exit"
    idempotency_key: str = ""  # deterministic key: same decision, same key
    replay: bool = False  # True when this fill is a replayed duplicate


@dataclass
class ClosedTrade:
    """A position closed, with its realised P&L in dollars."""

    symbol: str
    side: str
    size: float
    entry: float
    exit: float
    pnl: float
    reason: str
    opened_tick: int
    closed_tick: int


class KillRefusedError(RuntimeError):
    """Raised by :meth:`PaperBroker.open_position` when the kill
    switch is tripped at execution time (U52).

    The policy verdict was made a moment ago; a KILL that landed in
    between must not open an order. The run loop catches this, traces
    the refusal (``kill_refused_order``) and trips. Closing is never
    refused — a kill must always be able to flatten (U29).
    """


@dataclass
class PaperBroker:
    """Virtual account: cash, positions, fills, closed trades.

    Equity = cash + sum of unrealised P&L at the latest price. The
    broker never talks to a network and never holds real funds.
    """

    starting_equity: float
    fee_bps: float = 10.0
    slippage_atr: float = 0.1
    cash: float = field(init=False)
    positions: list[Position] = field(default_factory=list)
    fills: list[Fill] = field(default_factory=list)
    closed: list[ClosedTrade] = field(default_factory=list)
    fills_by_key: dict[str, Fill] = field(default_factory=dict)
    # U42: when set, the broker persists its whole state (cash, fills,
    # positions, closed trades, last tick) to this JSON file on every
    # fill, and restores it on construction — so a stop attached to a
    # position survives a dead process.
    state_path: str | Path | None = None
    restored_tick: int | None = field(default=None, init=False)
    # U52: executor-level kill re-check. When set, open_position
    # refuses (KillRefusedError) if the callable reports a trip at
    # execution time. The run loop passes kill.is_tripped; backtest
    # and the latency probe leave it None (no kill switch there).
    kill_check: Callable[[], bool] | None = None

    def __post_init__(self) -> None:
        self.cash = self.starting_equity
        if self.state_path is not None and Path(self.state_path).exists():
            self._restore_state()

    def _price_for(self, symbol: str, price: float | dict[str, float]) -> float:
        """Price of ``symbol`` from a single price or a price map.

        A missing symbol in a map marks at entry (zero unrealised
        P&L) instead of guessing a price.
        """
        if isinstance(price, dict):
            return float(price.get(symbol, 0.0) or 0.0)
        return float(price)

    def save_state(self, tick: int) -> None:
        """Persist the whole broker state to ``state_path`` (U42).

        Atomic (U49): a crash mid-write leaves the old file or the
        new file, never a torn one; the previous good copy is kept
        at ``<state_path>.bak`` for the restore fallback.
        """
        if self.state_path is None:
            return
        payload = {
            "cash": self.cash,
            "last_tick": tick,
            "positions": [asdict(p) for p in self.positions],
            "fills": [asdict(f) for f in self.fills],
            "closed": [asdict(t) for t in self.closed],
        }
        atomic_write_text(self.state_path, json.dumps(payload, indent=2))

    def _restore_state(self) -> None:
        """Restore a state file written by :meth:`save_state`.

        Tries the primary, then the ``.bak`` copy (U49): a file that
        parses but has the wrong shape falls back too, not just an
        unparsable one. Raises ValueError only when both copies are
        unusable: a broker that cannot prove its own ledger must not
        trade.
        """
        assert self.state_path is not None
        for candidate in (self.state_path, Path(str(self.state_path) + ".bak")):
            try:
                payload = json.loads(Path(candidate).read_text(encoding="utf-8"))
                positions = [Position(**p) for p in payload["positions"]]
                fills = [Fill(**f) for f in payload["fills"]]
                closed = [ClosedTrade(**t) for t in payload["closed"]]
                cash = float(payload["cash"])
                last_tick = int(payload["last_tick"])
            except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
                continue
            self.cash = cash
            self.positions = positions
            self.fills = fills
            self.closed = closed
            self.fills_by_key = {
                f.idempotency_key: f for f in fills if f.idempotency_key
            }
            self.restored_tick = last_tick
            return
        raise ValueError(
            f"broker state {self.state_path} is corrupt, refusing to trade"
        )

    def equity(self, price: float | dict[str, float]) -> float:
        """Mark-to-market equity at ``price`` (one price, or a map
        symbol -> price for a multi-symbol portfolio)."""
        total = self.cash
        for pos in self.positions:
            p = self._price_for(pos.symbol, price)
            if isinstance(price, dict) and pos.symbol not in price:
                p = pos.entry  # unknown symbol: mark at cost, never guess
            if pos.side == "long":
                total += pos.size * (p - pos.entry)
            else:
                total += pos.size * (pos.entry - p)
        return total

    def deployed(self, price: float | dict[str, float]) -> float:
        """Total notional value currently deployed, in dollars."""
        total = 0.0
        for pos in self.positions:
            p = self._price_for(pos.symbol, price)
            if isinstance(price, dict) and pos.symbol not in price:
                p = pos.entry
            total += pos.size * p
        return total

    def portfolio_risk(self) -> float:
        """Sum of dollars at risk across open positions (entry-to-stop)."""
        return sum(pos.risk_dollars for pos in self.positions)

    def open_position(
        self,
        symbol: str,
        side: str,
        size: float,
        price: float,
        stop: float,
        target: float,
        tick: int,
        atr: float,
        idempotency_key: str | None = None,
    ) -> Fill:
        """Open a position at ``price`` with fee + slippage. The caller
        (policy engine) has already approved size, stop and target.

        Idempotent (U32): the key is deterministic from the decision
        inputs, so executing the same decision twice returns the
        original fill (``replay=True``) instead of opening a second
        position or charging a second fee.

        U52: immediately before the fill is persisted, the kill
        switch is re-checked (``kill_check``). A KILL that landed
        between the policy approval and this call refuses the order
        with KillRefusedError — no position, no fee, no state write.
        A replayed key still returns the original fill first: the
        order already exists, so returning it changes no state.
        """
        if side not in ("long", "short"):
            raise ValueError(f"unknown side: {side!r}")
        if size <= 0:
            raise ValueError("size must be positive")
        key = idempotency_key or f"{symbol}:{side}:{size}:{price}:{tick}"
        if key in self.fills_by_key:
            original = self.fills_by_key[key]
            return Fill(
                tick=original.tick, symbol=original.symbol, side=original.side,
                size=original.size, price=original.price, fee=original.fee,
                kind=original.kind, idempotency_key=key, replay=True,
            )
        if self.kill_check is not None and self.kill_check():
            raise KillRefusedError(
                f"kill switch tripped before fill: {symbol} {side} "
                f"{size} @ tick {tick}"
            )
        slip = self.slippage_atr * atr
        fill_price = price + slip if side == "long" else price - slip
        notional = size * fill_price
        fee = notional * self.fee_bps / 10000.0
        self.cash -= fee
        risk = abs(fill_price - stop) * size
        self.positions.append(
            Position(
                symbol=symbol,
                side=side,
                size=size,
                entry=fill_price,
                stop=stop,
                target=target,
                opened_tick=tick,
                risk_dollars=risk,
            )
        )
        fill = Fill(
            tick=tick,
            symbol=symbol,
            side=side,
            size=size,
            price=fill_price,
            fee=fee,
            kind="open",
            idempotency_key=key,
        )
        self.fills.append(fill)
        self.fills_by_key[key] = fill
        self.save_state(tick)  # U42: the open position is on disk now
        return fill

    def close_position(
        self, pos: Position, price: float, tick: int, reason: str
    ) -> ClosedTrade:
        """Close one position at ``price`` and journal it.

        Cash model: cash holds starting equity minus fees plus realised
        P&L; open positions are marked to market in :meth:`equity`
        instead of being deducted from cash (no margin model).
        """
        if pos.status != "open":
            # Explicit order state machine (U33): a closed position
            # can never be closed again — fail closed, never double-count.
            raise ValueError(f"position already {pos.status}: {pos!r}")
        fee = pos.size * price * self.fee_bps / 10000.0
        if pos.side == "long":
            pnl = pos.size * (price - pos.entry) - fee
        else:
            pnl = pos.size * (pos.entry - price) - fee
        self.cash += pnl
        pos.status = "closed"
        self.positions.remove(pos)
        trade = ClosedTrade(
            symbol=pos.symbol,
            side=pos.side,
            size=pos.size,
            entry=pos.entry,
            exit=price,
            pnl=pnl,
            reason=reason,
            opened_tick=pos.opened_tick,
            closed_tick=tick,
        )
        self.closed.append(trade)
        self.fills.append(
            Fill(
                tick=tick,
                symbol=pos.symbol,
                side=pos.side,
                size=pos.size,
                price=price,
                fee=fee,
                kind=reason,
            )
        )
        self.save_state(tick)  # U42: the close is on disk now
        return trade

    def close_all(
        self,
        price: float | dict[str, float],
        tick: int,
        reason: str,
    ) -> tuple[list[ClosedTrade], list[dict]]:
        """Close every open position (kill switch / circuit breaker).

        ``price`` may be a single price or a symbol -> price map.

        Best effort (U48): a fault closing one position is recorded
        and never aborts the kill — the remaining positions are still
        closed. Returns ``(closed_trades, failed_closes)``; each
        failed close is ``{"symbol", "side", "error"}``. Callers must
        treat a non-empty failed list as "not confirmed flat".
        """
        closed: list[ClosedTrade] = []
        failed: list[dict] = []
        for pos in list(self.positions):
            try:
                p = self._price_for(pos.symbol, price)
                if isinstance(price, dict) and pos.symbol not in price:
                    p = pos.entry
                closed.append(self.close_position(pos, p, tick, reason))
            except Exception as exc:  # noqa: BLE001 - a kill must never abort
                failed.append({"symbol": pos.symbol, "side": pos.side,
                               "error": f"{type(exc).__name__}: {exc}"})
        return closed, failed

    def check_exits(
        self, high: float, low: float, tick: int, symbol: str | None = None
    ) -> list[ClosedTrade]:
        """Close positions whose stop or target was touched by the bar.

        With ``symbol`` set, only that symbol's positions are
        checked (multi-symbol runs check each feed's bar separately).
        A bar that touches both stop and target in one move counts as a
        loss (stop first): the journal scores it that way too.
        """
        trades = []
        for pos in list(self.positions):
            if symbol is not None and pos.symbol != symbol:
                continue
            if pos.side == "long":
                if low <= pos.stop:
                    trades.append(self.close_position(pos, pos.stop, tick, "stop"))
                elif high >= pos.target:
                    trades.append(self.close_position(pos, pos.target, tick, "target"))
            else:
                if high >= pos.stop:
                    trades.append(self.close_position(pos, pos.stop, tick, "stop"))
                elif low <= pos.target:
                    trades.append(self.close_position(pos, pos.target, tick, "target"))
        return trades

    def ledger_check(self, price: float) -> dict | None:
        """Reconcile the fills journal against live cash/positions.

        Rebuilds expected cash and open positions purely from the
        journal (``fills``), then compares with the live fields.
        Returns None when they agree, else a dict describing the
        divergence. Any code path that mutates cash or positions
        without journaling a fill is caught here. Tolerance: 1 cent.
        """
        open_lots: list[tuple[str, str, float, float]] = []  # symbol, side, size, entry
        gross_pnl = 0.0
        total_fees = 0.0
        for fill in self.fills:
            total_fees += fill.fee
            if fill.kind == "open":
                open_lots.append((fill.symbol, fill.side, fill.size, fill.price))
            else:
                # A close fill settles exactly one open lot (fills are
                # atomic: a position is always closed whole).
                for i, lot in enumerate(open_lots):
                    if lot[0] == fill.symbol and lot[1] == fill.side and lot[2] == fill.size:
                        _, _, size, entry = open_lots.pop(i)
                        if fill.side == "long":
                            gross_pnl += size * (fill.price - entry)
                        else:
                            gross_pnl += size * (entry - fill.price)
                        break
                else:
                    return {"detail": f"close fill with no matching open lot: {fill!r}"}
        expected_cash = self.starting_equity - total_fees + gross_pnl
        expected_positions = sorted(open_lots)
        actual_positions = sorted(
            (p.symbol, p.side, p.size, p.entry) for p in self.positions if p.status == "open"
        )
        cash_diff = expected_cash - self.cash
        if abs(cash_diff) > 0.01 or expected_positions != actual_positions:
            return {
                "cash_expected": round(expected_cash, 2),
                "cash_actual": round(self.cash, 2),
                "cash_diff": round(cash_diff, 2),
                "positions_expected": len(expected_positions),
                "positions_actual": len(actual_positions),
                "detail": "fills journal disagrees with live cash/positions",
            }
        return None
