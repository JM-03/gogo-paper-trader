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

**Run 2 outcome (ended 29 Nov ~22:42 WIB, tick 63):** Binance
Vision timed out a second time that night — same fail-closed
behaviour as run 1: kill latency 25.194 ms trip → confirmed
flat, 0 positions open, ledger reconciled, final equity
$10,000.00, trace 68 lines verified intact. Two feed-down
auto-trips in one night, both correct. The endpoint, not the
agent, is the unreliable part: no 12 h continuous run exists
yet, and the submission does not claim one — the long-run
evidence is the fail-closed mechanism working twice live.

**Run 3 started 30 Nov ~00:32 WIB** (new run-id
`live-overnight-3`, same command, on v0.2.10 code, feed verified
back up by an independent curl before restart: BTC 59907.51).
Same 12 h budget; same expectation (auto-trip at tick ~420 on
the injection storm). Healthy at start: tick 2, equity $10,000,
kill False.

**Run 3 outcome (ended 30 Nov ~01:39 WIB, tick 125):** Binance
Vision went down a third time that night — ETHUSDT fetch:
"Remote end closed connection without response" — same
fail-closed behaviour as runs 1–2: kill latency 36.812 ms trip
→ confirmed flat, 0 positions open, ledger reconciled, final
equity $10,000.00, trace 133 lines verified intact. Three
feed-down auto-trips in one night, all correct — and zero live
trades ever: run 3 died before the first-trade window (tick
150). The single-endpoint dependence is what v0.2.12 answers:
the live feed now falls back to Coinbase Exchange 1m candles
when Vision is down or malformed (U56), each tick recording
which venue served it. Run 4 restarts on v0.2.12 code.
