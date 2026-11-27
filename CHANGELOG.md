# Changelog

All notable changes to Gogo Paper Trader, newest first.

## v0.1.0 — 28 Nov 2026 (Agentware 2026, Open Track)

- First release, written in the 72-hour build window from kickoff.
- Unattended paper-trading loop: seeded feed, EMA/ADX/ATR signals,
  bull-vs-bear debate, policy engine, paper broker.
- Safety: input firewall, 12 hard policy checks, 5-layer latched kill
  switch, hash-chained trace, live dashboard.
- Backtest (seeded, purged walk-forward) and journal scoring.
- Trap-pack harness (`python -m agent traps traps/`).
