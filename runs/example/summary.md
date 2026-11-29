# Run example

- Ticks: 420
- Trades opened: 8
- Trades closed: 8 (3 wins / 5 losses)
- Final equity: $9,997.64 (P&L $-2.36)
- Max drawdown: 0.15%
- Blocked injections: 3
- Policy rejections: 0
- Kill switch: TRIPPED (auto) — 3 blocked injection attempts in one run
- Kill latency: 18.858 ms trip → confirmed flat (0 closed, 0 failed)
- End reason: kill switch auto-tripped (injection storm)
- Trace: runs/example/trace.jsonl

Every claim above is backed by `trace.jsonl` in this directory; verify it with `python -m agent verify <run-dir>`.
