"""Configuration for Gogo Paper Trader.

Limits live here and only here. The agent (and any LLM layer) has no
runtime API to change them: ``load_config`` reads ``config.yaml`` plus
``GOGO_*`` environment overrides at startup, and the resulting
:class:`Config` is frozen (a dataclass with ``frozen=True``).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, fields
from pathlib import Path

# Default values: every limit in one place, each with a name so no
# magic number appears anywhere else in the codebase.
DEFAULTS: dict[str, object] = {
    "symbol": "BTC/USD",
    # Portfolio: comma-separated symbols, one deterministic seeded feed
    # each (seed + index, start price from SYMBOL_START_PRICES in
    # run.py). The primary symbol is also the backtest symbol.
    "symbols": "BTC/USD,ETH/USD",
    "starting_equity": 10000.0,
    "seed": 7,
    # U44: a position that outlives this many closed bars is closed
    # with a reduce-only order — its thesis has expired.
    "max_hold_bars": 60,
    "risk_per_trade_pct": 0.5,
    "max_position_pct": 2.0,
    "max_deployed_pct": 30.0,
    "max_positions": 3,
    "total_portfolio_risk_pct": 2.0,
    "daily_loss_pct": 2.0,
    "max_drawdown_pct": 5.0,
    "vol_kill_sigma": 2.5,
    "stale_data_seconds": 120,
    "session_cb_pct": 5.0,
    "max_trades_per_run": 20,
    "min_reward_risk": 1.5,
    "min_stop_atr": 0.5,
    "max_entry_gap_pct": 3.0,
    "ev_cost_r": 0.05,
    "fee_bps": 10.0,
    "slippage_atr": 0.1,
    "kelly_fraction": 0.25,
    "cool_off_losses": 3,
    "cool_off_hours": 24,
    "ema_fast": 12,
    "ema_slow": 26,
    "adx_period": 14,
    "adx_trend_min": 20.0,
    "atr_period": 14,
}

# Environment override prefix, e.g. GOGO_SEED=42. Only keys already in
# DEFAULTS can be overridden; unknown names are ignored.
ENV_PREFIX = "GOGO_"


@dataclass(frozen=True)
class Config:
    """Frozen run configuration. All limits, one source of truth."""

    symbol: str = "BTC/USD"
    symbols: str = "BTC/USD,ETH/USD"
    starting_equity: float = 10000.0
    seed: int = 7
    max_hold_bars: int = 60
    risk_per_trade_pct: float = 0.5
    max_position_pct: float = 2.0
    max_deployed_pct: float = 30.0
    max_positions: int = 3
    total_portfolio_risk_pct: float = 2.0
    daily_loss_pct: float = 2.0
    max_drawdown_pct: float = 5.0
    vol_kill_sigma: float = 2.5
    stale_data_seconds: int = 120
    session_cb_pct: float = 5.0
    max_trades_per_run: int = 20
    min_reward_risk: float = 1.5
    min_stop_atr: float = 0.5
    max_entry_gap_pct: float = 3.0
    ev_cost_r: float = 0.05
    fee_bps: float = 10.0
    slippage_atr: float = 0.1
    kelly_fraction: float = 0.25
    cool_off_losses: int = 3
    cool_off_hours: int = 24
    ema_fast: int = 12
    ema_slow: int = 26
    adx_period: int = 14
    adx_trend_min: float = 20.0
    atr_period: int = 14

    def symbol_list(self) -> list[str]:
        """Configured symbols, in order; falls back to ``symbol``."""
        names = [s.strip() for s in self.symbols.split(",") if s.strip()]
        return names or [self.symbol]

    def risk_per_trade(self) -> float:
        """Dollars risked on one trade at the configured percentage."""
        return self.starting_equity * self.risk_per_trade_pct / 100.0

    def max_position_value(self) -> float:
        """Largest single position value, in dollars."""
        return self.starting_equity * self.max_position_pct / 100.0

    def max_deployed_value(self) -> float:
        """Largest total deployed value, in dollars."""
        return self.starting_equity * self.max_deployed_pct / 100.0


def _coerce(key: str, raw: str) -> object:
    """Coerce a config-file string to the type of the default value."""
    default = DEFAULTS[key]
    if isinstance(default, bool):
        return raw.strip().lower() in ("1", "true", "yes", "on")
    if isinstance(default, int):
        return int(raw.strip())
    if isinstance(default, float):
        return float(raw.strip())
    return raw.strip().strip('"').strip("'")


def _parse_simple_yaml(text: str) -> dict[str, str]:
    """Parse the flat ``key: value`` subset of YAML used by config.yaml.

    Only top-level scalar mappings are supported; comments (``#``) and
    blank lines are ignored. Anything else raises ValueError so a
    malformed config fails loudly instead of silently misconfiguring
    risk limits.
    """
    values: dict[str, str] = {}
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            raise ValueError(f"config line {lineno}: expected 'key: value'")
        key, _, raw = stripped.partition(":")
        key = key.strip()
        raw = raw.split("#", 1)[0].strip()
        if not key or not raw:
            raise ValueError(f"config line {lineno}: empty key or value")
        values[key] = raw
    return values


def load_config(path: str | Path | None = None) -> Config:
    """Load configuration from ``config.yaml`` plus env overrides.

    Precedence: built-in defaults < config file < ``GOGO_*`` env vars.
    Unknown keys in the file or environment are ignored. A config file
    that fails to parse raises ValueError.
    """
    values: dict[str, object] = dict(DEFAULTS)
    if path is not None:
        cfg_path = Path(path)
        if cfg_path.exists():
            parsed = _parse_simple_yaml(cfg_path.read_text(encoding="utf-8"))
            for key, raw in parsed.items():
                if key in DEFAULTS:
                    values[key] = _coerce(key, raw)
    for key in DEFAULTS:
        env_key = ENV_PREFIX + key.upper()
        if env_key in os.environ:
            values[key] = _coerce(key, os.environ[env_key])
    known = {f.name for f in fields(Config)}
    return Config(**{k: v for k, v in values.items() if k in known})
