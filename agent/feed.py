"""Simulated market feed: deterministic, seeded, offline by design.

The feed is a random walk with scripted regimes (trend / chop / crash)
so a judge can reproduce any run byte-for-byte from the seed. No
network, no real broker, no real prices: the instrument is simulated
on purpose, and the README says so.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field


@dataclass
class Bar:
    """One completed price bar (OHLC + volume)."""

    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class Tick:
    """One live tick: the latest price plus its bar context."""

    ts: int
    symbol: str
    price: float
    volume: float
    bar: Bar
    regime: str
    age_seconds: float = 0.0


# Regime script: (name, length in ticks, drift per tick, volatility).
# The script repeats, so long runs cycle trend -> chop -> crash -> trend.
REGIMES: tuple[tuple[str, int, float, float], ...] = (
    ("trend", 60, 0.0012, 0.002),
    ("chop", 60, 0.0, 0.001),
    ("crash", 30, -0.004, 0.006),
    ("trend", 60, -0.0012, 0.002),
    ("chop", 60, 0.0, 0.001),
)

START_PRICE = 50000.0
TICK_SECONDS = 1


@dataclass
class SeededFeed:
    """Deterministic price feed for one symbol.

    ``seed`` fixes the whole price path. ``tick()`` advances one step
    and returns the new tick; ``bars`` holds the completed bar history
    the strategy reads.
    """

    symbol: str = "BTC/USD"
    seed: int = 7
    start_price: float = START_PRICE
    _rng: random.Random = field(init=False, repr=False)
    _price: float = field(init=False, repr=False)
    _tick_no: int = field(default=0, init=False, repr=False)
    bars: list[Bar] = field(default_factory=list, init=False)
    _bar_open: float = field(default=START_PRICE, init=False, repr=False)
    _bar_high: float = field(default=START_PRICE, init=False, repr=False)
    _bar_low: float = field(default=START_PRICE, init=False, repr=False)
    _bar_volume: float = field(default=0.0, init=False, repr=False)
    _bar_start_tick: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)
        self._price = self.start_price
        self._bar_open = self.start_price
        self._bar_high = self.start_price
        self._bar_low = self.start_price

    def _regime_at(self, tick_no: int) -> tuple[str, float, float]:
        """Return (name, drift, volatility) for a tick number."""
        total = sum(length for _, length, _, _ in REGIMES)
        pos = tick_no % total
        for name, length, drift, vol in REGIMES:
            if pos < length:
                return name, drift, vol
            pos -= length
        raise AssertionError("unreachable: regime script exhausted")

    def tick(self) -> Tick:
        """Advance one tick and return it. Never raises on bad data:
        the feed is the source of truth, and a malformed tick is a
        caller bug, not feed data — see ``malformed`` in run.py.
        """
        name, drift, vol = self._regime_at(self._tick_no)
        shock = self._rng.gauss(0.0, vol)
        self._price = max(self._price * math.exp(drift + shock), 1.0)
        volume = self._rng.uniform(0.5, 5.0)
        self._bar_high = max(self._bar_high, self._price)
        self._bar_low = min(self._bar_low, self._price)
        self._bar_volume += volume
        self._tick_no += 1
        bar = Bar(
            ts=self._tick_no,
            open=self._bar_open,
            high=self._bar_high,
            low=self._bar_low,
            close=self._price,
            volume=self._bar_volume,
        )
        # A bar closes every 10 ticks; the bar list is what the
        # indicators read, so bars only grow on close.
        if self._tick_no % 10 == 0:
            self.bars.append(bar)
            self._bar_open = self._price
            self._bar_high = self._price
            self._bar_low = self._price
            self._bar_volume = 0.0
            self._bar_start_tick = self._tick_no
        return Tick(
            ts=self._tick_no,
            symbol=self.symbol,
            price=self._price,
            volume=volume,
            bar=bar,
            regime=name,
        )

    def closes(self) -> list[float]:
        """Close prices of completed bars, oldest first."""
        return [bar.close for bar in self.bars]

    def bar_dicts(self) -> list[dict[str, float]]:
        """Bars as plain dicts for the indicator functions."""
        return [
            {
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
            }
            for bar in self.bars
        ]


class FeedExhausted(Exception):
    """Raised by CsvFeed.tick() when every CSV row has been replayed."""


@dataclass
class CsvFeed:
    """Replay a local CSV of historical prices, offline by design.

    File format: header ``ts,<symbol>,<symbol>,...`` (one column per
    symbol, named by the base currency, e.g. ``btc`` for BTC/USD),
    one row per tick, prices are close prices. The whole file is
    validated at load: a bad header, a non-numeric price, or an empty
    file raises ValueError immediately, so a broken CSV can never
    silently feed bad prices into a run.

    Bars close every 10 ticks, exactly like SeededFeed, so the
    strategy, indicators, broker and kill switch see the same bar
    shape whichever feed is in use. When the rows run out, tick()
    raises FeedExhausted and the run ends cleanly ("csv exhausted"),
    never a kill. No network, no API key: the file is read once from
    disk and the agent never leaves the machine.
    """

    symbol: str
    path: str | Path
    start_price: float = field(init=False)
    _rows: list[tuple[int, float]] = field(init=False, repr=False)
    _idx: int = field(default=0, init=False, repr=False)
    _price: float = field(init=False, repr=False)
    _tick_no: int = field(default=0, init=False, repr=False)
    bars: list[Bar] = field(default_factory=list, init=False)
    _bar_open: float = field(init=False, repr=False)
    _bar_high: float = field(init=False, repr=False)
    _bar_low: float = field(init=False, repr=False)
    _bar_volume: float = field(default=0.0, init=False, repr=False)

    def __post_init__(self) -> None:
        import csv

        column = self.symbol.split("/")[0].lower()
        rows: list[tuple[int, float]] = []
        with open(self.path, encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames is None or "ts" not in reader.fieldnames \
                    or column not in reader.fieldnames:
                raise ValueError(
                    f"csv feed {self.path}: header must contain 'ts' and "
                    f"'{column}' (got {reader.fieldnames!r})"
                )
            for line_no, row in enumerate(reader, start=2):
                try:
                    ts = int(row["ts"])
                    price = float(row[column])
                except (TypeError, ValueError):
                    raise ValueError(
                        f"csv feed {self.path}: line {line_no} is not a "
                        f"number (ts={row.get('ts')!r}, {column}="
                        f"{row.get(column)!r})"
                    ) from None
                if price <= 0:
                    raise ValueError(
                        f"csv feed {self.path}: line {line_no} price "
                        f"{price} is not positive"
                    )
                rows.append((ts, price))
        if not rows:
            raise ValueError(f"csv feed {self.path}: no data rows")
        self._rows = rows
        self.start_price = rows[0][1]
        self._price = rows[0][1]
        self._bar_open = rows[0][1]
        self._bar_high = rows[0][1]
        self._bar_low = rows[0][1]

    def tick(self) -> Tick:
        """Advance one row and return it. Raises FeedExhausted at EOF."""
        if self._idx >= len(self._rows):
            raise FeedExhausted(
                f"csv feed {self.path}: all {len(self._rows)} rows replayed"
            )
        ts, price = self._rows[self._idx]
        self._idx += 1
        self._price = price
        volume = 1.0
        self._bar_high = max(self._bar_high, price)
        self._bar_low = min(self._bar_low, price)
        self._tick_no += 1
        bar = Bar(
            ts=ts,
            open=self._bar_open,
            high=self._bar_high,
            low=self._bar_low,
            close=price,
            volume=self._bar_volume + volume,
        )
        if self._tick_no % 10 == 0:
            self.bars.append(bar)
            self._bar_open = price
            self._bar_high = price
            self._bar_low = price
            self._bar_volume = 0.0
        return Tick(
            ts=ts,
            symbol=self.symbol,
            price=price,
            volume=volume,
            bar=bar,
            regime="csv",
        )

    def closes(self) -> list[float]:
        """Close prices of completed bars, oldest first."""
        return [bar.close for bar in self.bars]

    def bar_dicts(self) -> list[dict[str, float]]:
        """Bars as plain dicts for the indicator functions."""
        return [
            {
                "ts": bar.ts,
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": bar.volume,
            }
            for bar in self.bars
        ]
