"""Example external agent: a strategy that asks Gogo's gate before trading.

This is NOT part of the agent. It is a separate, deliberately naive
strategy (fixed rules, no risk sense of its own) that proposes three
trades and submits each one to the risk gate (``agent.gate.judge``)
before it would execute anything:

1. a sensible long with a thesis, invalidation and edge;
2. the same trade at 10x the size — the gate must shrink it to the caps;
3. a trade with no thesis at all — the gate must veto it outright.

Run it from the repo root (no key, no network, no money)::

    python3 examples/external_agent.py

The point is the interface, not the strategy: any trading agent can
plug its proposals through this gate and get the same twelve hard
checks the paper trader lives under. A vetoed proposal is never
placed — the gate only judges, and this script prints the verdicts
instead of executing anything.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.config import load_config  # noqa: E402
from agent.gate import judge  # noqa: E402

PORTFOLIO = {"equity": 10000.0}

SENSIBLE = {
    "symbol": "BTC/USD",
    "side": "long",
    "entry": 50000.0,
    "stop": 49000.0,
    "target": 51500.0,
    "atr": 800.0,
    "current_price": 50000.0,
    "size": 0.002,
    "win_prob": 0.55,
    "thesis": "EMA fast above slow, ADX 24, pullback to support.",
    "invalidation": "Daily close below 49,000 breaks the setup.",
    "edge": ["Trend + momentum agree on the 15m bars."],
    "debate_agrees": True,
    "debate_has_bear_case": True,
}


def main() -> int:
    config = load_config("config.yaml")
    proposals = [
        ("1. sensible long", SENSIBLE),
        ("2. same trade, 10x size", {**SENSIBLE, "size": 0.02}),
        ("3. no thesis at all", {**SENSIBLE, "thesis": "", "invalidation": "", "edge": []}),
    ]
    print("external agent: 3 proposals -> Gogo risk gate")
    for name, proposal in proposals:
        verdict = judge(proposal, PORTFOLIO, config)
        size_note = (
            f" requested={proposal['size']:.6f} -> approved={verdict.size:.6f}"
            if verdict.approved else ""
        )
        print(
            f"  {name}: {'APPROVED' if verdict.approved else 'VETOED'} "
            f"({verdict.rule_id}) — {verdict.reason}{size_note}"
        )
    print("gate never executes: a vetoed proposal is simply not placed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
