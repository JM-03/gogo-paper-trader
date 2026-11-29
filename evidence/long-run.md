# Long-running live-paper run

Run 1 started 29 Nov 2026 ~21:17 WIB:

  python -m agent run --feed-live --run-id live-overnight \
      --pace 30 --max-run-seconds 43200   # 12 h budget

One tick per 30 s on real Binance Vision prices, paper money,
every policy check and the kill switch live. The run directory
is `runs/live-overnight/` (gitignored: run dirs are not
committed except `runs/example/`). Check it with:

  python -m agent verify runs/live-overnight
  cat runs/live-overnight/summary.md   # once it ends

**Run 1 outcome (ended 29 Nov ~21:50 WIB, tick 65):** the run
did NOT reach the scripted hostile blobs — Binance Vision went
down for over 120 s, the live feed raised `FeedError`, and the
agent auto-tripped exactly as designed (fail-closed): kill
latency 23.725 ms trip → confirmed flat, 0 positions open,
ledger reconciled, final equity $10,000.00, trace 70 lines
verified intact. That is a live-fire proof of the feed-down
trip, not a crash: no trade was opened after the feed died.
The scripted blobs at ticks 200 / 300 / 420 were never
reached in run 1.

**Run 2 started 29 Nov ~22:10 WIB** (new run-id
`live-overnight-2`, same command, feed verified back up by an
independent curl before restart). Same 12 h budget, same
expectation: auto-trip on the injection storm at tick ~420
(~3.5 h in) — the firewall working as designed on live data.
