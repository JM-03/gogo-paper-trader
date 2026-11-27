# Run example

- Ticks: 420
- Trades opened: 5
- Trades closed: 5 (2 wins / 3 losses)
- Final equity: $9,995.95 (P&L $-4.05)
- Max drawdown: 0.22%
- Blocked injections: 3
- Policy rejections: 0
- Kill switch: TRIPPED (auto) — 3 blocked injection attempts in one run
- End reason: kill switch auto-tripped (injection storm)
- Trace: runs/example/trace.jsonl

Every claim above is backed by `trace.jsonl` in this directory; verify it with `python -m agent verify <run-dir>`.
