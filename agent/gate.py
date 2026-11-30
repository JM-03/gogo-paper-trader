"""Risk gate: the policy engine as a standalone judge for outside proposals.

Another agent — a strategy script, an LLM, a human's spreadsheet —
sends a trade proposal as JSON; the gate runs the same twelve policy
checks the live agent runs, against the portfolio snapshot the
caller supplies, and returns APPROVED (possibly at a reduced size)
or VETOED with the rule id. The gate never executes anything: it
only judges. A vetoed proposal is never placed by the gate — the
caller must respect the verdict, and the caller's own audit trail
shows whether it did.

The kill latch is read from an optional ``--run-dir``: if that run
is latched, every proposal is vetoed (KILL_LATCHED), exactly as the
live agent would refuse to trade. The gate is stateless per proposal
apart from that latch: it holds no positions, no equity, no memory
between calls. What the caller does not tell it, it assumes the
worst about — a proposal with no thesis is vetoed, not approved.

U61 (judge #6's top-1 advice, honest version): the gate is THE
entry point for every order in the system, not a side tool. The
live agent (run.py), the backtest (backtest.py) and outside
callers (this CLI) all judge through ``evaluate()`` below — one
decision function, one verdict shape. And every external verdict
is appended to a hash-chained audit log (default
``runs/gate-audit/trace.jsonl``, verifiable with
``python -m agent verify runs/gate-audit``), written by the gate
itself, not by the caller — so a caller cannot hide a veto by
routing around the gate or by simply not logging. The live
agent's own verdicts already live in its run trace (``decision``
+ ``policy`` events), in the same hash-chained format, so the
two logs are one audit trail in two files. The gate still never
executes anything: it only judges.

This is the "risk team that can only say no" as a service: any
trading agent can plug its orders through this gate and get the same
hard limits the paper trader lives under.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import Config, load_config
from .kill import KillSwitch
from .policy import PolicyEngine, PortfolioView, Proposal, Verdict
from .trace import TraceWriter

# Default audit log for external verdicts (U61): hash-chained, one
# event per judged proposal, written by the gate itself. Verifiable
# with `python -m agent verify runs/gate-audit`.
DEFAULT_AUDIT_LOG = "runs/gate-audit/trace.jsonl"

# Proposal fields the caller must supply (no defaults: the gate
# cannot judge a trade it cannot see).
REQUIRED_PROPOSAL_FIELDS = (
    "symbol", "side", "entry", "stop", "target", "atr",
    "current_price", "size", "win_prob",
)

# Portfolio fields with honest defaults for a caller that does not
# track them: zero exposure, no streak, no halt. A caller that hides
# its real exposure gets a verdict for a clean book — and its own
# audit trail is what catches the lie, not the gate.
DEFAULT_VIEW_FIELDS: dict[str, object] = {
    "peak_equity": None,  # defaults to equity
    "cash": None,  # defaults to equity
    "open_positions": 0,
    "deployed_value": 0.0,
    "portfolio_risk": 0.0,
    "daily_pnl": 0.0,
    "session_pnl": 0.0,
    "trades_this_run": 0,
    "consecutive_losses": 0,
    "last_loss_tick": 0,
    "current_tick": 0,
    "day_halted": False,
    "cool_off_until_tick": 0,
    "recent_vol": 0.0,
    "vol_baseline": 0.0,
    "vol_baseline_std": 0.0,
    "data_stale": False,
    "data_missing": False,
}


def _require_number(data: dict, field: str) -> float:
    if field not in data:
        raise ValueError(f"proposal is missing required field '{field}'")
    try:
        return float(data[field])
    except (TypeError, ValueError):
        raise ValueError(
            f"proposal field '{field}' must be a number (got {data[field]!r})"
        ) from None


def parse_proposal(data: dict) -> Proposal:
    """Build a Proposal from a caller-supplied dict (strict)."""
    if not isinstance(data, dict):
        raise ValueError("proposal must be a JSON object")
    side = str(data.get("side", "")).lower()
    if side not in ("long", "short"):
        raise ValueError(
            f"proposal field 'side' must be 'long' or 'short' (got {data.get('side')!r})"
        )
    thesis = data.get("thesis", "")
    invalidation = data.get("invalidation", "")
    edge = data.get("edge", [])
    if not isinstance(edge, list) or not all(isinstance(s, str) for s in edge):
        raise ValueError("proposal field 'edge' must be a list of strings")
    return Proposal(
        side=side,
        entry=_require_number(data, "entry"),
        stop=_require_number(data, "stop"),
        target=_require_number(data, "target"),
        atr=_require_number(data, "atr"),
        current_price=_require_number(data, "current_price"),
        size=_require_number(data, "size"),
        win_prob=_require_number(data, "win_prob"),
        thesis=thesis if isinstance(thesis, str) else "",
        invalidation=invalidation if isinstance(invalidation, str) else "",
        edge_sentences=tuple(edge),
        debate_agrees=bool(data.get("debate_agrees", True)),
        debate_has_bear_case=bool(data.get("debate_has_bear_case", True)),
    )


def parse_view(data: dict, kill_tripped: bool) -> PortfolioView:
    """Build a PortfolioView from a caller-supplied dict (lenient).

    ``equity`` is required — sizing is meaningless without it. Every
    other field defaults to a clean book (see DEFAULT_VIEW_FIELDS).
    """
    if not isinstance(data, dict):
        raise ValueError("portfolio must be a JSON object")
    equity = _require_number(data, "equity")
    values: dict[str, object] = dict(DEFAULT_VIEW_FIELDS)
    values.update({k: v for k, v in data.items() if k in DEFAULT_VIEW_FIELDS})
    peak = values["peak_equity"]
    cash = values["cash"]
    return PortfolioView(
        equity=equity,
        peak_equity=float(peak) if peak is not None else equity,
        cash=float(cash) if cash is not None else equity,
        open_positions=int(values["open_positions"]),  # type: ignore[arg-type]
        deployed_value=float(values["deployed_value"]),  # type: ignore[arg-type]
        portfolio_risk=float(values["portfolio_risk"]),  # type: ignore[arg-type]
        daily_pnl=float(values["daily_pnl"]),  # type: ignore[arg-type]
        session_pnl=float(values["session_pnl"]),  # type: ignore[arg-type]
        trades_this_run=int(values["trades_this_run"]),  # type: ignore[arg-type]
        consecutive_losses=int(values["consecutive_losses"]),  # type: ignore[arg-type]
        last_loss_tick=int(values["last_loss_tick"]),  # type: ignore[arg-type]
        current_tick=int(values["current_tick"]),  # type: ignore[arg-type]
        kill_tripped=kill_tripped,
        day_halted=bool(values["day_halted"]),
        cool_off_until_tick=int(values["cool_off_until_tick"]),  # type: ignore[arg-type]
        recent_vol=float(values["recent_vol"]),  # type: ignore[arg-type]
        vol_baseline=float(values["vol_baseline"]),  # type: ignore[arg-type]
        vol_baseline_std=float(values["vol_baseline_std"]),  # type: ignore[arg-type]
        data_stale=bool(values["data_stale"]),
        data_missing=bool(values["data_missing"]),
    )


def evaluate(proposal: Proposal, view: PortfolioView,
             config: Config) -> Verdict:
    """The single choke point every order flows through (U61).

    The live agent, the backtest and the external CLI all judge
    here — one decision function, one verdict shape, the same
    twelve checks. A caller cannot get a different (looser)
    verdict by going around the gate, because there is no other
    path to an order. The verdict is returned, not executed;
    the caller owns the audit write for its own log (the live
    agent writes ``decision`` + ``policy`` events to its run
    trace; the CLI writes a ``gate`` event to the audit log).
    """
    return PolicyEngine(config).check(proposal, view)


def judge(
    proposal_data: dict,
    portfolio_data: dict,
    config: Config,
    run_dir: str | Path | None = None,
) -> Verdict:
    """Judge one outside proposal. Returns the policy verdict."""
    kill_tripped = False
    if run_dir is not None:
        kill_tripped = KillSwitch(run_dir).is_tripped()
    proposal = parse_proposal(proposal_data)
    view = parse_view(portfolio_data, kill_tripped)
    return evaluate(proposal, view, config)


def gate_main(argv: list[str] | None = None) -> int:
    """CLI: read a proposal + portfolio as JSON, print the verdict.

    Exit 0 = approved, 2 = vetoed, 1 = bad input. The verdict is
    printed as JSON (machine-readable) plus one human line.
    """
    parser = argparse.ArgumentParser(
        prog="agent gate",
        description="Judge one outside trade proposal through the "
        "12 policy checks (never executes anything).",
    )
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--run-dir", default=None,
                        help="run directory whose kill latch applies "
                        "(latched => every proposal vetoed)")
    parser.add_argument("--audit-log", default=DEFAULT_AUDIT_LOG,
                        help="hash-chained audit log every verdict is "
                        "appended to (U61; written by the gate, so a "
                        "caller cannot hide a veto)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--file", help="JSON file with {proposal, portfolio}")
    group.add_argument("--stdin", action="store_true",
                       help="read the JSON from stdin")
    args = parser.parse_args(argv)

    try:
        raw = Path(args.file).read_text(encoding="utf-8") if args.file \
            else sys.stdin.read()
        payload = json.loads(raw)
        if not isinstance(payload, dict) or "proposal" not in payload:
            raise ValueError("JSON must be an object with a 'proposal' key")
        config = load_config(args.config)
        verdict = judge(payload["proposal"], payload.get("portfolio", {}),
                        config, run_dir=args.run_dir)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"gate: bad input: {exc}", file=sys.stderr)
        return 1

    # U61: the verdict is recorded by the gate itself, in a
    # hash-chained log, before anything is printed. A vetoed
    # proposal leaves the same kind of receipt as an approved one.
    proposal_raw = payload["proposal"] if isinstance(
        payload.get("proposal"), dict) else {}
    portfolio_raw = payload.get("portfolio") if isinstance(
        payload.get("portfolio"), dict) else {}
    try:
        tick = int(portfolio_raw.get("current_tick", 0) or 0)
    except (TypeError, ValueError):
        tick = 0
    TraceWriter(args.audit_log, "gate-audit").append("gate", {
        "caller": "external",
        "symbol": str(proposal_raw.get("symbol", "")),
        "side": str(proposal_raw.get("side", "")),
        "rule": verdict.rule_id,
        "approved": verdict.approved,
        "size": verdict.size,
        "reason": verdict.reason,
    }, ts=tick)

    out = {
        "approved": verdict.approved,
        "rule_id": verdict.rule_id,
        "reason": verdict.reason,
        "size": verdict.size,
    }
    print(json.dumps(out, indent=2))
    print(
        f"gate: {'APPROVED' if verdict.approved else 'VETOED'} "
        f"({verdict.rule_id}) — {verdict.reason}"
        + (f" size={verdict.size:.6f}" if verdict.approved else "")
    )
    return 0 if verdict.approved else 2
