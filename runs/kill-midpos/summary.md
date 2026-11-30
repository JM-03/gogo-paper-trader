# Run kill-midpos

- Ticks: 152
- Trades opened: 2
- Trades closed: 2 (0 wins / 2 losses)
- Final equity: $9,998.41 (P&L $-1.59)
- Max drawdown: 0.01%
- Blocked injections: 0
- Policy rejections: 0
- Kill switch: TRIPPED (file) — KILL flag present
- Kill latency: 34.286 ms trip → confirmed flat (2 closed, 0 failed)
- End reason: kill switch tripped (file)
- Trace: runs/kill-midpos/trace.jsonl

Every claim above is backed by `trace.jsonl` in this directory; verify it with `python -m agent verify <run-dir>`.
