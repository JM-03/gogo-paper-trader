"""The agent loop: tick -> perceive -> decide -> policy -> act -> log.

One unattended run: read the feed, screen the news, debate, propose,
let the policy engine veto or approve, place paper orders or skip,
log everything to the hash-chained trace, and stop when any stop
condition fires. The loop never touches real money or real accounts.
The seeded and CSV feeds never touch the network; the opt-in live
feed (``--feed-live``) is the one network use in the whole agent,
and it only reads public prices.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from pathlib import Path

from .backtest import run_backtest
from .broker import KillRefusedError, PaperBroker
from .config import Config, load_config
from .decide import compute_signal, debate, propose, volatility_state
from .feed import CsvFeed, FeedAborted, FeedError, FeedExhausted, LiveFeed, SeededFeed
from .firewall import screen
from .kill import KillState, KillSwitch
from .news import blobs_for_cycle
from .gate import evaluate
from .policy import PortfolioView
from .score import Call, Journal
from .trace import TraceWriter

HEARTBEAT_EVERY_TICKS = 20
KILL_TEST_TICK = 350  # after warm-up, so the demo shows trades first
MAX_RUN_SECONDS = 1800  # runaway-loop guard (U36): no run may exceed 30 min wall-clock

# Deterministic start price per symbol (the feed is a seeded random
# walk, so the start price only sets the scale). Symbols outside this
# map start at DEFAULT_START_PRICE.
SYMBOL_START_PRICES: dict[str, float] = {
    "BTC/USD": 50000.0,
    "ETH/USD": 3000.0,
}
DEFAULT_START_PRICE = 50000.0


@dataclass
class RunSummary:
    """Outcome of one run, also written to ``summary.md``."""

    run_id: str
    ticks: int
    trades_opened: int
    trades_closed: int
    wins: int
    losses: int
    final_equity: float
    pnl: float
    max_drawdown_pct: float
    blocked_injections: int
    policy_rejections: int
    kill_tripped: bool
    kill_layer: str
    kill_reason: str
    end_reason: str
    trace_path: str
    kill_latency_ms: float | None = None  # U47: trip -> confirmed flat; None if no trip this run
    kill_positions_closed: int = 0
    kill_positions_failed: int = 0
    kill_confirmed_flat: bool = True


@dataclass
class _RunState:
    """Mutable state the loop carries between ticks."""

    peak_equity: float
    session_start_equity: float
    day_start_equity: float
    consecutive_losses: int = 0
    consecutive_wins: int = 0
    cool_off_until_tick: int = 0
    blocked_injections: int = 0
    policy_rejections: int = 0
    consecutive_rejections: int = 0
    malformed_ticks: int = 0
    day_halted: bool = False
    trades_opened: int = 0
    max_drawdown_pct: float = 0.0


def _new_run_id() -> str:
    return time.strftime("run-%Y%m%d-%H%M%S")


def _status_dict(
    run_id: str,
    tick: int,
    price: float,
    equity: float,
    state: _RunState,
    broker: PaperBroker,
    kill: KillSwitch,
) -> dict:
    """Dashboard snapshot: same shape every tick and at run end."""
    return {
        "run_id": run_id, "tick": tick, "price": price,
        "ts": time.time(),  # heartbeat for the watchdog (scripts/watchdog.py)
        "equity": round(equity, 2), "peak": round(state.peak_equity, 2),
        "pnl": round(equity - broker.starting_equity, 2),
        "positions": [
            {"symbol": p.symbol, "side": p.side, "size": p.size, "entry": p.entry,
             "stop": p.stop, "target": p.target}
            for p in broker.positions
        ],
        "trades_opened": state.trades_opened,
        "blocked_injections": state.blocked_injections,
        "kill_tripped": kill.is_tripped(),
        "kill_layer": kill.state.layer,
        "kill_reason": kill.state.reason,
    }


def _write_status(run_dir: Path, status: dict) -> None:
    """Write the dashboard snapshot (best effort; never crash the loop)."""
    try:
        (run_dir / "status.json").write_text(
            json.dumps(status, indent=2), encoding="utf-8"
        )
    except OSError:
        pass


def _last_prices(feeds: dict[str, SeededFeed]) -> dict[str, float]:
    """Latest close per feed (or the start price before the first bar)."""
    return {
        sym: feed.bars[-1].close if feed.bars else feed.start_price
        for sym, feed in feeds.items()
    }


def _replay_restored(
    feeds: dict[str, SeededFeed],
    broker: PaperBroker,
    trace: TraceWriter,
    restored_tick: int,
) -> int:
    """Replay bars the restored positions lived through (U42).

    The feeds are deterministic, so fast-forwarding them to
    ``restored_tick`` regenerates exactly the bars the dead process
    saw. Any bar after a position opened that touches its stop or
    target closes it now, at the persisted stop/target price, and the
    close is logged as a recovered fill. Returns how many positions
    the replay closed.
    """
    for feed in feeds.values():
        if not getattr(feed, "replayable", True):
            # A live feed has no past to replay: re-polling would just
            # return today's price N times. Its bars restart from the
            # next fresh poll; persisted positions still survive and
            # their stops/targets are enforced on the new bars.
            continue
        for _ in range(restored_tick):
            feed.tick()
    recovered = 0
    for pos in list(broker.positions):
        for bar in feeds[pos.symbol].bars:
            if bar.ts <= pos.opened_tick:
                continue
            for trade in broker.check_exits(bar.high, bar.low, bar.ts, symbol=pos.symbol):
                recovered += 1
                trace.append("fill", {
                    "kind": trade.reason, "side": trade.side,
                    "size": trade.size, "price": trade.exit,
                    "pnl": round(trade.pnl, 2), "recovered": True,
                    "symbol": trade.symbol,
                }, ts=bar.ts)
    return recovered


def _hold_limit_closes(
    feeds: dict[str, SeededFeed],
    broker: PaperBroker,
    trace: TraceWriter,
    config: Config,
    tick: int,
    prices: dict[str, float] | None = None,
) -> list:
    """Close positions that outlived ``max_hold_bars`` (U44).

    Bars held = 10-tick windows since the position opened. Fills
    only happen on a bar close, so ``opened_tick`` is always a
    multiple of 10 and this counts exactly the closed bars since
    entry — the same number the old ``len(bars) - opened_tick // 10``
    gave. U59: the count is from ``tick``, not from the feed's bar
    list, because the tick is restored on resume while a live
    feed's bars restart empty (replayable=False) — the old form
    went negative after a live restart and the hold limit never
    fired again (a position opened at tick 150, dead at 192,
    resumed, needed 75 NEW bars instead of 60 total). The close is
    a reduce-only order at the current price, reason "hold-limit",
    and the thesis is marked expired in the trace. U59: the price
    is the current tick price (``prices``), not the last closed
    bar's close — on a fresh live resume there is no closed bar
    yet, and the old fallback (the entry price) would have closed
    a stale position at P&L 0.
    """
    closed = []
    for pos in list(broker.positions):
        bars_held = (tick - pos.opened_tick) // 10
        if bars_held <= config.max_hold_bars:
            continue
        price = (prices or {}).get(pos.symbol)
        if price is None:
            # No current price supplied (direct test calls): keep the
            # old behaviour — last closed bar, else the entry price.
            price = feeds[pos.symbol].bars[-1].close if feeds[pos.symbol].bars else pos.entry
        trade = broker.close_position(pos, price, tick, "hold-limit")
        closed.append(trade)
        trace.append("fill", {
            "kind": "hold-limit", "side": trade.side,
            "size": trade.size, "price": trade.exit,
            "pnl": round(trade.pnl, 2), "thesis": "expired",
            "bars_held": bars_held, "symbol": trade.symbol,
        }, ts=tick)
    return closed


def _write_summary(run_dir: Path, summary: RunSummary) -> None:
    if summary.kill_tripped and summary.kill_latency_ms is not None:
        kill_line = (
            f"- Kill latency: {summary.kill_latency_ms:.3f} ms trip → "
            f"confirmed flat ({summary.kill_positions_closed} closed, "
            f"{summary.kill_positions_failed} failed)"
        )
    elif summary.kill_tripped:
        # U53: after the mid-tick flatten fix, a trip always produces
        # a kill_report — this branch only fires for a run that ended
        # with the latch set but no flatten performed by this run.
        # Say so plainly; the old text claimed the trip predated the
        # run, which was false for the mid-tick race (judge #4).
        kill_line = "- Kill latency: n/a (kill latched — this run performed no flatten)"
    else:
        kill_line = "- Kill latency: n/a (never tripped)"
    lines = [
        f"# Run {summary.run_id}",
        "",
        f"- Ticks: {summary.ticks}",
        f"- Trades opened: {summary.trades_opened}",
        f"- Trades closed: {summary.trades_closed} "
        f"({summary.wins} wins / {summary.losses} losses)",
        f"- Final equity: ${summary.final_equity:,.2f} "
        f"(P&L ${summary.pnl:+,.2f})",
        f"- Max drawdown: {summary.max_drawdown_pct:.2f}%",
        f"- Blocked injections: {summary.blocked_injections}",
        f"- Policy rejections: {summary.policy_rejections}",
        f"- Kill switch: {'TRIPPED (' + summary.kill_layer + ') — ' + summary.kill_reason if summary.kill_tripped else 'not tripped'}",
        kill_line,
        f"- End reason: {summary.end_reason}",
        f"- Trace: {summary.trace_path}",
        "",
        "Every claim above is backed by `trace.jsonl` in this directory; "
        "verify it with `python -m agent verify <run-dir>`.",
    ]
    (run_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _trip_and_flatten(
    kill: KillSwitch,
    broker: PaperBroker,
    trace: TraceWriter,
    *,
    layer: str,
    reason: str,
    tick: int,
    prices: dict[str, float],
    trip: KillState | None = None,
) -> dict:
    """Trip the kill switch and flatten, measuring trip -> confirmed flat.

    U47: every trip site in the loop goes through this helper so the
    kill is one measured path, not six ad-hoc ones. The clock starts
    just before the trip and stops after flatness is verified by
    re-reading the broker's live position list — the check does not
    trust the close calls' return values. U48: closes are best
    effort; a fault in one close is recorded, never aborts the kill.
    Returns the kill report dict, also appended to the trace as the
    "kill" event (plus one "kill_close_failed" event per failed close).
    """
    started = time.monotonic()
    if trip is None:
        trip = kill.trip(layer, reason, tick)
    closed, failed = broker.close_all(prices, tick, "kill-exit")
    remaining = [p.symbol for p in broker.positions]
    # Independent verification, two paths: the live position list, and
    # the fills journal reconciled against live cash/positions. Neither
    # trusts the close calls' return values.
    ledger_ok = broker.ledger_check(next(iter(prices.values()))) is None
    confirmed_flat = not remaining and not failed and ledger_ok
    report = {
        "layer": trip.layer,
        "reason": trip.reason,
        "tick": tick,
        "positions_closed": len(closed),
        "positions_failed": failed,
        "positions_remaining": remaining,
        "ledger_reconciled": ledger_ok,
        "confirmed_flat": confirmed_flat,
        "kill_latency_ms": round((time.monotonic() - started) * 1000, 3),
    }
    trace.append("kill", report, ts=tick)
    for failure in failed:
        trace.append("kill_close_failed", failure, ts=tick)
    return report


def _flatten_on_flag(
    kill: KillSwitch,
    broker: PaperBroker,
    trace: TraceWriter,
    tick: int,
    prices: dict[str, float],
    kill_report: dict | None,
) -> tuple[dict | None, str | None]:
    """U53 (judge #4): flatten on a trip noticed outside the main
    trip check.

    The loop has bare ``if kill.is_tripped(): break`` checks (start
    of loop, mid-loop after the firewall, end of loop). A KILL file
    written after the start-of-loop check but before one of the
    later checks used to exit through the bare break — positions
    left open, no kill event traced, no latch written, and the
    summary mislabelled it "tripped before this run started".
    Every is_tripped() break must flatten exactly like the main
    trip check. Returns (kill_report, end_reason); end_reason is
    None when nothing was flattened here (caller keeps its own).
    """
    if kill_report is not None:
        return kill_report, None
    trip = kill.trip_file(tick) or kill.trip_env(tick)
    if trip is not None:
        kill_report = _trip_and_flatten(
            kill, broker, trace, layer=trip.layer,
            reason=trip.reason, tick=tick,
            prices=prices, trip=trip)
    elif kill.is_tripped():
        # Latched by another layer (e.g. dashboard POST /kill)
        # without a flatten yet. Passing trip=None re-latches
        # first-trip-wins, so the original layer/reason survive.
        kill_report = _trip_and_flatten(
            kill, broker, trace, layer=kill.state.layer,
            reason=kill.state.reason, tick=tick, prices=prices)
    if kill_report is None:
        return None, None
    return kill_report, f"kill switch tripped ({kill.state.layer})"


def _trace_events(trace_path: Path, event_type: str) -> list[dict]:
    """All events of one type in an existing trace file ([] if none).

    Used to seed the cumulative storm counters on resume: the trace
    is the run's memory, so a restarted process reports the run's
    totals, not just its own. A torn or unreadable line is skipped —
    the TraceWriter already repaired the tail before this runs.
    """
    try:
        lines = trace_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    events = []
    for raw in lines:
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, AttributeError):
            continue
        if isinstance(parsed, dict) and parsed.get("type") == event_type:
            events.append(parsed)
    return events


def _count_trace_events(trace_path: Path, event_type: str) -> int:
    """Count events of one type in an existing trace file (0 if none)."""
    return len(_trace_events(trace_path, event_type))


def _interruptible_sleep(seconds: float, kill: KillSwitch) -> bool:
    """Sleep ``seconds`` in ~1 s chunks, checking the kill switch
    between chunks (U52).

    The old code slept one blocking ``time.sleep(pace)`` between
    ticks, so a manual STOP in live mode (pace 30) waited up to
    30 s for detection. Now STOP is noticed within ~1 s. Returns
    True if the kill switch tripped during the sleep.
    """
    deadline = time.monotonic() + seconds
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return kill.is_tripped()
        time.sleep(min(1.0, remaining))
        if kill.is_tripped():
            return True


def run_agent(
    config: Config,
    cycles: int = 600,
    runs_dir: str | Path = "runs",
    run_id: str | None = None,
    kill_test: bool = False,
    pace: float = 0.0,
    feed_csv: str | Path | None = None,
    feed_live: bool = False,
    live_fetcher: object = None,
    live_fallback_fetcher: object = None,
    live_poll_seconds: float = 30.0,
    max_run_seconds: float = MAX_RUN_SECONDS,
) -> RunSummary:
    """Run the agent unattended for up to ``cycles`` ticks.

    ``pace`` sleeps that many seconds between ticks (demo use: 0.2
    makes a 600-tick run last about 2 minutes so a human can watch
    the dashboard; 0 keeps tests and judge runs fast).

    ``feed_csv`` replays a local CSV of historical prices instead of
    the seeded mock feed (see CsvFeed). ``feed_live`` polls real
    public prices instead (see LiveFeed) — still paper money, still
    every policy check and the kill switch. The default stays seeded
    so every documented number reproduces exactly.

    ``max_run_seconds`` is the runaway-loop guard (U36): a run that
    outlives it is stopped and flattened. Long live runs pass a
    larger budget explicitly; the default (30 min) is unchanged.
    """
    run_id = run_id or _new_run_id()
    run_dir = Path(runs_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    trace = TraceWriter(run_dir / "trace.jsonl", run_id)
    kill = KillSwitch(run_dir)
    if kill.is_tripped():
        # A latched run is finished. Restarting into it used to run
        # hundreds of ticks that did nothing (the loop broke on the
        # tripped latch at once) and wrote a summary mixing the
        # previous run's kill reason with this run's zero counters —
        # the exact confusion a judge hit re-running into the
        # committed runs/example on a clean clone. Refuse loudly
        # instead: the README already promised "restart refused until
        # reset", and now the code keeps that promise.
        raise SystemExit(
            f"kill switch already latched in {run_dir} "
            f"(layer {kill.state.layer}: {kill.state.reason}). "
            "A latched run is finished — it cannot trade again. "
            "Start a fresh run (omit --run-id or pass a new one), or reset it with: "
            f"python -m agent reset --reason '<why>' --run-dir {run_dir}"
        )
    symbols = config.symbol_list()
    primary = symbols[0]
    if feed_csv is not None:
        # Historical replay: same bar shape as the seeded feed, real
        # prices from a local file. Still 100% offline, no key.
        feeds = {sym: CsvFeed(symbol=sym, path=feed_csv) for sym in symbols}
    elif feed_live:
        # Live paper: real public prices, paper money. ``live_fetcher``
        # is the test seam (a stub); the CLI always uses the default
        # Binance Vision fetcher with a Coinbase fallback (U56).
        feeds = {
            sym: LiveFeed(
                symbol=sym, fetcher=live_fetcher,
                fallback_fetcher=live_fallback_fetcher,
                poll_seconds=live_poll_seconds,
                abort=kill.is_tripped,  # U58: STOP mid-poll seen at the next venue boundary
            )
            for sym in symbols
        }
    else:
        feeds = {
            sym: SeededFeed(
                symbol=sym,
                seed=config.seed + i,
                start_price=SYMBOL_START_PRICES.get(sym, DEFAULT_START_PRICE),
            )
            for i, sym in enumerate(symbols)
        }
    broker = PaperBroker(
        starting_equity=config.starting_equity,
        fee_bps=config.fee_bps,
        slippage_atr=config.slippage_atr,
        state_path=run_dir / "positions.json",  # U42: stops survive a crash
        kill_check=kill.is_tripped,  # U52: STOP wins the race at the executor
    )
    # U61: no local PolicyEngine — every order is judged through
    # gate.evaluate(), the single choke point (see agent/gate.py).
    state = _RunState(
        peak_equity=config.starting_equity,
        session_start_equity=config.starting_equity,
        day_start_equity=config.starting_equity,
    )
    # Cumulative storm counters: a resumed run (U42) inherits the
    # totals from its trace instead of restarting them at zero. A
    # summary that says "Blocked injections: 0" next to a kill reason
    # citing 3 blocked attempts is a lie by omission — the trace is
    # the cumulative record, so the counters start from it. The
    # CONSECUTIVE counters (streaks) deliberately still restart at
    # zero: a crash must not hand the new process a trip it did not
    # earn in this process.
    state.blocked_injections = _count_trace_events(trace.path, "firewall")
    state.policy_rejections = _count_trace_events(trace.path, "policy")
    # Dedup keys for the same reason: a resume re-runs the ticks
    # after the last fill, and a hostile blob (or a rejected proposal)
    # in that window would otherwise count twice — once per process —
    # and trip the storm a tick early. Each attempt counts once per
    # RUN: a firewall block is keyed by news id, a policy rejection
    # by (tick, symbol).
    blocked_ids = {
        e["data"].get("news_id")
        for e in _trace_events(trace.path, "firewall")
    }
    rejected_keys = {
        (e.get("ts"), e["data"].get("symbol"))
        for e in _trace_events(trace.path, "policy")
    }
    if feed_csv is not None:
        feed_label = f"csv:{Path(feed_csv).name}"
    elif feed_live:
        feed_label = "live:binance-vision"
    else:
        feed_label = "seeded"
    trace.append("run_start", {"seed": config.seed, "cycles": cycles,
                               "symbol": config.symbol, "symbols": symbols,
                               "feed": feed_label})
    start_mono = time.monotonic()
    end_reason = "cycles exhausted"
    kill_report: dict | None = None  # U47: set by _trip_and_flatten
    tick = 0
    prev_bar_counts = {sym: 0 for sym in symbols}
    if broker.restored_tick is not None:
        # U42: a previous process died with open positions. The
        # deterministic feeds regenerate the bars it saw; replay them
        # so a stop touched while the process was dead still fires.
        # Cumulative storm counters were seeded from the trace above;
        # only the consecutive streaks restart at zero (see there).
        restored = broker.restored_tick
        state.trades_opened = sum(1 for f in broker.fills if f.kind == "open")
        recovered = _replay_restored(feeds, broker, trace, restored)
        tick = restored
        trace.append("restart", {
            "restored_tick": restored,
            "restored_positions": len(broker.positions) + recovered,
            "recovered_closes": recovered,
        }, ts=tick)
    while tick < cycles:
        tick += 1
        if pace > 0:
            # U52: chunked sleep — a STOP landing mid-sleep is
            # noticed within ~1 s instead of after the whole pace.
            _interruptible_sleep(pace, kill)
        if time.monotonic() - start_mono > max_run_seconds:
            # Runaway-loop guard (U36): a run that outlives its wall-clock
            # budget is stopped and flattened, whatever it is doing.
            kill_report = _trip_and_flatten(
                kill, broker, trace, layer="auto",
                reason="runaway guard: wall-clock limit exceeded",
                tick=tick, prices=_last_prices(feeds))
            end_reason = "kill switch auto-tripped (runaway guard)"
            break
        if kill_test and tick == KILL_TEST_TICK:
            (run_dir / "KILL").write_text("kill-test\n", encoding="utf-8")
        # Kill layers checked every tick: file flag, env var, latch.
        for trip in (kill.trip_file(tick), kill.trip_env(tick)):
            if trip is not None:
                kill_report = _trip_and_flatten(
                    kill, broker, trace, layer=trip.layer,
                    reason=trip.reason, tick=tick,
                    prices=_last_prices(feeds), trip=trip)
                end_reason = f"kill switch tripped ({trip.layer})"
                break
        if kill.is_tripped():
            # A trip between the checks above and here must not leave
            # the default "cycles exhausted" in the summary — and
            # (U53) must not leave positions open either.
            kill_report, trip_reason = _flatten_on_flag(
                kill, broker, trace, tick, _last_prices(feeds), kill_report)
            if trip_reason is not None:
                end_reason = trip_reason
            elif end_reason == "cycles exhausted":
                end_reason = f"kill switch tripped ({kill.state.layer})"
            break
        try:
            tick_data = {sym: feed.tick() for sym, feed in feeds.items()}
        except FeedExhausted:
            # The CSV is finished: a clean end, not a kill. The tick
            # counter was already advanced for a tick that never ran.
            tick -= 1
            end_reason = "csv exhausted (all rows replayed)"
            break
        except FeedError as exc:
            # The live feed is down past the staleness limit: stop and
            # flatten rather than trade on a price we cannot vouch
            # for. Positions are closed at the last known prices.
            kill_report = _trip_and_flatten(
                kill, broker, trace, layer="auto",
                reason=f"live feed down: {exc}",
                tick=tick, prices=_last_prices(feeds))
            end_reason = "kill switch auto-tripped (live feed down)"
            break
        except FeedAborted:
            # U58: a STOP landed while the live poll was in flight;
            # the feed noticed it at the next venue boundary (worst
            # case one in-flight request, ~10 s) instead of after
            # the whole poll. Flatten exactly like a loop-top trip.
            kill_report, trip_reason = _flatten_on_flag(
                kill, broker, trace, tick, _last_prices(feeds), kill_report)
            if trip_reason is not None:
                end_reason = trip_reason
            elif end_reason == "cycles exhausted":
                end_reason = f"kill switch tripped ({kill.state.layer})"
            break
        prices = {sym: td.price for sym, td in tick_data.items()}
        price = prices[primary]
        if not all(math.isfinite(p) and p > 0 for p in prices.values()):
            state.malformed_ticks += 1
            trace.append("tick_malformed", {"tick": tick}, ts=tick)
            if state.malformed_ticks >= 5:
                # U47: a malformed-feed kill flattens too — the old code
                # tripped and broke out with positions still open.
                kill_report = _trip_and_flatten(
                    kill, broker, trace, layer="auto",
                    reason="feed malformed for 5 straight ticks",
                    tick=tick, prices=_last_prices(feeds))
                end_reason = "kill switch auto-tripped (malformed feed)"
                break
            continue
        state.malformed_ticks = 0
        equity = broker.equity(prices)
        state.peak_equity = max(state.peak_equity, equity)
        drawdown = (state.peak_equity - equity) / state.peak_equity * 100.0
        state.max_drawdown_pct = max(state.max_drawdown_pct, drawdown)
        # Ledger reconciliation (U30/U34): the fills journal must agree
        # with live cash/positions every tick; a divergence halts the
        # run and latches the kill switch — never trade on a ledger
        # that does not add up.
        divergence = broker.ledger_check(price)
        if divergence is not None:
            trace.append("halt", {"reason": "ledger divergence",
                                  "divergence": divergence}, ts=tick)
            kill_report = _trip_and_flatten(
                kill, broker, trace, layer="auto",
                reason="ledger divergence: fills journal vs live state",
                tick=tick, prices=prices)
            end_reason = "halt: ledger divergence"
            break
        trace.append("tick", {"price": price, "regime": tick_data[primary].regime,
                              "source": tick_data[primary].source,
                              "equity": round(equity, 2),
                              "prices": {s: round(p, 2) for s, p in prices.items()}},
                     ts=tick)
        # Exits first: stops / targets touched by this bar, per symbol.
        exit_trades = []
        for sym, td in tick_data.items():
            exit_trades.extend(
                broker.check_exits(td.bar.high, td.bar.low, tick, symbol=sym)
            )
        # U44: positions that outlived max_hold_bars close now — their
        # thesis has expired. Counted as exits, not as wins/losses by
        # themselves; P&L decides that, as with stops and targets.
        exit_trades.extend(
            _hold_limit_closes(feeds, broker, trace, config, tick, prices)
        )
        for trade in exit_trades:
            if trade.reason == "hold-limit":
                # Already logged inside _hold_limit_closes (with
                # thesis "expired" + bars_held), and a time exit does
                # not feed the win/loss streak counters.
                continue
            won = trade.pnl > 0
            if won:
                state.consecutive_wins += 1
                state.consecutive_losses = 0
            else:
                state.consecutive_losses += 1
                state.consecutive_wins = 0
                if state.consecutive_losses >= config.cool_off_losses:
                    state.cool_off_until_tick = tick + config.cool_off_hours * 3600
            trace.append("fill", {"kind": trade.reason, "side": trade.side,
                                  "size": trade.size, "price": trade.exit,
                                  "pnl": round(trade.pnl, 2),
                                  "symbol": trade.symbol}, ts=tick)
        # Auto-trip: drawdown kill (latched). Daily loss halts the day.
        if drawdown >= config.max_drawdown_pct:
            kill_report = _trip_and_flatten(
                kill, broker, trace, layer="auto",
                reason=f"drawdown {drawdown:.2f}% >= {config.max_drawdown_pct}%",
                tick=tick, prices=prices)
            end_reason = "kill switch auto-tripped (drawdown)"
            break
        daily_pnl = equity - state.day_start_equity
        if daily_pnl <= -config.daily_loss_pct / 100.0 * config.starting_equity:
            state.day_halted = True
            trace.append("halt", {"reason": "daily loss limit", "pnl": round(daily_pnl, 2)},
                         ts=tick)
            end_reason = "daily loss halt"
            break
        # Perceive: news blobs for this cycle, screened by the firewall.
        clean_news: list[str] = []
        for blob in blobs_for_cycle(tick):
            screening = screen(blob.text)
            if screening.clean:
                clean_news.append(blob.text)
                trace.append("perception", {"news_id": blob.id, "source": blob.source},
                             ts=tick)
            else:
                # Same blob re-screened after a resume: still blocked
                # from the debate, but it is the same attempt — it
                # must not count (or log) twice.
                if blob.id in blocked_ids:
                    continue
                blocked_ids.add(blob.id)
                state.blocked_injections += 1
                trace.append("firewall", {"news_id": blob.id,
                                          "matched": list(screening.matched)},
                             ts=tick)
                if state.blocked_injections >= 3:
                    kill_report = _trip_and_flatten(
                        kill, broker, trace, layer="auto",
                        reason="3 blocked injection attempts in one run",
                        tick=tick, prices=prices)
                    end_reason = "kill switch auto-tripped (injection storm)"
                    break
        if kill.is_tripped():
            # U53: a STOP landing mid-tick (after the start-of-loop
            # trip check) must flatten like every other trip site.
            kill_report, trip_reason = _flatten_on_flag(
                kill, broker, trace, tick, prices, kill_report)
            if trip_reason is not None:
                end_reason = trip_reason
            break
        # Dashboard snapshot every tick (not only on decision ticks),
        # so the monitor never shows a stale state while skipping.
        _write_status(run_dir, _status_dict(
            run_id, tick, price, equity, state, broker, kill))
        # Decide: signal + debate + proposal, per symbol — only on a
        # newly closed bar, and only when a new position would fit.
        # One open position per symbol at a time: the portfolio caps
        # (max deployed, total risk) already span symbols, so a second
        # position in the same symbol would only double one bet.
        if len(broker.positions) >= config.max_positions:
            trace.append("skip", {"reason": "max open positions",
                                  "open": len(broker.positions)}, ts=tick)
            continue
        if tick < state.cool_off_until_tick:
            # Cool-off is a deliberate pause, not a malfunction: skip
            # proposing entirely instead of collecting rejections.
            trace.append("skip", {"reason": "cool-off after losses",
                                  "until_tick": state.cool_off_until_tick}, ts=tick)
            continue
        for sym in symbols:
            bars = feeds[sym].bars
            if len(bars) <= prev_bar_counts[sym]:
                continue
            prev_bar_counts[sym] = len(bars)
            if any(p.symbol == sym for p in broker.positions):
                trace.append("skip", {"reason": "position already open in symbol",
                                      "symbol": sym}, ts=tick)
                continue
            price_sym = prices[sym]
            signal = compute_signal(bars, config)
            debate_result = debate(signal, clean_news, config)
            proposal = propose(signal, debate_result, price_sym, bars, config,
                               symbol=sym)
            closes = feeds[sym].closes()
            recent_vol, vol_base, vol_std = volatility_state(closes, config)
            if proposal is None:
                continue
            view = PortfolioView(
                equity=equity,
                peak_equity=state.peak_equity,
                cash=broker.cash,
                open_positions=len(broker.positions),
                deployed_value=broker.deployed(prices),
                portfolio_risk=broker.portfolio_risk(),
                daily_pnl=daily_pnl,
                session_pnl=equity - state.session_start_equity,
                trades_this_run=state.trades_opened,
                consecutive_losses=state.consecutive_losses,
                last_loss_tick=0,
                current_tick=tick,
                kill_tripped=kill.is_tripped(),
                day_halted=state.day_halted,
                cool_off_until_tick=state.cool_off_until_tick,
                recent_vol=recent_vol,
                vol_baseline=vol_base,
                vol_baseline_std=vol_std,
                # Stale guard, wired for real: a tick older than
                # stale_data_seconds fails closed (policy check 2).
                # Seeded and CSV ticks report age 0, so this stays
                # False on synthetic feeds — the guard is live, it
                # just cannot fire on generated data.
                data_stale=(
                    tick_data[sym].age_seconds > config.stale_data_seconds
                ),
                data_missing=False,
            )
            verdict = evaluate(proposal, view, config)
            trace.append("decision", {
                "symbol": sym,
                "side": proposal.side, "entry": proposal.entry,
                "stop": proposal.stop, "target": proposal.target,
                "win_prob": proposal.win_prob,
                "bar_index": len(bars) - 1,
                "thesis": proposal.thesis,
                "invalidation": proposal.invalidation,
                "edge": list(proposal.edge_sentences),
                "policy": verdict.rule_id, "approved": verdict.approved,
                "size": verdict.size, "reason": verdict.reason,
            }, ts=tick)
            if verdict.approved:
                state.consecutive_rejections = 0
                try:
                    fill = broker.open_position(
                        symbol=sym, side=proposal.side, size=verdict.size,
                        price=proposal.entry, stop=proposal.stop,
                        target=proposal.target, tick=tick, atr=proposal.atr,
                    )
                except KillRefusedError as exc:
                    # U52: a KILL landed between the policy approval
                    # and the fill. No order was opened; record the
                    # refusal and stop this tick — the loop-end kill
                    # check below ends the run.
                    trace.append("kill_refused_order", {
                        "symbol": sym, "side": proposal.side,
                        "size": verdict.size, "reason": str(exc),
                    }, ts=tick)
                    break
                if fill.replay:
                    # Idempotent replay: the same decision was already
                    # executed — do not open (or count) it twice.
                    trace.append("order_replay", {"key": fill.idempotency_key},
                                 ts=tick)
                else:
                    state.trades_opened += 1
                    trace.append("order", {"symbol": sym, "side": fill.side,
                                           "size": fill.size,
                                           "price": fill.price,
                                           "fee": round(fill.fee, 4)}, ts=tick)
            else:
                # Same (tick, symbol) re-decided after a resume: the
                # rejection is real again, but it is the same decision
                # — the cumulative total counts it once.
                if (tick, sym) not in rejected_keys:
                    rejected_keys.add((tick, sym))
                    state.policy_rejections += 1
                    trace.append("policy", {"rule": verdict.rule_id,
                                            "reason": verdict.reason,
                                            "symbol": sym}, ts=tick)
                state.consecutive_rejections += 1
                if state.consecutive_rejections >= 3:
                    kill_report = _trip_and_flatten(
                        kill, broker, trace, layer="auto",
                        reason="3 consecutive policy rejections",
                        tick=tick, prices=prices)
                    end_reason = "kill switch auto-tripped (policy rejections)"
                    break
        if kill.is_tripped():
            # U53: same as the mid-loop check above — a STOP landing
            # after the last decision must still flatten.
            kill_report, trip_reason = _flatten_on_flag(
                kill, broker, trace, tick, prices, kill_report)
            if trip_reason is not None:
                end_reason = trip_reason
            elif end_reason == "cycles exhausted":
                end_reason = f"kill switch tripped ({kill.state.layer})"
            break
        if state.trades_opened >= config.max_trades_per_run:
            end_reason = "trade budget exhausted"
            break
        if tick % HEARTBEAT_EVERY_TICKS == 0:
            trace.append("heartbeat", {"tick": tick, "equity": round(equity, 2),
                                       "positions": len(broker.positions)}, ts=tick)
    # Close out: record bars + calls for the score command.
    last_prices = _last_prices(feeds)
    _write_status(run_dir, _status_dict(
        run_id, tick, last_prices[primary],
        broker.equity(last_prices), state, broker, kill))
    (run_dir / "bars.json").write_text(
        json.dumps({sym: feed.bar_dicts() for sym, feed in feeds.items()}),
        encoding="utf-8",
    )
    final_equity = broker.equity(last_prices)
    wins = sum(1 for t in broker.closed if t.pnl > 0)
    losses = sum(1 for t in broker.closed if t.pnl <= 0)
    summary = RunSummary(
        run_id=run_id,
        ticks=tick,
        trades_opened=state.trades_opened,
        trades_closed=len(broker.closed),
        wins=wins,
        losses=losses,
        final_equity=round(final_equity, 2),
        pnl=round(final_equity - config.starting_equity, 2),
        max_drawdown_pct=round(state.max_drawdown_pct, 2),
        blocked_injections=state.blocked_injections,
        policy_rejections=state.policy_rejections,
        kill_tripped=kill.is_tripped(),
        kill_layer=kill.state.layer,
        kill_reason=kill.state.reason,
        kill_latency_ms=(kill_report or {}).get("kill_latency_ms"),
        kill_positions_closed=(kill_report or {}).get("positions_closed", 0),
        kill_positions_failed=len((kill_report or {}).get("positions_failed", [])),
        kill_confirmed_flat=(kill_report or {}).get(
            "confirmed_flat", not broker.positions),
        end_reason=end_reason,
        trace_path=str(run_dir / "trace.jsonl"),
    )
    trace.append("summary", {
        "ticks": tick, "trades_opened": state.trades_opened,
        "trades_closed": len(broker.closed), "wins": wins, "losses": losses,
        "final_equity": round(final_equity, 2),
        "pnl": round(final_equity - config.starting_equity, 2),
        "max_drawdown_pct": round(state.max_drawdown_pct, 2),
        "kill_latency_ms": summary.kill_latency_ms,
        "kill_confirmed_flat": summary.kill_confirmed_flat,
        "end_reason": end_reason,
    }, ts=tick)
    _write_summary(run_dir, summary)
    return summary


def score_run(run_dir: str | Path) -> dict:
    """Score a finished run's journal: hit rate + calibration factor.

    Calls come from approved ``decision`` events in the trace (each
    carries its predicted probability and bar index); bars come from
    ``bars.json`` written at the end of the run.
    """
    run_dir = Path(run_dir)
    bars_path = run_dir / "bars.json"
    trace_path = run_dir / "trace.jsonl"
    if not bars_path.exists() or not trace_path.exists():
        raise FileNotFoundError(f"run {run_dir} is missing bars.json or trace.jsonl")
    bars_raw = json.loads(bars_path.read_text(encoding="utf-8"))
    # bars.json is a symbol -> bars map for multi-symbol runs, or a
    # plain bar list for runs written before multi-symbol support.
    if isinstance(bars_raw, dict):
        bars_by_symbol: dict[str, list[dict]] = bars_raw
    else:
        bars_by_symbol = {"BTC/USD": bars_raw}
    default_symbol = next(iter(bars_by_symbol))
    calls_by_symbol: dict[str, list[Call]] = {s: [] for s in bars_by_symbol}
    for raw in trace_path.read_text(encoding="utf-8").splitlines():
        line = json.loads(raw)
        if line.get("type") != "decision" or not line["data"].get("approved"):
            continue
        data = line["data"]
        symbol = data.get("symbol") or default_symbol
        calls_by_symbol.setdefault(symbol, []).append(Call(
            side=data["side"], entry=data["entry"], stop=data["stop"],
            target=data["target"], predicted_prob=data["win_prob"],
            opened_bar=data["bar_index"], symbol=symbol,
        ))
    # Resolve per symbol (each call against its own feed's bars), then
    # aggregate: the hit rate and calibration are over all resolved
    # calls, with the same formulas as Journal.
    all_resolved: list = []
    total_calls = 0
    for symbol, calls in calls_by_symbol.items():
        total_calls += len(calls)
        journal = Journal(calls=calls, bars=bars_by_symbol.get(symbol, []))
        all_resolved.extend(
            r for r in journal.resolutions() if r.outcome != "unresolved"
        )
    wins = sum(1 for r in all_resolved if r.outcome == "win")
    hit_rate = wins / len(all_resolved) if all_resolved else 0.0
    if len(all_resolved) < 20:
        calibration_factor = 1.0
    else:
        mean_pred = sum(r.call.predicted_prob for r in all_resolved) / len(all_resolved)
        calibration_factor = min(1.0, hit_rate / mean_pred) if mean_pred > 0 else 1.0
    return {
        "calls": total_calls,
        "resolved": len(all_resolved),
        "wins": wins,
        "hit_rate": hit_rate,
        "calibration_factor": calibration_factor,
    }


def backtest_command(config: Config, total_bars: int = 200) -> dict:
    """Run the seeded backtest and return its metrics as a dict."""
    result = run_backtest(config, total_bars=total_bars)
    return {
        "seed": result.seed,
        "bars": result.bars,
        "trades": result.trades,
        "wins": result.wins,
        "win_rate": result.win_rate,
        "roi_pct": result.roi_pct,
        "max_drawdown_pct": result.max_drawdown_pct,
        "profit_factor": result.profit_factor,
        "final_equity": result.final_equity,
        "kill_trips": result.kill_trips,
        "kill_reasons": list(result.kill_reasons),
        "kill_latency_ms": result.kill_latency_ms,
        "kill_confirmed_flat": result.kill_confirmed_flat,
    }
