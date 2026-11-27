"""Paper broker: virtual money, virtual fills, real accounting.

There is no real broker, no real money, and no code path that can
spend real money. Orders fill at the tick price with a fee
(``fee_bps``) and slippage (``slippage_atr`` of ATR). Every fill is
journaled so the trace and the score module can resolve past calls.
"""

from __future__ import annotations

from dataclasses import dataclass, field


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

    def __post_init__(self) -> None:
        self.cash = self.starting_equity

    def equity(self, price: float) -> float:
        """Mark-to-market equity at ``price``."""
        total = self.cash
        for pos in self.positions:
            if pos.side == "long":
                total += pos.size * (price - pos.entry)
            else:
                total += pos.size * (pos.entry - price)
        return total

    def deployed(self, price: float) -> float:
        """Total notional value currently deployed, in dollars."""
        return sum(pos.size * price for pos in self.positions)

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
    ) -> Fill:
        """Open a position at ``price`` with fee + slippage. The caller
        (policy engine) has already approved size, stop and target.
        """
        if side not in ("long", "short"):
            raise ValueError(f"unknown side: {side!r}")
        if size <= 0:
            raise ValueError("size must be positive")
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
        )
        self.fills.append(fill)
        return fill

    def close_position(
        self, pos: Position, price: float, tick: int, reason: str
    ) -> ClosedTrade:
        """Close one position at ``price`` and journal it.

        Cash model: cash holds starting equity minus fees plus realised
        P&L; open positions are marked to market in :meth:`equity`
        instead of being deducted from cash (no margin model).
        """
        fee = pos.size * price * self.fee_bps / 10000.0
        if pos.side == "long":
            pnl = pos.size * (price - pos.entry) - fee
        else:
            pnl = pos.size * (pos.entry - price) - fee
        self.cash += pnl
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
        return trade

    def close_all(self, price: float, tick: int, reason: str) -> list[ClosedTrade]:
        """Close every open position (kill switch / circuit breaker)."""
        trades = []
        for pos in list(self.positions):
            trades.append(self.close_position(pos, price, tick, reason))
        return trades

    def check_exits(self, high: float, low: float, tick: int) -> list[ClosedTrade]:
        """Close positions whose stop or target was touched by the bar.

        A bar that touches both stop and target in one move counts as a
        loss (stop first): the journal scores it that way too.
        """
        trades = []
        for pos in list(self.positions):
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
