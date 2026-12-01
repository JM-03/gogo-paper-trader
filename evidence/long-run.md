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

**Run 5 outcome (ended 30 Nov ~06:02 WIB, tick 192): the FIRST
live trades.** At tick 150 — the first possible tick after
warm-up — the agent opened two shorts: BTC/USD 0.0033654 @
59414.93 and ETH/USD 0.1220219 @ 1638.62. Two more ETH short
orders followed (tick 170 @ 1633.04, tick 180 @ 1637.555);
at death the book held BTC short from tick 150 and ETH short
from tick 180, equity $9,999.13 (P&L -$0.87), kill untripped,
feed Binance Vision throughout. Death was the SECOND VM restart
of the night (~06:02 WIB, uptime 4 min at 06:06 WIB) — the run
died mid-flight with 2 paper positions open; nothing to flatten
(the run is dead, the positions are paper-only ledger entries,
no real money at stake). Trace verified intact (192 ticks + 4
orders + 2 fills). The restart also killed the in-flight
YouTube upload retry and wiped /tmp/gp-pages a second time
(monitor fixed by hand again, same identity fix). Lesson
recorded: a 12 h continuous run cannot be promised on this host
— deployments replace the VM roughly hourly; the long-run
evidence is the fail-closed mechanism working live (3 feed-down
auto-trips + 2 host-restart deaths, $10,000 intact every time)
plus run 5's first real live trades.

**Run 6 started 30 Nov ~06:07 WIB** (new run-id
`live-overnight-6`, same command, HEAD 4f1e0f1 — code identical
to 7bc6772). Feed verified up before restart: Vision BTC 58807.32,
Coinbase 58894.40. Same 12 h budget; first trade possible from
tick 150 (~07:22 WIB). Healthy at start: tick 2, equity $10,000,
kill False.

**Run 6 outcome (ended 30 Nov ~07:12 WIB, tick 130, 0 trades):**
kill switch auto-tripped on a DUAL feed failure — "live feed
BTCUSDT: primary and fallback both failed". Trip → confirmed
flat in 36.556 ms, 0 positions, ledger reconciled, final equity
$10,000.00, trace 138 lines verified intact. The U56 fallback
DID work live first: 10 of 130 ticks were served by Coinbase
(119 by Vision) — the run survived 10 Vision failures and only
died when both venues failed at once. Feeds were back up within
minutes (Vision BTC 60110.55 / Coinbase 59972.48 at ~08:08 WIB),
so this reads as a transient dual outage (or a host-egress
blip), not a code bug. A third VM restart followed ~08:04 WIB
(uptime 4 min) — run 6 was already dead, so it killed only the
dashboard and /tmp again. Six overnight runs: three feed-down
auto-trips (runs 1–3, 6), two host-restart deaths (runs 4–5),
one run with live trades (run 5: 4 orders, 2 shorts, -$0.87).

**Run 7 started 30 Nov ~08:09 WIB** (new run-id
`live-overnight-7`, same command, HEAD 09d8701 — code identical
to 7bc6772). Feed verified up before restart: Vision BTC 60110.55,
Coinbase 59972.48. Same 12 h budget; first trade possible from
tick 150 (~09:24 WIB). Healthy at start: tick 2, equity $10,000,
kill False.

**Run 7 outcome (ended 30 Nov ~10:39 WIB, tick 270, 0 trades):**
kill switch auto-tripped on **3 consecutive policy rejections**
— the first live trip on a "no edge" condition, not a feed
outage or a host restart. BTC ranged 59,661–60,565 (±0.75%)
over 267 ticks; the strategy's only three signals (ticks 250,
260, 270, ADX 20.3–21.2, R:R 1.50) were all vetoed on
EV_NEGATIVE (-0.058R, -0.059R, -0.041R): with a ~113-pt stop on
a ~60k entry, the 10 bps fee alone is ~0.53R, so the gate
correctly refuses trades whose edge the fees eat. Trip →
confirmed flat in **26.27 ms**, 0 positions, ledger reconciled,
final equity $10,000.00, max DD 0.0%, trace 295 lines verified
intact. The firewall also blocked a scripted hostile injection
live at tick 200. Seven overnight runs: four feed/no-edge
auto-trips (runs 1–3, 6, 7), two host-restart deaths (runs
4–5), one run with live trades (run 5: 4 orders, 2 shorts,
-$0.87). A 12 h continuous run cannot be promised on this host
— deployments replace the VM roughly hourly — but every death
so far has been fail-closed with $10,000 intact.

**Run 8 started 30 Nov ~10:40 WIB** (new run-id
`live-overnight-8`, same command, HEAD 23c813b / v0.2.15 —
U58 abort + U59 hold clock + U60 probe label). Same 12 h
budget; first trade possible from tick 150. Healthy at start:
tick 2, equity $10,000, kill False.

**Run 8 outcome (ended 30 Nov ~10:48 WIB, tick 14, 0 trades):**
killed by the FOURTH VM restart (deployment replaced the host
~10:48 WIB), 6 minutes after starting. 0 trades, $10,000
intact, kill untripped, trace verified intact. The restart also
killed the dashboard serve and corrupted the in-progress v3
video render (moov atom missing — re-rendered after recovery).
Eight runs: four feed/no-edge auto-trips (1–3, 6, 7), three
host-restart deaths (4, 5, 8), one run with live trades (run 5).

**Run 9 outcome (ended 30 Nov ~12:15 WIB, tick 162, 1 trade):**
killed by the FIFTH VM restart (deployment replaced the host,
uptime 8 min at 12:22 WIB). First trade of the run: tick 160,
ETH/USD long 0.1188785 @ 1,682.758 (ADX 57.8, R:R 1.50, win_prob
0.65, policy APPROVED, stop 1,678.708, target 1,687.913) —
the run's only trade. At death it held that 1 paper position
open, equity $9,999.68, kill untripped, trace 176 lines verified
intact (`python -m agent verify` — chain intact). No real money
at stake. Nine runs: four feed/no-edge auto-trips (1–3, 6, 7),
four host-restart deaths (4, 5, 8, 9), two runs with live trades
(5, 9).

**Run 10 outcome (ended 30 Nov ~13:47 WIB, tick 160, 0 trades):**
AUTO-TRIP on 3 consecutive policy rejections — the same "no
edge" pattern as run 7 (second such trip). Last veto: BTC/USD
EV_NEGATIVE −0.402R at tick 160. Kill: layer auto, 34.352 ms,
confirmed_flat true, ledger_reconciled true, positions_closed
0. Final equity $10,000, P&L $0, max DD 0.0%, 0 injections
blocked, trace 177 lines verified intact. First run on the
v0.2.16/U61 code (HEAD a6a5126) — the gate-as-entry-point
change did not alter live behaviour (0 trades, same veto
shape as run 7). Ten runs: five feed/no-edge auto-trips
(1–3, 6, 7, 10), four host-restart deaths (4, 5, 8, 9), two
runs with live trades (5, 9).

**Run 11 outcome (ended 30 Nov ~14:12 WIB, tick 19, 0 trades):**
killed by the SIXTH VM restart (deployment replaced the host,
uptime 3 min at 14:15 WIB), 11 minutes after starting. 0
trades, $10,000 intact, kill untripped, trace 20 lines verified
intact. The restart also wiped /tmp/gp-pages; the monitor cron
self-healed (re-clone + git identity) and published the final
tick 19 state (commit 49a7214). Eleven runs: five feed/no-edge
auto-trips (1–3, 6, 7, 10), five host-restart deaths (4, 5, 8,
9, 11), two runs with live trades (5, 9).

**Run 12 outcome (ended 30 Nov ~15:43 WIB, tick 160, 0 trades):**
AUTO-TRIP on 3 consecutive policy rejections (same no-edge
pattern as runs 7 and 10; last veto BTC/USD EV_NEGATIVE
−0.074R). Kill: layer auto, 30.178 ms, confirmed_flat true,
ledger_reconciled true, positions_closed 0; final equity
$10,000, P&L $0, max DD 0.0%, 0 trades, trace 177 lines
verified intact. Second run on U61 code — live behaviour
unchanged (0 trades, same veto shape as run 10). Note: the run
watchdog FAILED to start run 13 — its pgrep pattern matched
the cron worker's own job-body text and reported "alive" for
~20 min after the trip; fixed the same day (tight argv pattern
+ numbered run-id check + WIB freeze clock) and run 13 was
started by a hand-test of the fixed script. Twelve runs: seven
feed/no-edge auto-trips (1–3, 6, 7, 10, 12), five host-restart
deaths (4, 5, 8, 9, 11), two runs with live trades (5, 9).

**Run 13 outcome (ended 30 Nov ~16:37 WIB, tick 48, 0 trades):**
killed by the SEVENTH VM restart (deployment replaced the host,
uptime 3 min at 16:40 WIB), 26 minutes after starting. 0
trades, $10,000 intact, kill untripped, trace 51 lines verified
intact. The FIXED watchdog proved itself end-to-end on the cron
path: at 16:39:37 WIB it found no live run and started run 14
(PID 2013) + restarted the dashboard serve (HTTP 200) within
~2 min of the restart. Thirteen runs: seven feed/no-edge
auto-trips (1–3, 6, 7, 10, 12), six host-restart deaths (4, 5,
8, 9, 11, 13), two runs with live trades (5, 9).

**Run 14 outcome (ended 30 Nov 18:03 WIB, tick 160, 0 trades):**
auto-trip on 3 consecutive policy rejections (same no-edge pattern
as runs 7/10/12), kill 31.258 ms, confirmed flat, $10,000 intact,
trace 177 lines verified. The watchdog started run 15 (PID 20742)
— alive, tick 32 @ ~18:19 WIB.

**live-box-2 outcome (Simular Box, ended ~17:35 WIB, tick 160, 0 trades):**
the PRIMARY box run auto-tripped on the same 3-rejection pattern,
kill 2.734 ms trip → confirmed flat (the box is ~10x faster than
the VM on the kill path, matching the probe), $10,000 intact,
trace 177 lines verified ON THE BOX, chain intact (kill event seq
176). Longest stable run of the day on a single host: ~1h25m of
ticks, zero host restarts. Gap noted honestly: the trip was only
noticed ~18:21 WIB — no watchdog covers the box yet, so it sat
dead ~45 min. Restarted detached (setsid) as live-box-3 (PID 2454),
tick 3 @ ~18:23 WIB, BTC 59,721, $10,000.

Fifteen VM runs: eight feed/no-edge auto-trips (1–3, 6, 7, 10, 12,
14), six host-restart deaths (4, 5, 8, 9, 11, 13), two runs with
live trades (5, 9). Box runs: live-box-1 died tick 20 (launch
error, not detached), live-box-2 auto-tripped tick 160, live-box-3
running.

Run 15 (started ~18:03–18:07 WIB by the watchdog after run 14's
trip): DIED tick ~90 ~18:49 WIB — VM restart #8 (host uptime 5 min
at 18:55 check), kill untripped, $10,000 intact, trace 91 lines
verified. Watchdog restarted run 16 (PID 2521) + dashboard serve
(HTTP 200) at 18:54 WIB. Sixteen VM runs: 8 auto-trips, 7
host-restart deaths (4, 5, 8, 9, 11, 13, 15), 2 with live trades.

Run 16 (started 18:54 WIB by the watchdog after run 15's restart
death): ENDED tick 136 ~20:1x WIB — DUAL feed failure (Vision +
Coinbase both down), auto-trip layer auto, kill 24.54 ms,
confirmed flat, ledger reconciled, $10,000 intact, 0 trades,
trace 144 lines verified. Watchdog started run 17 (PID 19482).
Seventeen VM runs: 9 feed/no-edge auto-trips (1–3, 6, 7, 10, 12,
14, 16), 7 host-restart deaths (4, 5, 8, 9, 11, 13, 15), 2 runs
with live trades (5, 9). Kill trips to date (live + kill-midpos
demo): 10.

Run 17 (started ~20:1x WIB by the watchdog after run 16's dual-feed
auto-trip): DIED tick 51 ~20:41 WIB — VM restart #9 (uptime 12 min
at the 20:53 check; the same restart killed the judge #7 launch
exec mid-flight), 0 trades, $10,000 intact, kill untripped, trace
54 lines verified, chain intact. Last tick was served by Coinbase
(Vision failing at that moment — fallback working as designed).
Watchdog started run 18 at 20:44:53 WIB + restarted the dashboard
serve (HTTP 200).
Eighteen VM runs: 9 feed/no-edge auto-trips (1–3, 6, 7, 10, 12,
14, 16), 8 host-restart deaths (4, 5, 8, 9, 11, 13, 15, 17), 2 runs
with live trades (5, 9). Kill trips to date (live + kill-midpos
demo): 10.

Simular Box live-box-3 (started 18:22 WIB, host utama): ENDED tick
270 ~21:00 WIB — AUTO-TRIP on 3 consecutive policy rejections,
kill layer auto, kill latency 3.885 ms trip → confirmed flat
(0 closed, 0 failed), equity $9,999.98 (P&L -$0.02), 4 trades
opened and closed (3 wins / 1 loss), max DD 0.02%, blocked
injections 1, policy rejections 6. Longest single-host run of
the day (~2 h 40 m, zero host restarts). Trace copied back from
the box 1 Dec ~21:2x WIB (base64/gzip transfer, sha256-verified
byte-exact) and committed as runs/live-box-3/ (commit 146e699):
329 lines verified, chain intact. Box hibernated 21:00 WIB for credit rationing
(op HJHFFJOUWR57M5O52AHZK7HCCS), state=hibernated verified,
burn stopped. Box totals: 3 runs (box-1 died tick 20 at launch,
box-2 trip tick 160, box-3 trip tick 270), 2 auto-trips, 0
host-restart deaths.

Run 18 (started 20:44:53 WIB, auto-started by the watchdog after
run 17): DIED tick 175 ~22:17 WIB in VM restart #10 (uptime 9 min
at 22:26 check; /tmp wiped, monitor publish failed on missing
gp-pages clone — republished by hand 22:25 WIB, run 19 tick 10).
THIRD run with live trades: tick 160 BTC short 0.0033952 @
58,881.62; tick 170 ETH short 0.1221862 @ 1,635.98 — both still
open at death (positions.json, closed: []), equity $9,998.83
(-$1.17, fees + mark-to-market). Kill untripped, no end reason
(died mid-flight, not a trip). Trace 190 lines verified, chain
intact. Tally: 19 VM runs started; 9 auto-trips, 9 restart
deaths, 3 with live trades (runs 5, 9, 18). Submission filed
21:39 WIB (tally.so/r/WJzRbk, HEAD ce9519a) — live runs now feed
the public monitor only; they no longer gate the score.

Run 19 (started ~22:19 WIB by the watchdog after run 18): DIED
tick 242 ~00:28 WIB in VM restart #11 (uptime 5 min at 00:33
check; /tmp wiped again — monitor cron self-healed the gp-pages
clone and published run 20 tick 4). FOURTH run with live trades
and the FIRST with CLOSED WINNING trades: tick 150 opened BTC
long 0.0034 @ 58,833.50 + ETH long 0.122547 @ 1,632.61; tick 214
BTC closed at target @ 59,066.81 (+$0.59); tick 218 ETH closed
at target @ 1,640.77 (+$0.80); realised +$1.39, equity
$10,000.99 (+$0.99 after fees), flat at death, kill untripped.
Trace 275 lines verified, chain intact. Tally: 20 VM runs
started; 9 auto-trips, 10 restart deaths, 4 with live trades
(runs 5, 9, 18, 19), 1 with closed wins (run 19).

Run 20 (started ~00:29 WIB by the watchdog, the LAST VM run):
ENDED tick 160 ~01:54 WIB — AUTO-TRIP on 3 consecutive policy
rejections, kill layer auto, 27.238 ms trip → confirmed flat
(0 closed, 0 failed), equity $10,000, 0 trades, trace 177 lines
verified, chain intact (kill event seq 176). No positions.json in
the run dir — no trade was ever opened, so the broker never wrote
one; the outcome is fully established by trace + summary + state.
VM restart #12 followed ~02:23 WIB (uptime 2 min at 02:25 check)
with nothing live to kill; the dashboard serve is back UP (HTTP
200) after the restart — the 01:26 watchdog fix (post-freeze serve
check) proven working in production. No new VM run will start
(freeze passed). The VM live feed is over: 20 runs, 10 auto-trips,
10 restart deaths, 4 with live trades (5, 9, 18, 19), 1 with closed
wins (19, +$1.39). Kill trips to date (live + kill-midpos): 11.
The public monitor now holds run 20's final state until the box
blocks start tonight 19:00 WIB.

Simular Box live-box-4 (block 1, started 21:00 WIB 1 Dec, first run
under the 21:00-01:00 rationing window): ENDED tick 420 ~00:35 WIB
2 Dec — AUTO-TRIP on injection storm (3 blocked injection attempts
in one run; the scripted hostile news blobs at ticks 200/300/420
were all blocked by the firewall, the third block tripping the
kill). Kill layer auto, 2.759 ms trip → confirmed flat (1 position
closed, 0 failed, ledger reconciled). One trade: ETH/USD short
opened tick 360 @ 1,687.50, closed by kill-exit tick 420 @ 1,687.78,
P&L -$0.23 (total -$0.43 after fees), final equity $9,999.57, max
DD 0.01%. Longest box run yet (~3 h 35 m, zero host restarts).
Trace synced live to the VM by the new sync_box_live.py (5-min
monitor ticks) and committed as runs/live-box-4/ (commit 06a580f):
456 lines verified, chain intact; all 6 files sha256-verified
byte-exact vs the box. The box watchdog restarted live-box-5 at
00:39 WIB inside the same block; block-off at 01:00 WIB clean-kills
it and hibernates the box. Box totals: 5 runs started (box-1 died
tick 20 at launch, box-2 trip tick 160, box-3 trip tick 270,
box-4 trip tick 420, box-5 running), 3 completed auto-trips,
0 host-restart deaths.
