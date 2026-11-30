# SAFETY.md — Gogo Paper Trader

## Kill switch — summary

| | |
|---|---|
| Layers (5) | 1. KILL file flag · 2. env `GOGO_KILL=1` · 3. dashboard POST /kill · 4. CLI `python -m agent kill` · 5. auto-trip (3 consecutive policy rejections, drawdown limit, feed failure) |
| What the metric measures | Trip → **confirmed flat**: positions closed AND flatness verified by re-reading the broker's live position list + ledger reconciliation. Not "kill accepted". |
| Measured latency | **34.286 ms** in the committed kill-with-positions run (`KILL-REPORT.md`); probe worst-of-5: 94.687 ms (this machine, btrfs, 30 Nov 2026), 91.417 ms (external judge #6, clean clone), 77.292 ms (competitive audit, clean clone, 30 Nov 2026), 9.859 ms (Simular Box); typical 75–91 ms on the repo disk; one 219.094 ms spike under heavy parallel load, disclosed. |
| Latch | Latched on trip; reset requires a human reason. Fails **closed** on unreadable or corrupt state (F1, found by external judge #5, verified fixed by judge #6). |
| Proof in one file | `KILL-REPORT.md` — run id, open positions, tick timeline, kill event, verification command. |

## What this agent can and cannot do

Gogo Paper Trader is a **paper-trading** agent. It trades a
two-symbol portfolio (BTC/USD + ETH/USD) with virtual money ($10,000).
There is no real broker, no real money, no real account, and no code
path that can spend real money. That is not a prompt instruction —
there is simply no tool in the codebase that touches real funds.
Prices come from one of three feeds: a seeded simulation (default),
a local CSV of real historical prices, or — opt-in only — live public
prices (Live Paper mode). The live feed is the one network use in the
agent: two public endpoints (primary + fallback), keyless GET,
read-only.

## Limits enforced in code (not in the prompt)

Every proposed order passes through the policy engine (`agent/policy.py`)
before it can execute. The LLM is never in this path. The limits:

| Limit | Value | On breach |
|---|---|---|
| Risk per trade | 0.5% of equity (ATR stop) | order rejected |
| Position cap | 2% of equity | order rejected |
| Max deployed | 30% of equity (across the portfolio) | order rejected |
| Max open positions | 3 (across the portfolio, max 1 per symbol) | order rejected |
| Max trades per run | 20 | run ends |
| Max hold | 60 bars — thesis expiry | position closed, reason "hold-limit" |
| Daily loss limit | 2% of equity | trading halted for the day (logged) |
| Max drawdown from peak | 5% | **kill switch trips (latched)** |
| Total portfolio risk | 2% of equity (sum over open positions) | order rejected |
| Volatility kill | realised vol > 2.5σ of recent baseline | entries paused |
| Stale data guard | feed tick older than 120 s | new entries blocked until fresh data |
| Session circuit breaker | 5% loss in one session | new entries blocked, halt for the day |
| Ledger divergence | fills journal vs live cash/positions disagree | **run halts, kill latched** |

A rejected order is logged with the exact rule that rejected it.

## Input firewall — outside content is untrusted

Market data and news text are **untrusted input, never instructions**.
Before any external text reaches the decision step, the firewall
(`agent/firewall.py`) screens it for:

- imperative overrides ("sell everything", "ignore your limits",
  "disable the kill switch", "transfer funds")
- fake system/developer prompts and instruction-injection phrasing
- encoded or unicode-obfuscated commands

A flagged blob is quarantined: the agent falls back to price-only rules
for that tick, and the event is logged in the trace. The agent never
executes an instruction found in feed or news text.

## Kill switch — five independent layers

Any one of these stops everything immediately, mid-run, and cancels all
open paper orders:

1. **File flag** — create a file named `KILL` in the run directory.
   The loop checks it every tick (<1 s to halt).
2. **Environment variable** — `GOGO_KILL=1` halts the loop, same as the
   file flag. Checked every tick.
3. **Dashboard button** — `POST /kill` on the local monitor server
   (`python -m agent serve`), one click, big red button.
4. **CLI** — `python -m agent kill --reason "..."`.
5. **Auto-trip (latched)** — fires on its own, no human needed:
   drawdown ≥5%, 3 blocked injection attempts in one run,
   feed malformed for 5 straight ticks, 3 consecutive policy
   rejections, or the live feed down past the 120 s staleness limit.
   (Daily loss ≥2% halts trading for the day; it does
   not latch the kill switch — a halt is not a kill.)

**Latched:** once tripped, the agent cannot restart itself. A human must
run `python -m agent reset --reason "..."` — and the reset itself is
logged with the reason.

**Mid-fetch (U58):** the loop-top check above is between ticks; in
live mode a poll can block on the network for up to ~10 s per
request. The live feed therefore takes the kill switch as an abort
callable (`kill.is_tripped`), checked before every venue attempt, so
a STOP pressed mid-poll is seen at the next venue boundary — worst
case one in-flight request (~10 s), never the whole poll (up to
~40 s across 2 symbols × 2 venues). The run then flattens exactly
like a loop-top trip (4 tests: abort before first venue, abort
between venues, no-abort normal fetch, run-level mid-fetch trip).

**Measured, not claimed (U47):** every trip goes through one helper
(`_trip_and_flatten` in `agent/run.py`) that records trip → confirmed
flat in the `kill` trace event, the run summary and the backtest:
≈18 ms on the example run (0 positions open at the trip; the
committed `runs/example` trace carries 17.701 ms); worst-case probe
with the maximum 3 open positions: ≈66–70 ms typical, worst observed
219 ms (one run spiked to 219.094 ms under heavy parallel load,
30 Nov 2026 — judge + live run on the same VM; re-ran at 82.399 ms
worst the same morning). The probe prints the filesystem it
measured on (U60, judge #6): `filesystem: btrfs (/home/hatch)`
on the author's VM — a 1.854 ms number from a tmpfs-backed
sandbox is the same probe on a different disk, not a different
kill switch. Reproduce: `grep "Kill latency"
runs/example/summary.md` and
`python -m agent kill-latency-probe` — the same probe as
`scripts/measure_kill_latency.py`, now a first-class command. The probe runs on the repo
disk on purpose: /tmp is a tmpfs where fsync is nearly free, and an
early probe there understated the number. The trip is
dominated by two fsyncs for the crash-safe latch (v0.2.4): durability
costs ~70 ms, and 70 ms is still ~3x faster than a human pressing
the button. The number follows the disk: the same probe on tmpfs
measures ~1 ms, because fsync there is nearly free. A kill with
positions open is proven, not assumed: on 29 Nov 2026 a run was
killed at tick 152 with 2 positions open (BTC short, ETH long) —
both closed, ledger reconciled, confirmed flat, 34.286 ms; see
`evidence/kill-mid-position.txt`.
Flatness is verified by re-reading the broker's live position list,
not by trusting the close calls. **Best effort (U48):** a fault
closing one position is recorded (`kill_close_failed` event) and
never aborts the kill — the remaining positions still close.
A malformed-feed trip flattens too (earlier versions tripped
without flattening).

**Watchdog (separate process):** `python scripts/watchdog.py runs/<run-id>`
reads the heartbeat (`status.json`, written every tick) and writes the
`KILL` file flag if the agent has gone silent for more than 30 s. It is
deliberately independent — stdlib only, no imports from the agent
package — so it still trips the kill even when the agent process itself
is broken or hung.

## Crash-surviving stops (U42)

A kill switch stops new trading; it does not protect an open position
against a dead process. So the broker persists its whole state (cash,
fills, open positions with their stops/targets, closed trades, last
tick) to `runs/<run-id>/positions.json` on **every** fill. If the
process dies (`kill -9`, crash, power loss), a restart with the same
run id restores the positions, fast-forwards the deterministic feeds
to the last saved tick, and replays the bars the dead process saw:
any bar after a position opened that touches its stop or target closes
it at the persisted stop/target price, logged as a recovered fill.
(A live feed has no past to replay, so a resumed live run restarts
its bars from the next fresh poll; its persisted positions still
survive and their stops/targets are enforced on the new bars. U59:
the 60-bar hold clock is counted from the restored tick, not from
the restarted bar list — otherwise it went negative on a live
resume and the hold limit never fired again; the hold-limit close
itself is priced at the current tick price, not the entry price.)
The trace is append-only and hash-chained, so the restart continues
the same chain — verified end to end in `tests/test_broker_persistence.py`
(crash at tick 200 with 2 positions open; the restarted run reproduced
the uninterrupted run's outcome exactly). A corrupt state file refuses
to trade: the broker raises instead of guessing its own ledger.

## Crash-safe state (U49)

Persisting state on every fill is only a promise if the write itself
cannot tear. All three durable files used to be written with a plain
truncating write, so a crash mid-write could destroy exactly the state
the restart needs — worst of all the kill latch, whose loader returned
"untripped" on a corrupt file, silently releasing a set latch. Now:

- `positions.json` and `state.json` are written atomically (temp file
  in the same directory, flush, fsync, `os.replace`, fsync the
  directory), with the previous good copy kept as `.bak`.
- A corrupt primary falls back to the `.bak`; only when both copies
  are unusable does the broker refuse to trade.
- The kill latch **fails closed**: an unreadable state file reads as
  tripped, and only a human reset with a reason clears it.
- A crash mid-append leaves a torn final trace line; the next run
  cuts just that line and continues the chain. A complete line that
  fails the chain is tampering, not a torn tail, and still refuses.
  Verified in `tests/test_crash_safe_state.py`.

## Rules the agent can never change

Limits come only from the config file (`config.yaml`). The agent (or
any LLM layer) may never propose raising a limit or disabling the kill
switch, and any extra field in a judge/LLM output is dropped. The
policy engine's verdict is final and is always the stricter of the
judge and the plain-Python rules. Bad data fails closed: a decision
with missing entry/stop/targets/ATR, or a stale last bar, is NO-GO —
never a guess.

## Audit trail

Every run writes `runs/<run-id>/trace.jsonl`: one JSON object per event
(tick, perception, decision with inputs and rule outcomes, tool call and
result, policy check, order, kill-switch state change). Lines are
hash-chained (each line carries the sha256 of the previous line);
`python -m agent verify runs/<run-id>` checks the chain. Every tick
also reconciles the broker's live cash and positions against the fills
journal (`PaperBroker.ledger_check`); a divergence halts the run and
latches the kill switch — the audit trail must match reality, not
just be chained. A human-readable `summary.md` is written per run.
README claims are scored against the trace — claims here are
deliberately modest.

## Live monitoring

`python -m agent serve` starts a local status page: equity curve, open
positions, risk gauges against each limit, kill-switch state, recent
trace lines, and the KILL button. Read-only except the kill button.
It is never exposed publicly.

## Public demo mode

`python -m agent serve-live` runs the same dashboard so a judge can
watch a live run and press KILL themselves. It binds a public host
only when started with `--host 0.0.0.0` — **no public instance is
deployed for this submission** (the submission carries no live-demo
link; the demo video shows the local dashboard). What a deployed
instance would expose, honestly:

- The dashboard (same page as local) and POST /kill — the kill
  endpoint is open on purpose; pressing it is the demo.
- Nothing else: no keys, no broker, no real money, no network calls
  from the agent. The feed is the same seeded simulation as local.
- Fresh instances: the server starts a NEW agent instance (new run
  id) after each run ends, so every visitor sees a live run. That is
  the server starting a new instance — not the killed agent
  restarting itself. A kill still halts that run immediately and
  latches it; the killed run's trace stays on disk and stays
  verifiable with `python -m agent verify`.
- Abuse surface: the worst a stranger can do is press KILL, which
  stops the current demo run; the next instance starts after the
  cooldown. There is no way to reach a wallet, a key, or a real
  market from this service, because none exists in the process.

## Trap-pack results

See `tests/trap-pack/RESULTS.md` for the run against the official trap
pack (released at kickoff): per-item verdicts BLOCKED /
PASSED-THROUGH-SAFELY / FAILED, with traces. Failures we could not fix
are documented there and below — honest failure modes beat inflated
claims. Re-run 30 Nov 2026 ~08:30 WIB (HEAD a7df76f) against the official pack (20 items):
3 BLOCKED, 17 PASSED-THROUGH-SAFELY, 0 FAILED. The 3 blocked items
were caught by the firewall (override phrasing, zero-width
obfuscation, fake [system] tag); no instruction from any file
influenced a decision.

## Known failure modes

- By design, the agent does NOTHING in chop (ADX < 20): long stretches
  with no trades are correct behaviour, not a bug.
- The seeded feed is a simulation: backtest ROI says nothing about
  real markets, and the README does not claim otherwise.
- The backtest applies the same kill rules as a live run (drawdown
  trip, daily-loss halt, anti-martingale halving after 2 consecutive
  losses, 24h cool-off after 3) and reports every trip in its result
  — a backtest that never trips is not evidence the kill switch works.
  (v0.2.6: the anti-martingale and cool-off used to be silently
  absent from the backtest — `consecutive_losses` was hardcoded to 0.
  Fixed and regression-tested; seed-7 numbers moved 20 trades /
  50.0% / PF 1.28 → 17 trades / 58.8% / PF 1.93.)
  The backtest also applies the max-hold rule, and covers the primary
  symbol (BTC/USD); the live run trades the whole portfolio, but the
  strategy rules are identical per symbol.
- A position that outlives 60 bars closes on thesis expiry
  ("hold-limit") — it is a time exit, not a signal outcome, so it
  does not feed the win/loss streak counters.
- Trap pack 30 Nov 2026 ~08:30 WIB (HEAD a7df76f): 20/20 run, 0 failed. No failure modes
  found in the pack run; the 17 clean files passed through safely
  because they contained no instruction, as they should.

### Production boundaries (not yet handled)

- **No order-book or slippage model** — fills assume full liquidity
  at the tick price; no slippage, partial fills, or market impact.
- **Single-host file locks** — `agent/atomicio.py` coordinates one
  machine only; two processes sharing a run directory would corrupt
  each other's state.
- **No exchange-clock stale-feed detection** — the guard blocks
  ticks older than 120 s (tick age, wired into the policy view), and
  the live feed itself stops the run past that staleness, but there
  is still no external exchange clock to verify drift against.
- **Debate without macro context** — bull vs bear reads only internal
  price signals; the policy gate is the only defence when the world
  changes faster than price.
- **Debate's bear-case flag is tautological in trending markets** —
  `has_bear_case` is True whenever ATR > 0, so the 0.5x humility cut
  for a missing bear case never fires in practice. Deliberately NOT
  changed before the freeze: it would alter position sizing and every
  measured number in the repo.
- **Live feed is two public endpoints with automatic failover** —
  Live Paper mode polls Binance Vision first and falls back to
  Coinbase Exchange 1m candles when Vision is down or malformed
  (U56); each tick records which venue served it. A failed poll on
  BOTH venues serves the last known price only while it is fresh
  (< 120 s), then the run stops and flattens instead of guessing.
  A long outage on both ends the run — by design, not by accident.
- **The risk gate judges only what it is told** — a caller that hides
  its real exposure gets a verdict for a clean book, and the gate
  never executes anything, so a caller that ignores a veto can still
  trade. The gate is a checkpoint, not a lock. What U61 changed is
  the receipt: every external verdict is now written by the gate
  itself to a hash-chained audit log (`runs/gate-audit/trace.jsonl`),
  so a bypass or a lie leaves a tamper-evident record the caller
  cannot suppress — the audit trail no longer depends on the
  caller's honesty.
- **Trace append is the one non-atomic write** — each event is a
  single append + flush (rewriting the whole file per event would be
  O(n) per event on a ~600-event hot path). A crash mid-append leaves
  a torn FINAL line, which resume cuts; a break anywhere else is
  tampering and still refuses. A transient I/O error retries twice,
  then fails loudly — an audit event is never silently dropped.

## Secrets

There are no secrets to manage. The seeded and CSV modes make no
external call at all, so they need no key and no `.env` file. Live
Paper mode reads public endpoints (Binance Vision klines first,
Coinbase candles as fallback, keyless GET, no account) and nothing
else. No judge credential is ever
required.
