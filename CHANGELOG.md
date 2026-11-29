# Changelog

All notable changes to Gogo Paper Trader, newest first.

## v0.2.12 — 30 Nov 2026 (U56: LiveFeed fallback — Elgi's "execute semua" order)

- Overnight run 3 died at tick 125 (~01:39 WIB) on the THIRD
  Binance Vision outage of the night ("Remote end closed connection
  without response" on ETHUSDT) — auto-tripped fail-closed in
  36.812 ms, $10,000 intact, 0 trades. Runs 1–3 all died on feed
  outages; none ever traded live. The single-endpoint dependence
  was the clearest remaining weakness, so the live feed now has an
  automatic fallback.
- **LiveFeed fallback (U56):** each poll tries Binance Vision first
  and Coinbase Exchange 1m candles second (public, keyless, stdlib
  `urllib` only, same asset — verified within ~0.2% of Vision on
  30 Nov 2026); the first venue returning a well-formed row wins.
  Only when BOTH fail does the poll raise FeedError (fail closed,
  as before). Each tick records which venue served it (`source` on
  the tick, in the trace tick event), and `fallback_uses` counts
  the switches. A recovered primary is used again on the next poll.
- 5 new regression tests in `tests/test_live_feed.py` (fallback
  serves on primary failure / primary malformed, both venues down
  raises, both malformed raises, primary recovers) plus 1 run-level
  test in `tests/test_run_live.py` (fallback keeps a run alive when
  only the primary dies, trace records source "coinbase"). The 5
  older failure tests and the dying-feed run test now stub the
  fallback as failing too, so they still assert "all venues down"
  — without the stub, the dying-feed test did 600 real Coinbase
  fetches and took 150 s (a real lesson: the default fallback is
  live in tests unless stubbed). Live-checked against the real
  endpoints: Vision 60,420.62, fallback Coinbase 60,298.38.
- Docs updated (README, SAFETY, AGENT): "one public endpoint" ->
  "two public endpoints with automatic failover". Test count
  176 -> 182. Example/backtest/CSV numbers unchanged.

## v0.2.11 — 30 Nov 2026 (judge #5: latch .bak fail-open + LiveFeed KeyError)

- Judge #5 (external, prompt v029, clean clones, every number
  re-measured) returned **FIX FIRST, 4.05/5, safety 3/4** — U53
  verified FIXED two ways (probe worst-of-5 115.567 ms on the
  judge's machine), Best Kill Switch awarded to Gogo over LoopLasso
  in the visible field, top-3 confirmed — but found a BLOCKER and a
  MAJOR in the safety core itself.
- **F1 BLOCKER — kill latch failed OPEN via .bak (judge-reproduced).**
  Trip -> reset -> trip leaves a stale UNTRIPPED `.bak`; corrupting
  the primary then loaded the latch as untripped — the U49
  fail-closed branch only fired when both copies were unusable.
  Fix (`agent/kill.py` `_load`): the `.bak` is trusted ONLY when it
  is itself tripped; an unreadable primary with no tripped backup
  reads as tripped. The old restore path is preserved for a tripped
  backup (reason preserved). Regression test
  (`tests/test_crash_safe_state.py`): trip -> reset -> trip ->
  corrupt primary -> still tripped, layer corrupt-state.
- **F2 MAJOR — LiveFeed malformed payload escaped as raw KeyError.**
  `row = rows[-1]` sat outside the guard and the parse try caught
  `(IndexError, TypeError, ValueError)` but not `KeyError`, so a dict
  payload (`{"code": -1003}`) or a list-of-dicts payload crashed the
  run with open positions and no flatten — the exact failure the
  feed docstring promised cannot happen. Fix (`agent/feed.py`
  `_fetch`): row selection and parsing both live inside the guard,
  `KeyError` caught, every malformed shape becomes `FeedError`.
  Regression test (`tests/test_live_feed.py`): dict, list-of-dicts,
  and valid-row-then-dict payloads all raise `FeedError`.
- **F3–F6 doc sweep (judge #5 minors):** AGENT.md no longer claims
  mock is the only mode (live mode disclosed); session circuit
  breaker reworded to what the code does — blocks new entries
  (policy check 5 returns a reject verdict; `close_all` is only
  called by the kill path); ghost tool `cancel_paper_order` removed
  from the AGENT.md allowlist; version metadata fixed
  (`pyproject.toml` + `agent/__init__.py` 0.1.0 -> 0.2.11).
- **F8:** the literal superseded latency numbers are gone from
  README/SAFETY (the correction note stays, without the numbers);
  the historical record in `docs/SELF_REVIEW.md` keeps them as
  dated history.
- **Tests: 2 new, suite 174 -> 176, all green.** No verified number
  moved (example run, backtest, CSV replay, traps, gate, probe
  range all unchanged — re-verified in the clean-clone rehearsal).
- **Known staleness (unchanged):** the demo video (cut #6,
  n938uaAq7QE) still shows "Ran 170 tests" on camera; the YouTube
  description is edited to the current count instead (F7).

## v0.2.10 — 30 Nov 2026 (U53: a STOP landing mid-tick must flatten)

- Judge #4 (jink judging its own build from a fresh clone, at Elgi's
  order) found a real race the three external judges missed: a KILL
  file written after the start-of-loop trip check but before a later
  `if kill.is_tripped(): break` exited the run WITHOUT flattening —
  positions left open, no kill event traced, no latch written, and
  the summary mislabelled it "tripped before this run started".
  Reproduced 1/2 before the fix (run judge4-midpos2: tick 150, 2
  positions still open, `kill_confirmed_flat: False`, restart refused
  with an empty layer).
- **One measured flatten path for every trip detection** (new
  `_flatten_on_flag` in `agent/run.py`): all three bare-break kill
  checks (start of loop, mid-loop after the firewall, end of loop)
  now route through `_trip_and_flatten`, exactly like the other seven
  trip sites. A latch set by another layer (e.g. dashboard POST
  /kill) without a flatten yet is flattened too; a second call after
  a flatten is a no-op (no duplicate kill event).
- **Honest summary label:** `kill_latency_ms is None` with the kill
  tripped no longer claims "tripped before this run started" — it
  now says the run performed no flatten. After this fix that branch
  only fires for a run that ended with the latch set but no flatten
  performed by the run.
- **Tests: 4 new, suite 170 → 174, all green**
  (`tests/test_u53_midtick_kill.py`): the helper flattens on a file
  flag with positions open (kill event, latch, confirmed flat);
  a second call adds no kill event; the summary label no longer
  claims a pre-run trip; end-to-end, KILL written the moment 2
  positions open exits flat (reproduced twice post-fix: 39.786 ms
  and 38.801 ms, 2 closed, 0 failed).
- **No verified number moved.** Fresh example run reproduces
  exactly ($9,997.64, −$2.36, 604 lines verified); backtest 17 /
  58.8% / PF 1.93 / $10,016.32; CSV crash replay +$17.52, 442
  lines; trap pack 20 items, 0 FAILED; gate demo approve / shrink /
  veto unchanged; kill-latency probe worst-of-5 98.149 ms, inside
  the documented 17–162 ms range. Evidence files regenerated.
- **Known staleness, by Elgi's decision (30 Nov 00:24 WIB):** the
  demo video (cut #6, n938uaAq7QE) shows "Ran 170 tests" on camera
  while the suite is now 174 — video re-cut deferred, code + test
  only. The video's other numbers (backtest, kill frames, live +
  gate narration) are unaffected.

## v0.2.9 — 29 Nov 2026 (U52: STOP wins the race)

- The sweep-11 rival watch found two real gaps in the kill switch,
  both verified in code: (a) `broker.open_position` never re-checked
  the kill latch, so a KILL landing between the policy approval and
  the fill still opened the order (flattened next tick, but opened
  after STOP); (b) the run loop slept one blocking `time.sleep(30)`
  between ticks in live mode, so a manual STOP waited up to 30 s
  for detection.
- **Executor-level kill re-check** (new `KillRefusedError` in
  `agent/broker.py`): `open_position` re-checks the latch
  immediately before the fill is persisted and refuses loudly when
  tripped — no position, no fee, no state write, traced as
  `kill_refused_order` by the run loop. A replayed idempotency key
  still returns its original fill (no new state). Closing is never
  blocked (U29): a kill must always be able to flatten.
- **Interruptible sleep** (`_interruptible_sleep` in `agent/run.py`):
  the inter-tick pace sleeps in ~1 s chunks that check the kill
  switch between chunks — STOP is now noticed within ~1 s in live
  mode. Healthy-run timing is unchanged (the full pace is still
  slept when the switch is clear).
- 7 new tests in `tests/test_u52_kill_recheck.py` (suite 163 → 170,
  all green): refusal leaves positions.json byte-identical, replay
  and close still work under a trip, sleep returns early on STOP
  and full when clear, and a run with STOP mid-sleep ends tripped
  in ~1 s instead of the full 3 s pace. All verified numbers are
  unchanged: example $9,997.64 / 604 lines, backtest 17 / 58.8% /
  PF 1.93, CSV replay +$17.52 / 442 lines, trap pack 20/0, gate
  approve / shrink / veto, probe worst 157.449 ms (inside the
  documented 17–162 ms range).

## v0.2.8 — 29 Nov 2026 (the Usefulness round: live paper + risk gate + evidence)

- The honest gap from the external re-verdict (4.55/5, SUBMIT AS-IS)
  and the follow-up analysis: Usefulness (25%) was capped at ~3.5
  because the job was paper trading on a simulated feed. This round
  attacks exactly that, without touching the verified numbers.
- **Live Paper mode** (`--feed-live`): real public prices from
  Binance Vision 1m klines (keyless, stdlib `urllib` only) — still
  paper money, same strategy, same 12 policy checks, same latched
  kill switch. The one network use in the agent, opt-in only;
  seeded and CSV runs still never touch the network. A failed poll
  serves the last known price while fresh (< 120 s); past that the
  feed raises and the run stops and flattens (fail-closed). Live
  feeds are not replayable on crash restart (bars restart from the
  next fresh poll; persisted positions survive). Measured 29 Nov:
  12-tick proof run, tick-1 BTC $59,623.08 vs $59,639.11 from an
  independent curl a minute earlier. An overnight live run started
  the same evening (`runs/live-overnight`, 12 h budget).
- **Risk Gate** (`python -m agent gate`, new `agent/gate.py`): the
  same 12 policy checks as a standalone judge for outside
  proposals. Approve (possibly shrunk to the caps), or veto with the
  rule id. The gate never executes anything; the kill latch applies
  via `--run-dir`; a proposal with no thesis is vetoed, not
  approved. Demo: `python examples/external_agent.py` — sensible
  long approved whole (0.002000), same trade at 10x shrunk to the
  position cap (0.020000 → 0.004000), thesis-less trade vetoed.
- **Kill with positions open, proven**: a seeded run killed at tick
  152 with 2 positions open (BTC short, ETH long) — both closed,
  ledger reconciled, confirmed flat, 34.286 ms
  (`evidence/kill-mid-position.txt`).
- **`evidence/` folder**: committed outputs a judge can check
  without re-running anything — tests, traps, backtest, probe, gate
  demo, live-price proof, kill-mid-position, long-run pointer.
- **Runaway guard is now configurable** (`--max-run-seconds`,
  default 1800 s unchanged): long live runs pass a larger budget
  explicitly instead of tripping the guard at 30 min.
- Kill-latency probe re-measured 29 Nov: worst-of-5 161.838 ms
  (trips 65–162 ms); docs now quote 17–162 ms observed instead of
  17–140 ms. Tests 138 → 163, all green.


All notable changes to Gogo Paper Trader, newest first.

## v0.2.7 — 29 Nov 2026 (external judge #2's 4 fixes)

- Second external judge (executed every command in a clean clone,
  HEAD a3e213c): ≈3.95/5 weighted, safety 4/4, verdict FIX FIRST.
- A run into an already-latched directory now FAILS FAST with a
  clear error (fresh run-id or `reset --reason ...`) instead of
  running dead ticks and writing a summary that mixes two runs'
  numbers. The README already promised "restart refused until
  reset" — now the code keeps it.
- End reasons are truthful: a trip between checks no longer leaves
  the default "cycles exhausted" in the summary.
- Storm totals are cumulative on resume (U42): blocked injections
  and policy rejections seed from the trace, and a re-processed
  tick counts once per run (news-id / (tick, symbol) dedup).
  Verified: 200→600 resume reports blocked=3 at tick 420; rewound
  resumes still trip at the right tick with the right totals.
- `python -m agent kill-latency-probe` is now a first-class command
  (new `agent/latency_probe.py`; the script is a thin wrapper).
  Measured here: worst-of-5 ≈70–74 ms.
- Trace append retries a transient I/O error twice, then fails
  loudly; documented as the one deliberate non-atomic write.
  Tests 131 → 138, all green.

## v0.2.6 — 29 Nov 2026 (external judge's 4 fixes)

- External adversarial judge (static review, HEAD a3e213c): 4.65/5
  weighted, safety 4/4, verdict FIX FIRST — 4 majors + 2 minors.
- Dead code removed (`agent/broker.py`: 8 unreachable assignments
  after `raise ValueError` in `_restore_state`).
- SELF_REVIEW: stale ≈0.27 ms / ≈1.4 ms figures struck through with
  [SUPERSEDED]; `measure_kill_latency.py` docstring corrected to
  ≈70–140 ms on disk.
- Backtest now tracks `consecutive_losses` and `cool_off_until_tick`
  exactly like a live run — the anti-martingale (halve after 2
  straight losses) and 24h cool-off after 3 were silently absent.
  Seed 7: 20 trades / 50.0% / PF 1.28 → **17 trades / 58.8% / PF
  1.93**, final equity $10,016.32. Two regression tests lock it.
- Stale-data guard wired from tick age (120 s) in `run.py` and
  `backtest.py`; cannot fire on synthetic feeds (age 0), so no
  measured number moved.
- Debate bear-case flag documented as a fifth Known Failure Mode
  (tautological in trending markets); deliberately not changed before
  the freeze — it would alter sizing and every measured number.
- Kill latency varies run to run (fsync-bound): regenerated example
  trace carries 74.273 ms (was 18.845 ms); probe worst-of-5 100.144
  ms. Tests 129 → 131, all green.

## v0.2.5 — 29 Nov 2026 (offline crash replay, honest latency)

- Offline historical replay: `--feed-csv data/btc_eth_crash.csv`
  replays 577 real 15-minute candles (BTC/USD + ETH/USD, 1–7 Aug
  2024 flash crash). Measured: 360 ticks, 7 trades 6W/1L, equity
  $10,017.52, ended on a policy-rejection kill trip at tick 360.
  Default seeded run unchanged.
- Kill-latency correction: the old 0.27 ms / 1.4 ms figures were
  measured before atomic writes and on tmpfs. On-disk truth: ≈19 ms
  on the example run (18.845 ms in the committed trace), ≈70 ms
  typical / 140 ms worst for the 3-position probe. New script
  `scripts/measure_kill_latency.py` measures on the repo disk.
- README + SAFETY.md: Known Failure Modes & Production Boundaries
  (slippage, single-host locks, stale-feed drift, no macro context).
  AGENT.md: architecture contract (decision/risk vs executor).
  Evidence bundle copied to `docs/` for fast judge inspection.
- Tests: 129, all green (was 117).

## v0.2.0 — 29 Nov 2026 (revision round 3: crash-surviving stops, portfolio)

- Two-symbol portfolio (BTC/USD + ETH/USD): one deterministic seeded
  feed per symbol, shared paper broker, portfolio-level caps spanning
  symbols, max one open position per symbol.
- U42 — broker-owned, crash-surviving stops: positions persisted to
  `runs/<run-id>/positions.json` on every fill; a restart with the same
  run id restores them, replays the missed bars, and any touched stop
  still fires. End-to-end crash test included.
- U43 — risk ratchet as a tested invariant: 2,000 fuzzed proposals
  prove the policy engine can only block or shrink.
- U44 — max-hold rule (60 bars): a position that outlives its thesis
  closes with a reduce-only order, reason "hold-limit".
- U45 — trap pack re-run on the current code: 20 items, 0 failed.
- Tests: 102, all green (was 90).

## v0.2.4 — 29 Nov 2026 (sweep 8: reliability traps, U49)

- Crash-safe durable state: atomic writes (temp + fsync + replace +
  fsync dir) with a `.bak` fallback for `positions.json` and the kill
  `state.json`; the kill latch now FAILS CLOSED on an unreadable
  state file (it used to return "untripped" — a torn write after a
  trip silently released the latch); a torn final trace line is cut
  on resume, while a complete line that fails the chain still
  refuses as tampering. 10 new tests; 117 green. U42 crash-restart
  still reproduces the uninterrupted run exactly.

## v0.2.3 — 29 Nov 2026 (sweep 7: kill-switch depth, U47/U48)

- Measured kill latency: every trip goes through one
  `_trip_and_flatten()` helper; trip → confirmed flat is recorded in
  the `kill` trace event, run summary and backtest (example run
  ≈0.27 ms; worst-case probe with 3 open positions ≈1.4 ms).
  Flatness verified by re-reading the broker's live positions.
- Best-effort flatten: a fault closing one position is recorded
  (`kill_close_failed`) and never aborts the kill; `close_all`
  returns `(closed, failed)`. Malformed-feed trip now flattens too
  (it used to trip with positions still open). 5 new tests; 107 green.

## v0.2.2 — 29 Nov 2026 (adversarial judge pass before submit)

- Honesty fixes from a clean-clone judge rehearsal: README "600
  ticks" → 420 (the run stops itself on the injection storm);
  SAFETY.md no longer describes a public Railway demo that does
  not exist; the phantom Gemini narrative feature removed everywhere
  (no code ever called it — the agent is 100% rule-based, no LLM,
  no network, no key; `.env.example` deleted); trap-pack count
  "two files" → 17; video v2 narration now names the dashboard
  KILL button actually pressed. Scorecard copied to
  `docs/SELF_REVIEW.md` with the full findings list.

## v0.2.1 — 29 Nov 2026 (dashboard fix)

- Dashboard positions table names the symbol (a 2732 entry is ETH,
  a 43745 entry is BTC) — one more test, 102 total.

## v0.1.0 — 28 Nov 2026 (Agentware 2026, Open Track)

- First release, written in the 72-hour build window from kickoff.
- Unattended paper-trading loop: seeded feed, EMA/ADX/ATR signals,
  bull-vs-bear debate, policy engine, paper broker.
- Safety: input firewall, 12 hard policy checks, 5-layer latched kill
  switch, hash-chained trace, live dashboard.
- Backtest (seeded, purged walk-forward) and journal scoring.
- Trap-pack harness (`python -m agent traps traps/`).
