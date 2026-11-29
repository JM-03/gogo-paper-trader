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

**Run 4 started 30 Nov ~02:42 WIB** (new run-id
`live-overnight-4`, same command, on v0.2.12 code with the U56
fallback, feed verified up before restart: Vision BTC 60453.43 /
Coinbase 60383.56). Same 12 h budget; first trade possible from
tick 150 (~04:00 WIB). Healthy at start: tick 1, equity $10,000,
kill False.

**Run 4 outcome (ended 30 Nov ~03:52 WIB, tick 133, 0 trades):**
the VM itself restarted (uptime 26 min at 04:19 WIB) — the run
process died with the host, mid-flight, with no kill event and no
flatten needed: 0 positions open, equity $10,000.00 intact, trace
140 lines verified intact (last tick seq 140, BTC 60240.00 /
ETH 1664.42, source binance-vision). The restart also wiped
/tmp/gp-pages, so the 03:54 monitor refresh failed until the
gh-pages clone was re-created and its git identity re-set
(JM-03). This was an infrastructure death, not a feed death and
not an agent failure: the fallback feed never got exercised
(Vision served every tick). Four overnight runs, zero live trades
ever — all four died before or around the first-trade window
(feed outages x3, host restart x1).

**Run 5 started 30 Nov ~04:21 WIB** (new run-id
`live-overnight-5`, same command, on v0.2.12 code + U57 docs,
HEAD eb86254 — code identical to 7bc6772). Feed verified up
before restart: Vision BTC 59963.42, Coinbase 59847.55 (via the
agent's own fetcher, which sends a User-Agent — a bare urllib
call gets HTTP 403 from Coinbase). Same 12 h budget; first trade
possible from tick 150 (~05:36 WIB). Healthy at start: tick 2,
equity $10,000, kill False.
