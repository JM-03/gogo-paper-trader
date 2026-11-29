#!/usr/bin/env python3
"""Measure kill latency: trip -> confirmed flat, worst of 5 trips.

Thin wrapper around ``agent.latency_probe`` (the same probe the
``python -m agent kill-latency-probe`` command runs). See that module
for why the probe must run on the repo disk, not /tmp.

Usage: python3 scripts/measure_kill_latency.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.latency_probe import main

if __name__ == "__main__":
    raise SystemExit(main())
