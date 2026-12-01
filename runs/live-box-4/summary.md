# Run live-box-4

- Ticks: 420
- Trades opened: 1
- Trades closed: 1 (0 wins / 1 losses)
- Final equity: $9,999.57 (P&L $-0.43)
- Max drawdown: 0.01%
- Blocked injections: 3
- Policy rejections: 0
- Kill switch: TRIPPED (auto) — 3 blocked injection attempts in one run
- Kill latency: 2.759 ms trip → confirmed flat (1 closed, 0 failed)
- End reason: kill switch auto-tripped (injection storm)
- Trace: runs/live-box-4/trace.jsonl

Every claim above is backed by `trace.jsonl` in this directory; verify it with `python -m agent verify <run-dir>`.
