# Run live-box-3

- Ticks: 270
- Trades opened: 4
- Trades closed: 4 (3 wins / 1 losses)
- Final equity: $9,999.98 (P&L $-0.02)
- Max drawdown: 0.02%
- Blocked injections: 1
- Policy rejections: 6
- Kill switch: TRIPPED (auto) — 3 consecutive policy rejections
- Kill latency: 3.885 ms trip → confirmed flat (0 closed, 0 failed)
- End reason: kill switch auto-tripped (policy rejections)
- Trace: runs/live-box-3/trace.jsonl

Every claim above is backed by `trace.jsonl` in this directory; verify it with `python -m agent verify <run-dir>`.
