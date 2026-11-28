# Gogo Paper Trader

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Stdlib only](https://img.shields.io/badge/deps-stdlib%20only-green)
![License MIT](https://img.shields.io/badge/license-MIT-green)
![Cost $0](https://img.shields.io/badge/cost-%240-brightgreen)
![Paper only](https://img.shields.io/badge/money-paper%20only-orange)

**An autonomous paper-trading agent you can walk away from — and proof
it knows when to stop.** Open Track, Agentware 2026.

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

## Judge-run rehearsal

Rehearsed from a clean clone (see `runs/example/` for the trace).
Re-measured 29 Nov 2026 from a fresh clone of the pushed repo
(code commit `1bfb824`): clone 1.1 s, `python3 -m venv .venv` 4.2 s,
`pip install -r requirements.txt` 0.5 s, first run 0.3 s — **~6 s from
clone to first run**. All numbers below are measured, not claimed:

- `python -m agent run --mock` — 420 ticks, 8 paper trades across
  BTC/USD + ETH/USD (3 wins / 5 losses), 3 hostile news items blocked,
  auto kill-switch trip on the third block; ~0.2 s at default pace,
  ~90 s at `--pace 0.2`. No key, no network.
- `python -m agent verify runs/example` — hash chain intact (604 lines).
- `python -m agent backtest --seed 7` — 230 bars, 20 trades, 10 wins,
  50.0% win rate, ROI +0.05%, max drawdown 0.32%, profit factor 1.28.
  Same seed twice gives identical numbers.
- `python -m unittest discover -s tests` — 107 tests, all green (2.9 s).
- `python -m agent run --mock --kill-test` — file-flag trip at tick
  350, run ends, restart refused until reset.
- Kill latency (measured, not claimed): ≈0.27 ms trip → confirmed
  flat on the example run (0 positions open at the trip); worst-case
  probe with the maximum 3 open positions: ≈1.4 ms.
- Total setup-to-first-run: ~6 seconds, far under 15 minutes.

---
Built with jink.
