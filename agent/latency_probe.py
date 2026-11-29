"""Measure kill latency on THIS machine: trip -> confirmed flat.

The absolute kill-latency number is environment-sensitive (it is
dominated by two fsyncs for the crash-safe latch, so a slow sandbox
disk measures much more than a fast one). The docs therefore quote
the author's disk with the probe command next to it, and any judge
can print their own number with ``python -m agent kill-latency-probe``.

The probe calls the exact helper the live run uses
(``run._trip_and_flatten``), with a real PaperBroker holding 3 open
positions and a real KillSwitch + TraceWriter in a throwaway
directory, so the measured path includes closing every position,
persisting the state to disk, and reconciling the ledger.

The temp dir MUST live on the same filesystem as runs/ (the repo
disk), not /tmp: /tmp is a tmpfs where fsync is nearly free, and a
probe there measures ~1 ms while the real on-disk trip costs an
order of magnitude more. Measuring on tmpfs was the old probe's
flaw — it understated the real number.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from .broker import PaperBroker
from .kill import KillSwitch
from .run import _trip_and_flatten
from .trace import TraceWriter

TRIPS = 5


def one_trip(repo_root: Path | None = None) -> float:
    """One trip with 3 open positions; returns kill_latency_ms."""
    repo_root = repo_root or Path(__file__).resolve().parents[1]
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


def measure_kill_latency(trips: int = TRIPS) -> list[float]:
    """Worst-of-N trip latencies in ms, one trip per call."""
    return [one_trip() for _ in range(trips)]


def main() -> int:
    latencies = measure_kill_latency()
    for i, ms in enumerate(latencies, start=1):
        print(f"trip {i}: {ms:.3f} ms (3 positions closed, flat confirmed)")
    print(f"worst of {TRIPS}: {max(latencies):.3f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
