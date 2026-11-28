# Changelog

All notable changes to Gogo Paper Trader, newest first.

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
