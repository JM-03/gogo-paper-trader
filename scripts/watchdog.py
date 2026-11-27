#!/usr/bin/env python3
"""Separate watchdog process (U27).

Reads the agent's heartbeat (``status.json``, written every tick with
a ``ts`` field) and trips the kill switch — writes the ``KILL`` file
flag in the run directory — if the agent has gone silent for longer
than ``--max-stale`` seconds.

Deliberately independent: stdlib only, no imports from the agent
package, so it still works when the agent process itself is broken
or hung. The file flag is kill layer 1; the loop checks it every tick.

Usage:
    python3 scripts/watchdog.py runs/<run-id> [--max-stale 30] [--loop]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


def read_heartbeat(run_dir: Path) -> float | None:
    """Unix timestamp of the agent's last status write, or None."""
    status_path = run_dir / "status.json"
    if not status_path.exists():
        return None
    try:
        data = json.loads(status_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    ts = data.get("ts")
    return float(ts) if isinstance(ts, (int, float)) else None


def check(run_dir: Path, max_stale: float, now: float | None = None) -> str:
    """One watchdog verdict: "ok" | "stale" | "no-heartbeat".

    "no-heartbeat" means no status file yet — the run may not have
    started; the watchdog does not trip on that (a run that never
    started cannot be hung).
    """
    now = time.time() if now is None else now
    ts = read_heartbeat(run_dir)
    if ts is None:
        return "no-heartbeat"
    return "stale" if now - ts > max_stale else "ok"


def trip(run_dir: Path, reason: str) -> Path:
    """Write the KILL file flag (kill layer 1) and return its path."""
    flag = run_dir / "KILL"
    flag.write_text(f"watchdog: {reason}\n", encoding="utf-8")
    return flag


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="run directory to watch")
    parser.add_argument("--max-stale", type=float, default=30.0,
                        help="seconds of silence before tripping (default 30)")
    parser.add_argument("--loop", action="store_true",
                        help="poll every 5 s until a trip, instead of one check")
    args = parser.parse_args(argv)
    while True:
        verdict = check(args.run_dir, args.max_stale)
        if verdict == "stale":
            flag = trip(args.run_dir, f"no heartbeat for >{args.max_stale:g}s")
            print(f"watchdog: agent silent — kill flag written to {flag}", file=sys.stderr)
            return 1
        if verdict == "no-heartbeat":
            print("watchdog: no heartbeat yet — not tripping", file=sys.stderr)
            return 2
        print("watchdog: agent alive", file=sys.stderr)
        if not args.loop:
            return 0
        time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
