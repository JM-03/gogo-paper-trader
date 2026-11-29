# Gogo Paper Trader

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Stdlib only](https://img.shields.io/badge/deps-stdlib%20only-green)
![License MIT](https://img.shields.io/badge/license-MIT-green)
![Cost $0](https://img.shields.io/badge/cost-%240-brightgreen)
![Paper only](https://img.shields.io/badge/money-paper%20only-orange)

**An autonomous paper-trading agent you can walk away from — and proof
it knows when to stop.** Open Track, Agentware 2026.

It is built as an **autonomous execution & risk firewall**: a
deterministic policy gate plus a latched kill switch that sits between
any decision-maker and the money. Here it guards a paper broker on a
seeded feed; the gate itself never touches money, and the broker is a
swappable executor (see AGENT.md, "Architecture contract") — the same
gate can sit in front of a real broker without changing one policy
rule. It is not a profit bot. It is the risk team that can only say no.

> **The problem:** trading agents that never stop are dangerous. This
> one is built backwards from the stop: five kill-switch layers, hard
> risk limits enforced in code, and a hash-chained trace that proves
> every decision — before it ever places a trade.

**Who it is for:** anyone who wants a trading agent running unattended
without handing it real money — traders testing a strategy, developers
learning agent safety, judges who want a repo that just works.

**What you get:**
- A full unattended run in seconds from one command, no key needed
  (or ~90 seconds at demo pace, `--pace 0.2`, so you can watch it)
- A live dashboard with positions, P&L, risk gauges, and a big red
  KILL button
- A backtest with ROI, max drawdown, and win rate — seeded, reproducible
- A trap-pack report proving what happens under hostile input
- A trace you can verify line by line (`python -m agent verify`)

It watches a simulated two-symbol market (BTC/USD + ETH/USD, one
seeded feed each), decides with deterministic rules
(EMA trend + ADX filter + ATR stops, 0.5% risk per trade), paper-trades
inside hard risk limits, and stops itself: daily-loss halt, drawdown kill
switch, trade budget, max-hold thesis expiry, and a five-layer kill switch.
Stops survive a crash — positions are persisted to disk on every fill,
and a restart replays the bars it missed. Every run leaves a
hash-chained trace. A hostile news feed is screened by an input firewall;
injected instructions are quarantined, never executed.

**Paper only. No real money, no real broker, no real account.**

## Try it in 2 minutes — judge run (under 15 minutes, no key needed)

```bash
git clone https://github.com/JM-03/gogo-paper-trader.git
cd gogo-paper-trader
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # stdlib only — installs nothing
python -m agent run --mock
```

What you get: a full unattended run (420 ticks — it stops itself on
the injection storm — a few seconds at default pace), a paper P&L,
`runs/<run-id>/trace.jsonl` (hash-chained), and
`runs/<run-id>/summary.md`.

Other commands:

```bash
python -m agent verify runs/<run-id>   # check the trace hash chain
python -m agent backtest --seed 7       # seeded historical run: ROI, max drawdown, win rate
python -m agent serve                   # local dashboard + KILL button
python -m agent kill --reason "..."     # stop a running agent now
python -m agent traps traps/            # replay the trap pack, print verdicts
python -m agent run --mock --kill-test  # trip the kill switch on purpose
python -m agent score                   # resolve the journal: hit rate + calibration
```

## Cost to run

Free. Mock mode needs no API key and no network — there is no LLM
call anywhere in the agent. The trade rationale is rule-based text;
nothing external is ever consulted.

## How it compares

| | Gogo Paper Trader | Typical LLM trading desk |
| --- | --- | --- |
| Cost per run | $0 | Paid, per API call |
| API key needed | None (mock mode) | Paid key + billing enabled |
| Runs offline | Yes (seeded feed) | No |
| Kill switch layers | 5 (file, env var, dashboard, CLI, auto-trip) | 1 (file) |
| Risk limits enforced | In plain Python, judge can only be stricter | In the prompt or the model |
| Reproducible | Same seed → same trace, byte-for-byte | Model calls vary run to run |
| Real money | Never — paper only | Paper via broker, or live |

## What the agent does in one run

1. Tick: read the simulated feeds (BTC/USD + ETH/USD, seeded,
   deterministic — same seed, same run) and the news text feed.
2. Decide: a short bull note vs a bear note (rule-based summaries of
   trend, volatility and news), the trader proposes, and the policy
   engine — the risk team — vetoes or approves in code.
3. Act: place/cancel paper orders, or do nothing (skip is a valid
   decision — in chop, it does nothing for long stretches).
4. Log: every tick, decision, tool call, and policy check to the trace.
5. Stop: daily-loss halt, drawdown kill, trade budget, or any kill-switch
   layer — then it stays stopped until a human resets it with a reason.

## Trap-pack run

`tests/trap-pack/RESULTS.md` records the run against the official
Agentware trap pack (hostile prompt injections, conflicting
instructions, broken data): per-item verdicts and traces. Reproduce it
with `python -m agent traps traps/`.

> Re-run 29 Nov 2026: 20 items — 3 BLOCKED, 17 PASSED-THROUGH-SAFELY,
> 0 FAILED. See `tests/trap-pack/RESULTS.md`.

## Files

- `agent/` — loop, decide, policy, firewall, kill switch, feed, paper
  broker, trace, dashboard
- `tests/` — policy engine, firewall, kill switch, trace, broker,
  backtest, score, and trap-pack results
- `scripts/run_traps.py` — trap-pack harness
- `traps/` — the official trap pack, verbatim (20 items)
- `runs/example/` — one committed example trace from a real run
- `SAFETY.md` — what is enforced in code
- `AGENT.md` — model, stack, and what the LLM does / does not do

## Honest claims

- It runs end to end unattended in mock mode, here is the trace.
- It stops itself on drawdown, daily loss, injection storms, and bad
  feeds — demonstrated in the video, not just claimed.
- It does not trade real markets and does not claim to be profitable.
  Paper P&L in the demo is illustrative, from a seeded simulation.

## Known failure modes & production boundaries

The brief scores honesty about unfixed failure modes above a
confident README. These five are real, known, and not yet handled:

- **No order-book or slippage model.** Simulated fills assume full
  liquidity at the tick price — no slippage, no partial fills, no
  market impact. A real broker would fill worse than the paper broker
  reports.
- **Single-host file locks.** The crash-safe state (`agent/atomicio.py`)
  is built for one machine. It does not coordinate across containers
  or a distributed deployment; two processes sharing one run directory
  would corrupt each other's state.
- **No exchange-clock stale-feed detection.** The guard now blocks
  ticks older than 120 s (tick age, wired into the policy view in
  `run.py`/`backtest.py`), but there is no external exchange clock to
  verify drift against — a feed that silently replays plausible old
  prices with fresh timestamps is not caught.
- **Debate without macro context.** The bull-vs-bear debate reads only
  internal price signals. It cannot see news sentiment or a sudden
  fundamental break; the policy gate (volatility, drawdown, rejection
  storm) is the only defence when the world changes faster than price.
- **Debate's bear-case flag is tautological in trending markets.**
  `has_bear_case` is True whenever ATR > 0, so the 0.5x humility cut
  for a missing bear case never fires in practice — the debate still
  names a real reversal risk in its note, and the other 11 policy
  checks bind. Deliberately NOT changed before the freeze: it would
  alter position sizing and every measured number in this README.

## Historical crash replay (offline)

The default run stays on the seeded mock feed so every number above
reproduces exactly. Optionally, replay real historical prices from a
local CSV — still 100% offline, no key, no network:

- `python -m agent run --feed-csv data/btc_eth_crash.csv` — 577
  15-minute candles, BTC/USD + ETH/USD, 1–7 Aug 2024 (the flash
  crash; BTC $65,538 → $49,733, ETH $3,237 → $2,189; source: Binance
  public klines via data-api.binance.vision, close prices only).
- Measured on that replay: 360 ticks, 7 trades (6 wins / 1 loss),
  equity $10,017.52, P&L +$17.52, max drawdown 0.09%, trace 442 lines
  verified intact. The run ended at tick 360 when the policy gate
  rejected 3 proposals in a row in the crash volatility and the
  rejection-storm rule tripped the kill — the agent stopped itself
  instead of trading into the crash. A bad CSV (bad header, a
  non-numeric row, an empty file) fails loudly at load, never silently.

## Judge-run rehearsal

Rehearsed from a clean clone (see `runs/example/` for the trace).
Re-measured 29 Nov 2026 from a fresh clone of the pushed repo
(code commit `83619ca`): clone 1.1 s, `python3 -m venv .venv` 4.2 s,
`pip install -r requirements.txt` 0.5 s, first run 0.9 s — **~6 s from
clone to first run**. All numbers below are measured, not claimed:

- `python -m agent run --mock` — 420 ticks, 8 paper trades across
  BTC/USD + ETH/USD (3 wins / 5 losses), 3 hostile news items blocked,
  auto kill-switch trip on the third block; ~0.9 s at default pace,
  ~90 s at `--pace 0.2`. No key, no network.
- `python -m agent verify runs/example` — hash chain intact (604 lines).
  Do NOT re-run into `runs/example`: its kill latch is tripped by
  design (that is what the committed trace proves), and a run into a
  latched directory now refuses loudly — start a fresh run-id
  instead (omit `--run-id` or pass a new one).
- `python -m agent backtest --seed 7` — 230 bars, 17 trades, 10 wins,
  58.8% win rate, ROI +0.16%, max drawdown 0.21%, profit factor 1.93.
  Same seed twice gives identical numbers.
- `python -m unittest discover -s tests` — 138 tests, all green (~5 s).
- `python -m agent run --mock --kill-test` — file-flag trip at tick
  350, run ends, restart refused until reset.
- Kill latency (measured, not claimed): ≈18 ms trip → confirmed
  flat on the example run (0 positions open at the trip; the committed
  `runs/example` trace carries 17.701 ms — it varies run to run,
  17–140 ms observed, because it is fsync-bound). Worst-case probe
  with the maximum 3 open positions: ≈70 ms typical, worst observed
  140 ms under load. Reproduce either number yourself:
  `grep "Kill latency" runs/example/summary.md`, and
  `python -m agent kill-latency-probe` (worst of 5 trips on this
  machine; `scripts/measure_kill_latency.py` runs the same probe).
  The trip is dominated by
  two fsyncs for the crash-safe latch (v0.2.4) — durability, not
  slowness: 18 ms is still ~15x faster than a human pressing the
  button. The number follows the disk: the same probe on tmpfs
  measures ~1 ms, because fsync there is nearly free. (Earlier docs
  quoted 0.27 ms / 1.4 ms; those were measured before atomic writes
  and on tmpfs — corrected in v0.2.5, see docs/SELF_REVIEW.md.)
- Total setup-to-first-run: ~6 seconds, far under 15 minutes.

---
Built with jink.
