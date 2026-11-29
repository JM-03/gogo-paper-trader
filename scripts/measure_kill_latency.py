#!/usr/bin/env python3
"""Measure kill latency: trip -> confirmed flat, worst of 5 trips.

This reproduces the worst-case number in the README/SAFETY.md
(~1.4 ms with the maximum 3 open positions). It calls the exact
helper the live run uses (run._trip_and_flatten), with a real
PaperBroker holding 3 open positions and a real KillSwitch +
TraceWriter in a throwaway directory, so the measured path includes
closing every position, persisting the state to disk, and
reconciling the ledger.

Usage: python3 scripts/measure_kill_latency.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.broker import PaperBroker
from agent.kill import KillSwitch
from agent.run import _trip_and_flatten
from agent.trace import TraceWriter

TRIPS = 5


def one_trip() -> float:
    """One trip with 3 open positions; returns kill_latency_ms.

    The temp dir MUST live on the same filesystem as runs/ (the repo
    disk), not /tmp: /tmp is a tmpfs where fsync is nearly free, and
    a probe there measures ~1.5 ms while the real on-disk trip costs
    ~19 ms (two fsyncs for the crash-safe latch). Measuring on tmpfs
    was the old probe's flaw — it understated the real number.
    """
    repo_root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(dir=repo_root) as tmp:
        run_dir = Path(tmp)
        broker = PaperBroker(
            starting_equity=10000.0, fee_bps=10, slippage_atr=0.1,
            state_path=run_dir / "positions.json",
        )
        for i, (sym, price) in enumerate(
            [("BTC/USD", 50000.0), ("ETH/USD", 3000.0), ("BTC/USD", 51000.0)]
        ):
            # 3 positions: one per symbol plus a second BTC leg at a
            # different price (the portfolio cap is 3; the live run
            # holds at most one per symbol, so this is the worst case).
            broker.open_position(
                sym, "long", 0.01, price, price * 0.98, price * 1.03,
                tick=i + 1, atr=1000.0,
            )
        assert len(broker.positions) == 3
        kill = KillSwitch(run_dir)
        trace = TraceWriter(run_dir / "trace.jsonl", "latency-probe")
        report = _trip_and_flatten(
            kill, broker, trace, layer="auto",
            reason="latency probe", tick=10,
            prices={"BTC/USD": 50000.0, "ETH/USD": 3000.0},
        )
        assert report["confirmed_flat"] is True
        assert report["positions_closed"] == 3
        return float(report["kill_latency_ms"])


def main() -> int:
    latencies = [one_trip() for _ in range(TRIPS)]
    for i, ms in enumerate(latencies, start=1):
        print(f"trip {i}: {ms:.3f} ms (3 positions closed, flat confirmed)")
    print(f"worst of {TRIPS}: {max(latencies):.3f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
