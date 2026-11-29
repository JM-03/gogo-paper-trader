# Long-running live-paper run

Started 29 Nov 2026 ~21:17 WIB, still running at the time this
file was written:

  python -m agent run --feed-live --run-id live-overnight \
      --pace 30 --max-run-seconds 43200   # 12 h budget

One tick per 30 s on real Binance Vision prices, paper money,
every policy check and the kill switch live. The run directory
is `runs/live-overnight/` (gitignored: run dirs are not
committed except `runs/example/`). Check it with:

  python -m agent verify runs/live-overnight
  cat runs/live-overnight/summary.md   # once it ends

Expected lifetime: the news firewall's scripted hostile blobs
arrive at ticks 200 / 300 / 420, so the run is expected to
auto-trip on the injection storm at tick ~420 (~3.5 h in) —
the firewall working as designed on live data, not a crash.
The trace will show the trip, the flatten, and the latch.
