# Changelog

All notable changes to Gogo Paper Trader, newest first.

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
