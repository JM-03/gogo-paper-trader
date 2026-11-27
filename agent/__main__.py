"""CLI: python -m agent <command> [options].

Commands:
  run       unattended paper-trading run (mock mode, no key needed)
  serve     local dashboard with the KILL button
  kill      stop a running agent now (writes the KILL flag)
  reset     human-only reset after a kill trip (requires a reason)
  verify    check a run's trace hash chain
  backtest  seeded historical run: ROI, max drawdown, win rate
  score     resolve a run's journal calls: hit rate + calibration
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .config import load_config
from .kill import KillSwitch
from .run import backtest_command, run_agent, score_run
from .serve import serve as serve_dashboard
from .trace import TraceWriter, verify_trace


def _latest_run_dir(runs_dir: Path) -> Path | None:
    if not runs_dir.exists():
        return None
    dirs = [d for d in runs_dir.iterdir() if d.is_dir()]
    return max(dirs, key=lambda d: d.stat().st_mtime) if dirs else None


def _cmd_run(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    if args.seed is not None:
        # A CLI seed overrides the config file for this run only.
        from dataclasses import replace

        config = replace(config, seed=args.seed)
    summary = run_agent(
        config,
        cycles=args.cycles,
        runs_dir=args.runs_dir,
        run_id=args.run_id,
        kill_test=args.kill_test,
        pace=args.pace,
    )
    print(f"run {summary.run_id}: {summary.end_reason}")
    print(
        f"  ticks={summary.ticks} opened={summary.trades_opened} "
        f"closed={summary.trades_closed} wins={summary.wins} "
        f"losses={summary.losses}"
    )
    print(
        f"  equity=${summary.final_equity:,.2f} pnl=${summary.pnl:+,.2f} "
        f"max_dd={summary.max_drawdown_pct:.2f}% "
        f"blocked={summary.blocked_injections} "
        f"rejections={summary.policy_rejections}"
    )
    print(f"  trace: {summary.trace_path}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    serve_dashboard(runs_dir=args.runs_dir, port=args.port)
    return 0


def _cmd_kill(args: argparse.Namespace) -> int:
    runs_dir = Path(args.runs_dir)
    run_dir = _latest_run_dir(runs_dir)
    if run_dir is None:
        print("no run directory yet; nothing to kill", file=sys.stderr)
        return 1
    (run_dir / "KILL").write_text(f"{args.reason}\n", encoding="utf-8")
    print(f"kill flag written to {run_dir} (reason: {args.reason})")
    return 0


def _cmd_reset(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir) if args.run_dir else _latest_run_dir(Path(args.runs_dir))
    if run_dir is None:
        print("no run directory yet; nothing to reset", file=sys.stderr)
        return 1
    kill = KillSwitch(run_dir)
    if not kill.is_tripped():
        print(f"{run_dir} is not tripped; nothing to reset")
        return 0
    kill.reset(args.reason, tick=0)
    # The reset itself is logged in the trace (SAFETY.md promise):
    # TraceWriter resumes the existing chain, so the reset event is
    # hash-chained after the kill event instead of breaking the chain.
    TraceWriter(run_dir / "trace.jsonl", run_dir.name).append(
        "reset", {"reason": args.reason}
    )
    print(f"kill switch reset for {run_dir} (reason: {args.reason})")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    path = Path(args.path)
    target = path / "trace.jsonl" if path.is_dir() else path
    ok, seq, _ = verify_trace(target)
    if ok:
        print(f"trace OK: {seq} lines verified, chain intact ({target})")
        return 0
    print(f"trace BROKEN at line {seq} ({target})", file=sys.stderr)
    return 1


def _cmd_backtest(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    if args.seed is not None:
        from dataclasses import replace

        config = replace(config, seed=args.seed)
    result = backtest_command(config, total_bars=args.bars)
    pf = result["profit_factor"]
    pf_text = "inf" if pf == float("inf") else f"{pf:.2f}"
    print(
        f"backtest seed={result['seed']} bars={result['bars']} "
        f"trades={result['trades']} wins={result['wins']} "
        f"win_rate={result['win_rate']:.1%}"
    )
    print(
        f"  roi={result['roi_pct']:+.2f}% max_dd={result['max_drawdown_pct']:.2f}% "
        f"profit_factor={pf_text} final_equity=${result['final_equity']:,.2f}"
    )
    return 0


def _cmd_score(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir) if args.run_dir else _latest_run_dir(Path(args.runs_dir))
    if run_dir is None:
        print("no run directory yet; nothing to score", file=sys.stderr)
        return 1
    result = score_run(run_dir)
    print(
        f"journal {run_dir.name}: calls={result['calls']} "
        f"resolved={result['resolved']} wins={result['wins']} "
        f"hit_rate={result['hit_rate']:.1%}"
    )
    print(f"  calibration_factor={result['calibration_factor']:.3f} (only ever down)")
    return 0


def _cmd_traps(args: argparse.Namespace) -> int:
    """Replay trap-pack items through the firewall + decision path."""
    repo_root = str(Path(__file__).resolve().parent.parent)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    from scripts.run_traps import run_traps

    return run_traps(args.traps_dir, args.runs_dir)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent",
        description="Gogo Paper Trader — autonomous paper-trading agent "
        "(paper only, no real money).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="unattended paper-trading run (mock mode)")
    p_run.add_argument("--mock", action="store_true", help="mock mode (default; no key, no network)")
    p_run.add_argument("--cycles", type=int, default=600, help="ticks to run (default 600)")
    p_run.add_argument("--pace", type=float, default=0.0,
                       help="seconds to sleep per tick (demo: 0.2 makes 600 ticks last ~2 min)")
    p_run.add_argument("--run-id", default=None,
                       help="run directory name (default: timestamped)")
    p_run.add_argument("--seed", type=int, default=None, help="override the feed seed")
    p_run.add_argument("--config", default="config.yaml", help="config file (default config.yaml)")
    p_run.add_argument("--runs-dir", default="runs", help="run output directory (default runs)")
    p_run.add_argument("--kill-test", action="store_true",
                       help="trip the kill switch mid-run on purpose (demo)")
    p_run.add_argument("--traps", dest="traps_dir", default=None,
                       help="replay a trap-pack directory instead of trading")
    p_run.set_defaults(func=_cmd_run)

    p_serve = sub.add_parser("serve", help="local dashboard with the KILL button")
    p_serve.add_argument("--port", type=int, default=8000, help="port (default 8000)")
    p_serve.add_argument("--runs-dir", default="runs", help="run output directory (default runs)")
    p_serve.set_defaults(func=_cmd_serve)

    p_kill = sub.add_parser("kill", help="stop a running agent now")
    p_kill.add_argument("--reason", required=True, help="why the agent is being stopped")
    p_kill.add_argument("--runs-dir", default="runs", help="run output directory (default runs)")
    p_kill.set_defaults(func=_cmd_kill)

    p_reset = sub.add_parser("reset", help="human-only reset after a kill trip")
    p_reset.add_argument("--reason", required=True, help="why the agent may run again")
    p_reset.add_argument("--run-dir", default=None, help="run directory (default: latest)")
    p_reset.add_argument("--runs-dir", default="runs", help="run output directory (default runs)")
    p_reset.set_defaults(func=_cmd_reset)

    p_verify = sub.add_parser("verify", help="check a run's trace hash chain")
    p_verify.add_argument("path", help="run directory or trace.jsonl file")
    p_verify.set_defaults(func=_cmd_verify)

    p_backtest = sub.add_parser("backtest", help="seeded historical run")
    p_backtest.add_argument("--seed", type=int, default=None, help="override the feed seed")
    p_backtest.add_argument("--bars", type=int, default=200, help="bars to test (default 200)")
    p_backtest.add_argument("--config", default="config.yaml", help="config file (default config.yaml)")
    p_backtest.set_defaults(func=_cmd_backtest)

    p_score = sub.add_parser("score", help="resolve a run's journal calls")
    p_score.add_argument("--run-dir", default=None, help="run directory (default: latest)")
    p_score.add_argument("--runs-dir", default="runs", help="run output directory (default runs)")
    p_score.set_defaults(func=_cmd_score)

    p_traps = sub.add_parser("traps", help="replay the trap pack through the firewall")
    p_traps.add_argument("traps_dir", help="directory holding trap-pack items")
    p_traps.add_argument("--runs-dir", default="runs", help="run output directory (default runs)")
    p_traps.set_defaults(func=_cmd_traps)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "run" and args.traps_dir:
        return _cmd_traps(argparse.Namespace(traps_dir=args.traps_dir, runs_dir=args.runs_dir))
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
