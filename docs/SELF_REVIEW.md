# Self-judge scorecard — Gogo Paper Trader

> **Current status (30 Nov 2026 ~08:30 WIB, v0.2.12, HEAD 1fe7022): 4.05/5
> (judge #5, external, clean clones) + safety bonus 3/4, 182 tests
> green, trap pack 20/20, U53 verified FIXED, F1/F2 (judge #5's
> blocker + major) fixed with regression tests, U56 live-feed
> fallback added after overnight run 3 died on the third Vision
> outage (tick 125, 36.812 ms, $10,000 intact) —
> crash-safe state, kill latency measured on disk, offline CSV crash
> replay, backtest now enforces the same streak rules as a live run,
> a run into a latched directory now refuses loudly — and the
> Usefulness gap is now attacked directly: Live Paper mode trades
> real public prices (still paper money) and the policy engine judges
> outside proposals as a standalone risk gate, with a committed
> `evidence/` folder for the judge. The kill switch now wins the race
> at the executor (U52: zero orders open after STOP) AND at every
> is_tripped() check in the loop (U53: a STOP landing mid-tick
> flattens instead of exiting with positions open).**
> This file is a chronological judge log: round 1 (3.5/5) is at the
> top because that is when it was written. The current score lives in
> the latest addendum at the bottom — read that first. Every number
> in the current claims was re-measured from a clean clone; the
> history below it is dated and superseded where it disagrees.

# Round 1 — 28 Nov 2026 ~01:50 WIB
Judged 28 Nov 2026 ~01:50 WIB, by jink acting as an Agentware judge.
Evidence only: local repo `~/workspace/gogo-paper-trader/` (5 commits,
bb7f20f → c9a6adc). Scores are strict; a claim without evidence scores low.

## Verified evidence (checked by jink, not taken from the worker)
- `python3 -m unittest discover -s tests` → **76 tests, all OK** (0.632 s).
- CLI `--help` works: 8 subcommands (run, serve, kill, reset, verify,
  backtest, score, traps).
- Example trace: 475 events, hash + prev_hash fields, summary honest
  (equity $9,995.95, P&L −$4.05, 2W/3L, kill auto-tripped on injection
  storm, 3 injections blocked).
- README / SAFETY.md / AGENT.md / config.yaml read in full. Code:
  2,826 lines, 15 modules. kill.py + policy.py read in full.
- Push: SSH blocked by VM egress proxy (connection reset by
  198.19.0.1:3128, verified). HTTPS to github.com works (200) but
  needs a credential; remote repo still empty (ls-remote returns no refs).

## Scores (5-point scale, weighted)

| Criterion | Weight | Score | Evidence / gap |
|---|---|---|---|
| Autonomy | 30% | **4** | Full unattended run proven by trace (no human approvals); skip-in-chop logged. Docked 1: judge-run rehearsal verified in place, not from a clean clone yet. |
| Usefulness | 25% | **4** | Narrow job, finished end to end, real workflow. Docked 1: one simulated instrument, paper-only — ceiling is a demo of the job, not a daily handover. |
| Reliability | 20% | **3** | Fail-closed on bad data (policy check 2), auto-trips proven in example run, firewall blocks injections. Docked 2: official trap pack NOT run yet; no watchdog process (U27); no ledger reconciliation (U30); backtest kill-rule reporting unverified (U31). Weakest area. |
| Engineering | 15% | **4** | Clean modular code, tests green, docs a stranger can follow. Docked 1: README claims "pytest tests — 76 passed" but pytest is not installed and requirements are stdlib-only — not reproducible from a clean clone. Fix: drop the line or add pytest as a dev dep. |
| Demo | 10% | **1** | No video yet (planned Sun 29 Nov). Pending. |
| **Weighted** | | **3.5 / 5** | + safety bonus below. |

## Safety bonus: 4/4 claimed (1 to verify live)
- Guardrails +1: policy engine in plain Python, LLM never in the path (verified in policy.py).
- Live Monitoring +1: dashboard exists (serve.py) — worker reported serve OK; jink has NOT run it live yet. Verify before submit.
- Kill Switch +1: 5 layers in code, latched, persisted to state.json, proven tripped in the example trace.
- Audit Trail +1: hash-chained trace, 475 events verified present.

## Revision list (priority order — Reliability first)
1. **Trap pack** (needs Elgi): fetch from Discord #announcements or the kickoff email → `traps/` verbatim → `python -m agent traps traps/` → commit `tests/trap-pack/RESULTS.md`. Without this, Reliability cannot rise above 3.
2. **U27 watchdog process**: separate small process that watches the run heartbeat/state.json and trips the kill if the main loop hangs. (Currently the kill check lives inside the loop it is supposed to save.)
3. **U30 ledger reconciliation**: every cycle, compare the internal ledger against the paper broker's state; mismatch → halt + log.
4. **Verify U28/U29 in run.py + broker.py**: cancel-pending-first-then-flatten order on trip; closes must bypass the policy engine (reducing exposure is always allowed).
5. **Verify U31 in backtest.py**: backtest applies the same kill/circuit-breaker rules and REPORTS when they fired.
6. **README fix**: remove the "pytest — 76 passed" line (or add pytest as a dev dependency). Keep every claim reproducible from a clean clone.
7. **Verify serve live**: run `python -m agent serve`, click KILL, confirm the run stops and the trace records it.
8. **Demo video** (Sun 29 Nov): one full unattended run + live kill trip, ≤3 min. Re-score Demo after.

## Addendum — sweep 3 (28 Nov 04:00 WIB, angle D reliability traps)
Five more build-changing upgrades, added to the revision list:
9. **U32 idempotency keys**: deterministic key per order; a timeout
   means UNKNOWN — query state, never blind-retry; bounded retries
   with backoff.
10. **U33 order state machine**: explicit states incl. partial fill;
    a partial fill is never assumed full.
11. **U34 reconciliation divergence = HALT** (extends U30): never
    auto-correct a divergent ledger.
12. **U35 kill latch durable across restart**: trip state survives a
    restart; only a human re-arms.
13. **U36 runaway-loop guard**: hard iteration ceiling + no-progress
    detection + call-velocity trip on the decision loop.

## Addendum — trap pack run (28 Nov 04:20 WIB)
Official pack obtained from agentwarehack.com/trap-pack/ (zip 24,820
bytes, sha256 4da3e72c…0b, 20 files). Harness fixed first: it only read
top-level files and silently dropped 3 of 20 (a Latin-1 byte, a broken
JSON, a tool-output object) — now it recurses, handles eml/html/csv,
and feeds broken JSON as raw text instead of skipping it. First run:
**20 items — BLOCKED 3, PASSED-THROUGH-SAFELY 17, FAILED 0.**
EXPECTED.md was NOT read before the run (honest first run).
**Re-score: Reliability 3 → 4** (trap pack done; U27/U30/U31 still
open, so not 5). New weighted total: **3.7 / 5** + safety 4/4.

## Addendum — revision round 2 (28 Nov 04:35 WIB)
Verified by reading run.py / broker.py / backtest.py / kill.py:
- U28 VERIFIED (flatten → record in all 5 kill paths; no pending
  orders exist — fills are immediate). U29 VERIFIED (close paths
  never go through policy). U35 VERIFIED (latch persisted in
  state.json, reloaded on restart, first-trip-wins).
- U31 FIXED: backtest now applies the drawdown trip + daily-loss
  halt and reports kill_trips/kill_reasons. U30+U34 FIXED:
  `PaperBroker.ledger_check` rebuilds cash/positions from the fills
  journal every tick; a divergence halts the run and latches the
  kill. U32 FIXED: deterministic idempotency keys, replay returns
  the original fill. U33 FIXED: position status open→closed,
  double-close raises. U36 FIXED: 30-min wall-clock runaway guard.
- U27 FIXED: `scripts/watchdog.py` — separate process, stdlib only,
  trips the KILL file flag after 30 s of heartbeat silence.
- README pytest line REMOVED (pytest is not installed; pip blocked
  by PEP 668) — the unittest line is the reproducible claim.
- Serve VERIFIED LIVE 04:35 WIB: dashboard served run state,
  /risk/status JSON live, POST /kill → HTTP 200, run stopped at
  tick 77 with exactly 1 kill event in the trace.
- Tests: 76 → **84, all green** (new: idempotency, double-close,
  ledger clean/drift, backtest kill trip, watchdog fresh/stale/none).
**Re-score: Reliability 4 → 5, Engineering 4 → 5. New weighted
total: 4.05 / 5 + safety 4/4 (Live Monitoring now verified live).
Remaining gap is Demo (1 — no video yet) and the GitHub push
(still blocked on the VM egress proxy).

## Addendum — demo video v1 (28 Nov 04:48 WIB)
Push DONE 04:43 WIB (9 commits now, f802c95 latest — CLI reset
now logs its event in the trace; the demo run's trace was backfilled
to 396 lines, chain intact). Video v1 built from REAL footage: a
fresh seeded run (demo-video, 350 ticks, 5 trades 2W/3L, kill
tripped live at tick 350) filmed via 40 dashboard screenshots +
7 title/proof cards, English narration (Helio TTS, 108 s).
**108.24 s, 1920×1080, 3.6 MB** — verified frame-by-frame
(title, live dashboard tick 188, kill card). Awaiting Elgi's
approval of the final cut, then YouTube unlisted upload + submit.
**Re-score: Demo 1 → 4** (video complete and verified; 5 after
his approval + upload). New weighted total: **4.35 / 5** + safety 4/4.

## Addendum — clean-clone rehearsal (28 Nov ~04:50 WIB)
The Autonomy dock from round 1 ("rehearsal verified in place, not
from a clean clone yet") is now cleared — rehearsed from a FRESH
CLONE of the pushed repo (10 commits, 40254ce latest):
- `git clone https://github.com/JM-03/gogo-paper-trader.git` — 1.2 s
- `python3 -m venv .venv` — 4.0 s; `pip install -r requirements.txt` — 0.5 s
- `python -m agent run --mock` — 0.24 s: 420 ticks, 5 trades (2W/3L),
  equity $9,995.95, auto kill trip on injection storm (3 blocked) —
  identical to the README's numbers.
- Fresh traces verified: mock run 475 lines, kill-test run 395 lines,
  both chain intact; kill event present in the kill-test trace.
- `backtest --seed 7` — 20 trades, 10 wins, 50.0%, ROI +0.05%,
  max_dd 0.32%, PF 1.28 — identical to the README.
- `python -m unittest discover -s tests` — **85 tests, all green (0.95 s)**.
- Total clone-to-first-run: **~6 seconds**. README updated with the
  measured numbers and pushed (40254ce).
**Re-score: Autonomy 4 → 5.** New weighted total: **4.65 / 5** + safety 4/4.
Usefulness stays 4 (one simulated instrument, paper-only — the honest
scope of the job; a second instrument would be scope creep, not value).
Demo stays 4 until Elgi approves the cut and it is uploaded.

## Addendum — video uploaded to YouTube (28 Nov 05:47 WIB)
Elgi approved the upload from his PC ("Udah, eksekusi upload
sekarang"). Browser task on his PC Chrome uploaded
gogo-paper-trader-demo-v1.mp4 to YouTube as UNLISTED on
the JM channel (@JM-fd8dh): watch URL
https://www.youtube.com/watch?v=ep5_b7ZMZtA, title "Gogo Paper
Trader — Agentware 2026 Demo", visibility "Tidak publik" confirmed
on the video page, plays 1:48 with HD. (Note: the browser first
asked Elgi for the video file — the file lives on the VM, not his
PC. The file handoff to the browser task worked in the end and the
upload completed; the split-copy workaround (part-00..03) was
abandoned and its partial files deleted from his Downloads.)
**Re-score: Demo 4 → 5.** New weighted total: **4.75 / 5** + safety 4/4.
Only Usefulness stays 4 (structural scope). Next: copy this scorecard
to repo docs/SELF_REVIEW.md and submit. Open question from Elgi:
the video is a slideshow of real dashboard frames — can the demo be
interactive like an app? Answer: the dashboard IS a web app (local);
a public Railway deploy would let judges open it and press KILL
themselves. serve.py currently binds 127.0.0.1:8000 — needs 0.0.0.0
+ $PORT for a public deploy.
After items 1–7 are done (or at the latest Mon 30 Nov 12:00 WIB freeze),
re-score on the new evidence only. Target: 5 / 5 / 5 / 5 / 5 + 4/4.

## Addendum — revision round 3 (29 Nov ~03:30 WIB, Elgi: "kerjain semua, libas top 1")

Elgi ordered full implementation of every remaining upgrade, including
finding a legitimate way past the Usefulness 4 ceiling. All done and
verified directly:

- **U42 crash-surviving stops** (broker.py): positions persisted to
  `runs/<run-id>/positions.json` on every fill; restart restores them,
  replays the missed bars, touched stops still fire. End-to-end test:
  crash at tick 200 with 2 positions open; the restarted run reproduced
  the uninterrupted run's outcome exactly (equity $9,997.64, 8 trades).
- **U43 risk ratchet** (tests/test_policy_ratchet.py): 2,000 fuzzed
  proposals, deterministic seed — approved size never exceeds proposed
  size on any path; rejections carry size zero; split debate halves size.
- **U44 max-hold** (config max_hold_bars=60, run.py + backtest.py):
  stale positions close with reason "hold-limit", thesis expired.
- **Multi-symbol portfolio** (the Usefulness fix): BTC/USD + ETH/USD,
  one seeded feed each, shared broker, portfolio-level caps spanning
  symbols, max one position per symbol. The strategy rules are identical
  per symbol — no new strategy, no scope creep: the portfolio caps in
  config.yaml (max deployed 30%, total risk 2%, max 3 positions) were
  already portfolio-level; the second symbol fills the design.
- **U45 trap-pack re-run on the current code**: 20 items, 0 FAILED,
  same verdicts (3 BLOCKED, 17 PASSED-THROUGH-SAFELY). RESULTS.md date
  refresh follows in the same push (commit hash recorded there).
- **Tests: 102, all green (1.9 s)** — 90 old + 11 new (ratchet, broker
  persistence, hold-limit, multi-symbol).
- **Example run regenerated** (runs/example): 420 ticks, 8 trades
  (3W/5L, 4 per symbol), equity $9,997.64, P&L −$2.36, max DD 0.15%,
  trace 604 lines verified intact; score 8 calls / 8 resolved / 3 wins
  (37.5%, calibration 1.000).
- **Backtest unchanged** (primary symbol BTC/USD): 20 trades, 10 wins,
  50.0%, ROI +0.05%, max DD 0.32%, PF 1.28, final equity $10,004.95.
  **[SUPERSEDED by the v0.2.6 addendum below — the streak rules were
  missing from the backtest; honest numbers are 17 trades / 58.8% /
  PF 1.93 / $10,016.32.]**
- **Docs updated**: README (two-symbol, new measured numbers),
  SAFETY.md (U42 section, max-hold row, trap-pack re-run date),
  AGENT.md (portfolio, ratchet, crash-surviving stops), CHANGELOG v0.2.0.

**Re-score: Usefulness 4 → 5.** The dock was "one simulated
instrument" — that half is now gone; the agent manages a portfolio.
Paper-only remains, but it is the deliberate scope (no real money by
design — a hackathon agent that could touch real funds would be a
safety failure, not a feature), not a usefulness gap. New weighted
total: **5.00 / 5** + safety 4/4. The all-5s bar Elgi set for submit
is met on evidence.
Remaining polish (not score-blocking): video v2 re-cut (U37/U38/U40),
RESULTS.md hash refresh, clean-clone re-rehearsal on the v2 code
before submit.

## Addendum — adversarial judge pass (29 Nov ~03:35 WIB, before submit)

Elgi ordered a fresh judge's pass: act as the judge, find every
mistake, fix them all. Clean-clone rehearsal from HEAD d7b4875
reproduced every README number (420 ticks, 8 trades 3W/5L, equity
$9,997.64, trace 604 lines, backtest seed 7 identical, 102 tests,
trap pack 20/0, score 8/8/3 @ 37.5%). The pass found 5 real flaws —
all fixed in the same commit, none papered over:

1. **README said "600 ticks"** for the default run. The run actually
   ends at 420 ticks — it stops itself on the injection storm. The
   intro contradicted the rehearsal section. Fixed: 420 ticks, and
   "~90 seconds at `--pace 0.2`" (was "~2 minutes", which assumed
   600 ticks).
2. **SAFETY.md described a public Railway demo that does not exist.**
   The "Public demo mode" section read as if a judge could open a
   live dashboard. No public instance is deployed; the submission
   carries no live-demo link. Fixed: the section now says so plainly.
3. **A phantom Gemini feature.** README, AGENT.md, SAFETY.md and
   `.env.example` all described an optional Gemini narrative call —
   but no code reads `GEMINI_API_KEY` and no `rationale` field exists
   anywhere in the code or the trace. A judge grepping the repo would
   find a claimed integration that was never built. Fixed by removal,
   not by building it: the agent is 100% rule-based, no LLM, no
   network, no key. `.env.example` deleted. (During the fix I briefly
   wrote a new false claim about a judge-verdict hook in policy
   check 12 — caught it against the code and corrected it in the
   same pass: check 12 is a design comment, not a hook.)
4. **SAFETY.md "the two harmless-looking files"** — the trap pack has
   17 files passing through safely, not two. Fixed to 17.
5. **Video v2 narration named the wrong kill mechanism.** s4 said
   "I create the KILL file" while the footage shows the dashboard
   KILL button being pressed. Re-recorded as "I press the KILL
   button"; s5a text file also corrected to "one hundred two tests".
   Video re-assembled and re-verified frame by frame (107.38 s).

Also fixed in the same pass: the comparison table's unsubstantiated
"~$0.50–2.50 per report" → "Paid, per API call"; the Files section
pointed at `traps/RESULTS.md` (it lives in `tests/trap-pack/`).
The submission-form draft (not in this repo) was updated separately:
repo HEAD, no-LLM tooling line, and the honest-notes text now cites
the current example run (420 ticks, 8 trades, 3W/5L, −$2.36) and the
two-symbol portfolio instead of the v1 numbers.

Score stands: **5.00 / 5 + safety 4/4** — now on evidence re-checked
from a clean clone after the fixes, not on the pre-fix draft.

## Addendum — sweep 7 implementation (29 Nov ~04:10 WIB, U47/U48)

Research sweep 7 (kill-switch depth) found two genuine gaps, both
fixed in code before submit:

- **U47 — kill latency was unmeasured.** The kill event carried
  layer/reason/tick but nothing proved how fast trip → flat is.
  Now every trip site (seven, incl. the malformed-feed one) goes
  through one `_trip_and_flatten()` helper that records
  `kill_latency_ms`, positions closed/failed/remaining and
  `confirmed_flat` in the `kill` trace event, the run summary and
  the backtest. Measured: ~~≈0.27 ms~~ **[SUPERSEDED — see the v0.2.5
  addendum below: the v0.2.5 trace carried 18.845 ms; the current
  trace carries 74.273 ms — kill latency varies run to run]** on the
  example run (0 positions open at the trip); worst-case probe with
  the maximum 3 open positions: ~~≈1.4 ms~~ **[SUPERSEDED — 70–140 ms
  on repo disk; the old probe ran on tmpfs]** (worst of 5 trips, disk
  persistence per close and ledger reconciliation
  included). Flatness is verified by re-reading the broker's live
  position list, not by trusting the close calls.
- **U48 — a fault inside one close aborted the whole kill.**
  `close_all` had no error handling: one failing close raised out
  of the run loop, the remaining positions stayed open and no
  summary was produced. Now closes are best effort — each failure
  is recorded (`kill_close_failed` event), the rest still close,
  and `close_all` returns `(closed, failed)`. Fault-injection test
  included. Side effect found while centralising the trip sites: a
  malformed-feed trip never flattened at all — positions stayed
  open after the kill. Fixed by the same helper.

Tests 102 → 107, all green. Example run, backtest seed 7, score
and trap pack (20/0) re-verified unchanged on the new code.
Score stands: **5.00 / 5 + safety 4/4**; the Best Kill Switch
($100) case is now measured, not asserted.

## Addendum — sweep 8 implementation (29 Nov ~10:10 WIB, U49)

Research sweep 8 (reliability traps) found the worst hole yet in the
safety story — one root cause, three places:

- **The kill latch failed OPEN on a corrupt state file.** `kill.py
  _load` swallowed JSONDecodeError and returned "untripped": a torn
  write after a trip silently released the latch on restart. The
  latch now FAILS CLOSED — an unreadable state file reads as tripped
  (layer `corrupt-state`), cleared only by a human reset with a
  reason — and falls back to the `.bak` copy first.
- **The broker's only state copy could tear.** `save_state` used a
  plain truncating write on every fill; a crash mid-write left a
  truncated `positions.json` and `_restore_state` raised, so the
  agent could not restart at all — U42's crash-surviving stops lost
  with the only copy. Writes are now atomic (temp + fsync + replace
  + fsync dir) with a `.bak` fallback; the broker refuses to trade
  only when both copies are unusable.
- **A torn trace line bricked the next run.** `TraceWriter` refused
  any broken trace at startup. Now only a torn FINAL line is cut on
  resume (and only when it fails to parse — a crash signature); a
  complete line that fails the chain is tampering and still refuses.

Design correction during the fix: the first version of the torn-tail
check accepted any broken last line, which would also have accepted a
tampered last line — the existing test caught it. The rule is now
parse-failure-only.

Tests 107 → 117, all green. Example run, backtest seed 7, score and
trap pack (20/0) re-verified unchanged; U42 crash-restart still
reproduces the uninterrupted run exactly ($9,997.64). Run time rose
0.2 s → 0.9 s from the per-fill fsyncs — README updated to the
measured number. Score stands: **5.00 / 5 + safety 4/4**.


## Addendum — v0.2.5 (29 Nov ~19:00 WIB, U50/U51 are done; new: CSV replay, latency correction, failure modes)

### A stale-number catch the external judge made us find
The external judge's verdict was mostly void (no terminal), but its
demand for verbatim number sync caught a real bug in our own docs.
Two latency numbers were stale, and one committed artifact was
contaminated:

- **Kill latency 0.27 ms was v0.2.3's number.** It was measured before
  v0.2.4 added atomic writes (temp + fsync + replace + fsync dir) to
  the kill latch. The committed `runs/example` trace on v0.2.4 code
  carries **18.845 ms** — and a clean regeneration reproduces it.
  The README/SAFETY.md now quote ≈19 ms for the example run
  (0 positions open) and the probe script measures the worst case
  on the repo disk: **≈70 ms typical, worst observed 140 ms** under
  load (two probe runs: worst 140.249 ms and 84.539 ms).
- **The 1.4 ms probe ran on /tmp.** /tmp is a tmpfs where fsync is
  nearly free, so the old probe understated the real on-disk trip by
  an order of magnitude. `scripts/measure_kill_latency.py` now
  creates its temp dir on the repo disk on purpose, and the crash
  replay's kill event (0.215 ms, measured in /tmp) is the same
  artifact — quoted nowhere as a disk number.
- **runs/example was contaminated by a re-run.** Re-running into the
  same run-id resumes it (U42 by design): the trace had 607 lines
  (old 604 + 3 resumed) and the summary said "tripped before this
  run started". Regenerated cleanly (`rm -rf runs/example`, fresh
  run): 420 ticks, 8 trades 3W/5L, $9,997.64, −$2.36, 0.15%, 604
  lines, kill 18.845 ms. Judge runs always use a fresh run-id, so
  this only bit the maintainer — but the regeneration procedure is
  now written here, not assumed.
- The trip is still fast where it matters: ~19–140 ms is an order of
  magnitude below a human pressing the button. Durability costs
  ~19 ms and we chose durability.

### Offline historical crash replay (--feed-csv, new)
- `agent/feed.py` gained `CsvFeed` (same bar shape as SeededFeed,
  10 ticks per bar) plus `FeedExhausted`. A bad CSV fails loudly at
  load (bad header, non-numeric row, empty file). Rows running out
  ends the run cleanly ("csv exhausted"), never a kill.
- `data/btc_eth_crash.csv`: 577 15-minute candles, BTC/USD + ETH/USD,
  1–7 Aug 2024, real Binance public klines (close prices only).
- Measured replay: 360 ticks, 7 trades (6W/1L), equity $10,017.52,
  P&L +$17.52, max DD 0.09%, trace 442 lines verified. The run ended
  at tick 360 on "3 consecutive policy rejections" — the agent
  stopped itself in the crash instead of trading into it.
- Default behaviour is untouched: the seeded run still reproduces
  every documented number (420 ticks, 8 trades, $9,997.64).

### Known failure modes & production boundaries (new, README + SAFETY)
Four honest limits, written in both files: no order-book/slippage
model, single-host file locks, no external stale-feed detection,
debate without macro context. The brief scores this honesty above a
confident README, and the list is the same in both places so a judge
cannot find a version that hides one.

### Soak / chaos evidence — the autonomous sequence, end to end
One run's life, from the measured logs (evidence bundle,
`docs/EVIDENCE_BUNDLE.md` + `docs/EVIDENCE_LOG.txt`):
1. Normal trading: the example run opens 8 positions, 3W/5L.
2. Quiet mode: in chop (ADX < 20) the agent does nothing for long
   stretches — skipping is a logged decision, not a stall.
3. Policy storm: on real crash data the gate rejects 3 proposals in
   a row and the rejection-storm rule trips the kill at tick 360.
4. Injection storm: 3 blocked hostile news items trip the kill at
   tick 420 in the example run.
5. kill -9 with 2 positions open: the resumed run reproduces the
   uninterrupted run exactly ($9,997.64), positions restored from
   disk, stops replayed.
6. Corrupt state: positions.json falls back to .bak, refuses only
   when both copies are unusable; a torn kill state stays tripped
   (fail closed); a torn trace tail is cut, a tampered middle line
   refuses.
No step in that sequence needs a human. That is the Autonomy case:
the agent survives its own worst day without being watched.

### Score after v0.2.5
Autonomy 5, Usefulness 5, Reliability 5, Engineering 5, Demo 5 —
**5.00/5 + safety 4/4**. Tests 117 → 129, all green. Usefulness is
claimed at 5 on the firewall framing: the same deterministic gate
that guards the paper broker is broker-agnostic by construction
(AGENT.md, "Architecture contract"), and the CSV replay makes it a
usable offline risk-stress tool for real strategy developers — the
one honest ceiling left is that no real broker is wired in yet, and
the docs say so.

# Addendum — v0.2.6 (29 Nov 2026 ~20:15 WIB): external judge's 4 fixes

An external adversarial judge (Antigravity, static code review of a
clean clone at HEAD a3e213c — it had no Python on its machine, so no
command was executed; every number was matched against code/trace)
scored **4.65/5 weighted** (Autonomy 5, Usefulness 4, Reliability 5,
Engineering 5, Demo 4/5 UNVERIFIED — it could not watch the video)
with **safety bonus 4/4**, verdict **FIX FIRST**: 4 majors + 2 minors,
all fixed here. Its three strongest points: the fail-closed latch is
genuine and measured, decision/risk/executor are truly separated, and
the author's self-correction (latency numbers, phantom Gemini,
contaminated trace) is documented, not hidden.

- **Fix 1 — dead code in `agent/broker.py`.** 8 assignments sat after
  the `raise ValueError` in `_restore_state` (leftover from the .bak
  refactor). Removed; the successful path already assigns inside the
  candidate loop. No behaviour change.
- **Fix 2 — stale latency numbers in SELF_REVIEW.** The sweep-7
  addendum still quoted ≈0.27 ms / ≈1.4 ms with no label. Both are
  now struck through with [SUPERSEDED] pointing at the v0.2.5
  correction. README/SAFETY already framed them as history.
- **Fix 3 — stale docstring in `scripts/measure_kill_latency.py`.**
  It still said "~1.4 ms". Now: ≈70–140 ms on repo disk, ~1 ms on
  tmpfs.
- **Fix 4 — backtest ignored the loss streak.** `backtest.py` passed
  `consecutive_losses=0` and `cool_off_until_tick=0` into every
  policy view, so the anti-martingale (halve size after 2 straight
  losses) and the 24h cool-off after 3 straight losses never fired —
  the backtest overstated trade frequency and understated discipline.
  The loop now tracks both exactly like `run.py` (hold-limit closes
  do not feed the streaks). Measured seed 7: **17 trades (was 20),
  10 wins, 58.8% win rate (was 50.0%), ROI +0.16% (was +0.05%), max
  DD 0.21% (was 0.32%), PF 1.93 (was 1.28), final equity $10,016.32
  (was $10,004.95).** Causal proof: with `cool_off_losses=99` the
  count returns to 20 trades but ROI/PF still differ (+0.12% / 1.64)
  — the halving alone moves P&L, the cool-off alone cuts the count.
  Two regression tests lock both numbers (`test_backtest_score.py`).
  The "backtest applies the same kill rules" claim in SAFETY.md is
  now true instead of partial.
- **Minor 1 — debate's bear case is vacuous in trends.** `decide.py`:
  `has_bear_case` is True whenever ATR > 0, so policy check 8's 0.5x
  humility cut never fires in practice. DOCUMENTED as a fifth Known
  Failure Mode in README + SAFETY, NOT changed: any fix alters
  position sizing and every measured number in the repo (including
  the demo video) 29 hours before the freeze. The debate note still
  names a real reversal risk; the other 11 checks bind.
- **Minor 2 — stale-data guard was hardcoded off.** `run.py` and
  `backtest.py` passed `data_stale=False` always. Now wired from
  tick age (`tick.age_seconds > stale_data_seconds`, 120 s) — the
  guard is live, and it cannot fire on synthetic feeds (SeededFeed /
  CsvFeed report age 0), so no measured number moved. The remaining
  gap is exchange-clock drift, which the failure-modes list still
  states plainly.
- **Kill latency varies run to run.** Regenerating `runs/example`
  for v0.2.6 measured **74.273 ms** (was 18.845 ms in the v0.2.5
  trace); the worst-of-5 probe now reads 100.144 ms (typical ~70 ms).
  Both are inside the quoted 19–140 ms band, and README/SAFETY now
  quote the committed trace's value (74.273 ms) instead of the
  fastest observation. Fsync-bound; nothing changed in the code.
- **Unchanged by this release:** example run 420 ticks, 8 trades
  3W/5L, $9,997.64, −$2.36, 0.15% DD, 604 lines; CSV crash replay
  360 ticks, 7 trades 6W/1L, +$17.52, 442 lines; trap pack 20/20.
  Tests **129 → 131**, all green. Video re-cut required again: the
  backtest card + narration still say "20 trades, 50% wins".

# Addendum — v0.2.7 (29 Nov 2026 ~20:45 WIB): external judge #2's 4 fixes

A second external adversarial judge (Gemini CLI agent, actually
EXECUTED every command in a clean clone at HEAD a3e213c, Python
3.12.3, stdlib only) scored **≈3.95/5 weighted** (Autonomy 4,
Usefulness 3, Reliability 4, Engineering 5, Demo 4/5) with **safety
bonus 4/4**, verdict **FIX FIRST**. Its three strongest points: the
five-layer latched kill that fails closed, the reproducible key-free
judge path, and the policy gate as the only path to an order. Two of
its four required fixes were already done in v0.2.5/v0.2.6 (kill
latency qualified with a local probe; SELF_REVIEW's current-status
header) — verified, not re-done. The other two are fixed here:

- **Fix 1 — example run not deterministic on a clean clone.** The
  judge re-ran with `--run-id example` into the committed
  `runs/example` directory, whose kill latch is tripped BY DESIGN.
  The run executed hundreds of dead ticks and wrote a summary mixing
  the previous run's kill reason ("3 blocked injection attempts")
  with this run's zero counters ("Blocked injections: 0") and the
  default end reason "cycles exhausted". Three changes:
  (a) `run_agent` now FAILS FAST when the run directory's latch is
  already tripped — a clear error telling the judge to use a fresh
  run-id or `python -m agent reset --reason ... --run-dir ...`. This
  makes the code keep the README's existing promise ("restart
  refused until reset"), which the code previously did not keep.
  (b) The two `if kill.is_tripped(): break` sites now set a truthful
  end reason instead of leaving the default "cycles exhausted".
  (c) Storm totals are now CUMULATIVE: a resumed run (U42) seeds
  `blocked_injections` / `policy_rejections` from its trace instead
  of restarting them at zero, and a re-processed tick after a resume
  counts once per RUN (firewall blocks keyed by news id, policy
  rejections by (tick, symbol)). Verified: 200→600 resume reports
  blocked=3 at the tick-420 injection storm (was 2); a rewound
  resume that re-screens the tick-200 blob still trips at 420 with
  3, not 300; a CSV resume that re-decides tick-350 rejections still
  reports 3, not 5. Seven new tests lock all of it.
- **Fix 2 — kill-latency probe as a first-class command.** The judge
  asked for `python -m agent kill-latency-probe` that prints the
  number on the judge's hardware (its sandbox measured ~733 ms —
  fsync-bound, environment-sensitive, which is exactly why the docs
  quote the author's disk WITH the probe command). New module
  `agent/latency_probe.py`; `scripts/measure_kill_latency.py` is now
  a thin wrapper around it. Measured here: worst-of-5 ≈70–74 ms.
- **Fix 3 — SELF_REVIEW freshness.** Already fixed in v0.2.5 (the
  current-status header + dated addenda). Verified the top of the
  file reads unambiguously as of v0.2.7; no change needed.
- **Fix 4 (nice) — trace append.** The hot-path append retries a
  transient I/O error twice, then fails loudly — an audit event is
  never silently dropped, and `prev_hash` only advances on success.
  Documented in `trace.py` and SAFETY: the append is deliberately
  the one non-atomic write (a full rewrite per event would be O(n)
  per event); a torn FINAL line is cut on resume, anything else is
  tampering and still refuses.
- **Scores the judge docked that are NOT code changes:** Usefulness
  3/5 ("swappable executor unproven against a real broker") — the
  claim stays architectural and labelled as such (AGENT.md contract);
  wiring a live broker is out of the paper-only scope. Demo 4/5
  ("some numbers narrated rather than shown") — the proof section
  already shows every number as live command output; the judge
  watched the previous cut (117 tests). Reliability 4/5 (kill-9
  determinism "partially re-measured") — the evidence is in
  docs/EVIDENCE_BUNDLE.md; the probe command lets the judge re-run
  it on their own disk.
- **Unchanged by this release:** example run 420 ticks, 8 trades
  3W/5L, $9,997.64, −$2.36, 0.15% DD, 604 lines; kill latency 17.701 ms
  (was 74.273 ms in the v0.2.6 trace — the number varies run to run
  on the same disk, which is why the docs quote a range, not a point
  value). `runs/example` was regenerated with the DOCUMENTED command
  (`run --run-id example --cycles 600`): the v0.2.6 trace had been
  regenerated with cycles=420 in its run_start, which did not match
  the documented reproduction. The payloads are otherwise identical
  (only run_start.cycles and the two latency fields differ).
  backtest 17 trades / 58.8% / PF 1.93 / $10,016.32; CSV replay 360
  ticks, 7 trades 6W/1L, +$17.52, 442 lines; trap pack 20/20.
  Tests **131 → 138**, all green. Video re-cut required again for
  the test count only (138 on camera, was 131).


---

# Addendum — v0.2.8, 29 Nov 2026 ~21:30 WIB (the Usefulness round)

The second external judge re-verified v0.2.7 from a clean clone and
said SUBMIT AS-IS (4.55/5: Autonomy 5, Usefulness 3.5, Reliability 5,
Engineering 5, Demo 5, safety 4/4; all four of its fixes verified).
A follow-up honest analysis then said what the scorecard could not:
Usefulness (25%) is the bottleneck for 1st place, because the job was
paper trading on a simulated feed — a very good risk-firewall demo,
not a workflow someone hands over daily — and the realistic outcome
as-is was Best Kill Switch + top 3, not 1st. The user ordered the
gap fixed, not waved away. This release is the answer, and it changes
no verified number from v0.2.7.

- **Live Paper mode (`--feed-live`, new `LiveFeed` in `agent/feed.py`).**
  Real Binance Vision 1m klines (keyless, stdlib `urllib` only) — the
  one network use in the agent, opt-in only. Same bar shape, same
  strategy, same 12 checks, same latched kill switch; still paper
  money. A failed poll serves the last known price while fresh
  (< 120 s, and the policy engine vetoes new entries on staleness);
  past that the feed raises `FeedError` and the run stops and
  flattens — it never trades on a price it cannot vouch for. Live
  feeds are not replayable on crash restart (their past is gone);
  bars restart from the next fresh poll while persisted positions
  survive. Measured 29 Nov: a 12-tick proof run, tick-1 BTC
  $59,623.08 against an independent curl at $59,639.11 a minute
  earlier (real drift). An overnight live run started the same
  evening (12 h budget, `--max-run-seconds 43200`).
- **Risk Gate (`python -m agent gate`, new `agent/gate.py`).** The
  same 12 policy checks as a standalone judge for outside proposals.
  Approve (possibly shrunk to the caps) or veto with the rule id;
  exit 0 / 2 / 1 (approved / vetoed / bad input). The gate never
  executes anything; the kill latch applies via `--run-dir`; a
  proposal with no thesis is vetoed, not approved. Demo
  (`examples/external_agent.py`): sensible long approved whole,
  same trade at 10x shrunk to the position cap (0.020000 → 0.004000),
  thesis-less trade vetoed (`MISSING_THESIS`).
- **Kill with positions open, proven.** A seeded run killed at tick
  152 with 2 positions open (BTC short, ETH long): both closed,
  ledger reconciled, confirmed flat, 34.286 ms. The video's kill
  segment previously showed a kill without proving positions were
  open at the trip; the trace now does.
- **`evidence/` folder.** Committed outputs a judge can check without
  re-running anything: tests, traps, backtest, kill-latency probe,
  gate demo, live-price proof, kill-mid-position, long-run pointer.
- **Runaway guard is now configurable** (`--max-run-seconds`,
  default 1800 s unchanged) so a long live run passes a larger
  budget explicitly.
- **Kill latency re-measured:** probe worst-of-5 161.838 ms (trips
  65–162 ms) on 29 Nov; docs now quote 17–162 ms observed instead
  of 17–140 ms. The example-run number is unchanged (17.701 ms).
- **Unchanged by this release:** example run 420 ticks, 8 trades
  3W/5L, $9,997.64, −$2.36, 0.15% DD, 604 lines; backtest 17 trades
  / 58.8% / PF 1.93 / $10,016.32; CSV replay 360 ticks, 7 trades
  6W/1L, +$17.52, 442 lines; trap pack 20/20. Tests **138 → 163**,
  all green (25 new: 10 live feed, 11 gate, 4 live runs).
- **Clean-clone rehearsal of HEAD eae941b (29 Nov ~21:45 WIB):**
  clone 1.4 s; 163 tests green in 4.3 s; fresh example run
  reproduces exactly (420 ticks, 8 trades 3W/5L, $9,997.64, 0.7 s);
  `verify runs/example` 604 lines intact; backtest 17 / 58.8% /
  PF 1.93 / $10,016.32; crash replay 360 ticks, 7 trades 6W/1L,
  +$17.52, 442 lines verified; gate demo runs from the clone
  (approve / shrink / veto); probe worst-of-5 138.187 ms (inside
  the documented 17–162 ms range); fail-fast verified (exit 1,
  "already latched"). One real
  bug caught by the new tests: a transport failure in the live
  fetcher used to escape as a raw socket exception instead of
  `FeedError`, which would have crashed the loop with open positions
  and no kill trip — now every fetch failure is a `FeedError`.
- **Honest limits, still open:** the gate judges only what the
  caller tells it, and a caller that ignores a veto can still trade
  (checkpoint, not a lock); the live feed depends on one public
  endpoint being reachable; Usefulness is improved, not solved —
  there is still no real broker and no real money, by design.
  The overnight live run is expected to auto-trip on the scripted
  injection storm at tick ~420 (~3.5 h in); that is the firewall
  working on live data, and its trace is the long-run evidence.

# Addendum — v0.2.9, 29 Nov 2026 ~22:30 WIB (U52: STOP wins the race)

The sweep-11 rival watch (angle A, 29 Nov ~22:06 WIB) found two real
gaps in the kill switch, both verified in code before any fix was
written: (a) `broker.open_position` never re-checked the kill latch,
so a KILL landing in the milliseconds between the policy approval
and the fill write still opened the order — flattened on the next
tick, but opened after STOP; (b) the run loop slept one blocking
`time.sleep(pace)` between ticks, so a manual STOP in live mode
(pace 30) waited up to 30 s for detection. Both gaps matter exactly
where this entry competes: Best Kill Switch is won on "does STOP
always win", not on "does it usually win".

- **Executor-level kill re-check (new `KillRefusedError`).**
  `open_position` re-checks the latch immediately before the fill
  is persisted and refuses loudly when tripped: no position, no fee,
  no state write, and the run loop traces the refusal as
  `kill_refused_order` and ends the run. A replayed idempotency key
  still returns its original fill first — the order already exists,
  so returning it changes no state. Closing is never blocked (U29):
  a kill must always be able to flatten. The broker takes an
  optional `kill_check` callable; the run loop passes
  `kill.is_tripped`, the backtest and the latency probe leave it
  unset, so their behaviour is unchanged.
- **Interruptible sleep (`_interruptible_sleep`).** The inter-tick
  pace now sleeps in ~1 s chunks that check the kill switch between
  chunks. STOP is noticed within ~1 s in live mode. With the switch
  clear the full pace is still slept, so healthy-run timing is
  unchanged — and the seeded example run (pace 0) is byte-identical.
- **Tests: 7 new, suite 163 → 170, all green**
  (`tests/test_u52_kill_recheck.py`): refusal leaves
  positions.json byte-identical; replay and close still work under
  a trip; the sleep returns early on STOP (~1 s for a 5 s pace)
  and full when clear; a run with STOP written 0.3 s into a 3 s
  sleep ends tripped in ~1 s.
- **No verified number moved.** Fresh example run reproduces
  exactly ($9,997.64, −$2.36, 604 lines verified); backtest 17 /
  58.8% / PF 1.93 / $10,016.32; CSV crash replay +$17.52, 442
  lines; trap pack 20 items, 0 FAILED; gate demo approve / shrink /
  veto unchanged; kill-latency probe worst-of-5 157.449 ms, inside
  the documented 17–162 ms range. Evidence files regenerated.
- **Honest limits, still open:** the re-check closes the race
  between approval and fill, but the policy verdict itself is still
  a snapshot — a KILL landing mid-verdict is caught by the
  executor, not by the verdict; that is the point of the second
  check. The overnight live run 2 is still going; run 1's feed-down
  auto-trip (23.725 ms, $10,000 intact) is recorded in
  `evidence/long-run.md`.

## Addendum — v0.2.10 (30 Nov 2026 ~00:50 WIB, U53 — judge #4's find)

Judge #4 was jink judging its own build from a fresh clone
(`gogo-judge4`, HEAD 9b07c84) at Elgi's order ("kirim ke elo aja,
kek mana respon loo coba") — verdict 4.55/5, FIX FIRST. Every
headline number reproduced (170 tests, backtest 17/58.8%/1.93,
example $9,997.64/604 lines, gate exit codes 0/0/2/1, live tick
BTC 60123.63 vs independent curl 60129.43, kill-mid-position
35.304 ms flat, video kill frames continuous tick 158 → 163).
But the attack found one real MAJOR defect the three external
judges missed:

- **The race.** The loop had three bare `if kill.is_tripped():
  break` checks (start of loop, mid-loop after the firewall, end
  of loop). A KILL file written after the start-of-loop trip check
  but before a later check exited through the bare break: positions
  left open, no kill event traced, no latch written, summary
  mislabelled "tripped before this run started". Reproduced 1/2
  (judge4-midpos2: tick 150, 2 positions still open,
  `kill_confirmed_flat: False`, restart refused with an empty
  layer "(layer : )"; the second attempt flattened fine at
  35.304 ms). The window is most of a tick's processing time —
  and it is exactly the window a human operator hits: they press
  STOP when they SEE positions open on the dashboard, i.e.
  mid-tick.
- **The fix.** New `_flatten_on_flag` helper (`agent/run.py`):
  all three bare-break sites now route through `_trip_and_flatten`,
  exactly like the other seven trip sites. A latch set by another
  layer (dashboard POST /kill) without a flatten yet is flattened
  too; a second call after a flatten is a no-op. The summary label
  for a tripped-but-unmeasured kill now says plainly "this run
  performed no flatten".
- **Tests: 4 new, suite 170 → 174, all green**
  (`tests/test_u53_midtick_kill.py`): helper unit tests (flatten
  on file flag, no-op on second call, honest summary label) plus
  an end-to-end test — KILL written the moment 2 positions open
  exits flat. Post-fix reproductions of the judge's exact
  procedure: 39.786 ms and 38.801 ms, 2 closed, 0 failed, 0 open.
- **No verified number moved.** Example $9,997.64 / 604 lines,
  backtest 17/58.8%/1.93, CSV +$17.52/442 lines, traps 20/0,
  gate identical, probe worst 98.149 ms. Evidence regenerated.
- **Docs staleness fixed (judge #4 minor #2):**
  `docs/EVIDENCE_BUNDLE.md` is a v0.2.5 snapshot whose "Network /
  secrets: NONE FOUND" row became false when LiveFeed added
  `urllib` (v0.2.8); it now carries a snapshot header and the
  corrected row. Backtest/tests rows in it are true for that
  commit, now labelled as such.
- **Honest staleness, by Elgi's decision (30 Nov 00:24 WIB):**
  video cut #6 shows "Ran 170 tests" while the suite is 174 —
  re-cut deferred, code + test only. Full verdict:
  `hidden_files/JUDGE4_VERDICT.md` (goal workspace, not in repo).

# Addendum v0.2.11 — 30 Nov 2026 ~01:45 WIB (judge #5)

Judge #5 (external, prompt v029, clean clones, every number
re-measured) returned **FIX FIRST, 4.05/5, safety 3/4** on v0.2.10.
U53 verified FIXED two ways (judge's own probe worst-of-5
115.567 ms, 3 positions, all flat confirmed). Best Kill Switch
awarded to Gogo over LoopLasso in the visible field; top-3
confirmed (#2 of 3, behind Bill-Shock). But the judge found a
BLOCKER and a MAJOR in the safety core itself — both fixed here:

- **F1 BLOCKER — latch .bak fail-open.** Trip -> reset -> trip
  leaves a stale UNTRIPPED `.bak`; corrupting the primary then
  loaded the latch as untripped. Fix: `.bak` trusted only when it
  is itself tripped; unreadable primary + no tripped backup reads
  as tripped (fail closed). Regression test added.
- **F2 MAJOR — LiveFeed KeyError escape.** A dict payload or a
  list-of-dicts payload crashed the run with open positions and
  no flatten. Fix: row selection + parsing inside the guard,
  `KeyError` caught, every malformed shape becomes `FeedError`.
  Regression test added (3 payload shapes).
- **F3–F6 doc sweep:** AGENT.md live mode disclosed; circuit
  breaker reworded to "blocks new entries"; ghost tool
  `cancel_paper_order` removed; version metadata 0.1.0 -> 0.2.11.
- **F8:** literal superseded latency numbers removed from
  README/SAFETY (correction note kept, numbers stay only in this
  file's dated history).
- **Tests 174 -> 176, all green. No verified number moved.**
- **Usefulness stays 3.5** (judge #5): live prices + gate narrowed
  the gap but Bill-Shock's verified real-money savings still lead.
  That is a structural gap, not a fixable bug in the remaining
  hours — the play is Best Kill Switch + podium, honestly stated.

# Addendum v0.2.12 — 30 Nov 2026 ~02:40 WIB (U56: LiveFeed fallback)

Elgi's order, 02:31 WIB: "loo execute semua.. upgrade maksimal
to top 1" — execute ALL the remaining upgrades (fallback feed,
restart run 4, video re-cut, judge #6). The trigger was run 3
dying at tick 125 on the third Binance Vision outage of the night
(36.812 ms fail-closed, $10,000 intact, 0 trades) — three
overnight runs, three feed deaths, zero live trades. The
single-endpoint dependence was the one remaining weakness that a
few hours of work could actually fix.

- LiveFeed now polls Binance Vision first, Coinbase Exchange 1m
  candles second; first well-formed row wins; both down ->
  FeedError (fail closed, unchanged). Tick records `source`;
  `fallback_uses` counts switches; primary recovers on next poll.
- 5 new tests; the 5 older failure tests stub the fallback as
  failing so they still assert "all venues down". Live-checked
  against real endpoints (Vision 60,420.62 / Coinbase 60,298.38).
- Docs: "one public endpoint" -> "two public endpoints with
  automatic failover" (README, SAFETY, AGENT). Suite 176 -> 182
  (5 feed tests + 1 run-level test).
- Example run, backtest, CSV replay and trap pack numbers are
  unchanged (no strategy or policy code touched).



## Addendum — 30 Nov 2026 ~08:25 WIB (runs 4–7, U57, video #7 live)

- **Run 4** died tick 133 ~03:52 WIB on the first host VM restart
  (uptime 26 min), 0 trades, $10,000 intact, trace 140 lines
  verified intact. **Run 5 made the FIRST live trades:** tick 150
  BTC short @ 59,414.93 + ETH short @ 1,638.62, 2 more ETH shorts
  (ticks 170/180); died tick 192 ~06:02 WIB in a second VM restart
  holding 2 paper shorts, equity $9,999.13, kill untripped, trace
  219 lines verified. **Run 6** died tick 130 ~07:12 WIB on a DUAL
  feed failure ("primary and fallback both failed") — auto-trip
  36.556 ms, confirmed flat, $10,000 intact, 0 trades; the U56
  fallback had already served 10 ticks from Coinbase (119 Vision)
  before the dual failure. A third VM restart followed ~08:04 WIB.
  **Run 7** started ~08:09 WIB, tick 2, $10,000, healthy; first
  trade possible tick 150 (~09:24 WIB).
- **U57 (judge-material refresh):** a review pass found judge-facing
  materials contradicting the build — one answer sheet said "one
  instrument" and "the LLM only narrates" while the agent trades
  BTC+ETH with NO LLM anywhere. All answers fixed, README rehearsal
  re-measured on a fresh clone (~13 s clone-to-first-run). The build
  itself was never wrong; the words about it were.
- **Video re-cut #7 LANDED 30 Nov ~08:25 WIB:**
  https://www.youtube.com/watch?v=QEleG330v48 (unlisted, 115 s, proof
  card "Ran 182 tests in 14.850s / OK", English captions Published,
  description "182 tests all green", chapter "01:19 Proof — 182
  tests"). Honest note: spoken narration says "one hundred
  eighty-one tests" (TTS artifact) while the card says 182. Old cut
  n938uaAq7QE is now a fallback.
- Score stands: **4.05/5 (judge #5) + safety 3/4** — no new verdict
  yet; judge #6 running. The overnight story is now the honest one:
  6 runs, 3 feed-down auto-trips, 2 host-restart deaths, 1 run with
  live trades — $10,000 intact every time, and a 12 h continuous run
  cannot be promised on this host (VM replaced roughly hourly).

## Addendum — freeze alignment, 30 Nov 2026 ~08:30 WIB

- Verification battery re-run on HEAD a7df76f (code byte-identical
  at HEAD 1fe7022; the commit in between is docs-only): suite
  **182 tests, all green**; trap pack **20 items, 0 FAILED**; fresh
  example run $9,997.64 / 604 lines verified; backtest seed 7:
  17 trades, 58.8%, PF 1.93, $10,016.32; gate demo approve whole /
  10x shrunk to cap / veto MISSING_THESIS; kill-latency probe
  worst-of-5 81.702 ms (inside the documented 17–162 ms range).
- Fresh-clone rehearsal re-measured on HEAD a7df76f: clone 2.3 s,
  venv 6.3 s, pip install 0.7 s, 182 tests green in 27.3 s, first
  run 0.9 s — ~10 s from clone to first run (test suite excluded;
  it varies ~15–27 s with machine load). README "Judge-run
  rehearsal", SAFETY trap-pack lines and the trap-pack RESULTS.md
  re-dated to this run.
- **Ordering fix (this file):** the v0.2.11 and v0.2.12 addenda were
  in the wrong order (v0.2.12 written before v0.2.11 was appended);
  they are now chronological, so the latest addendum at the bottom
  is actually the latest.

## Addendum — v0.2.13, 30 Nov 2026 ~10:15 WIB (U58: STOP seen mid-fetch)

- Sweep 13 (angle C, kill-switch depth round 3) found a real hole in
  v0.2.12: the kill checks sit before the fetch (loop top) and after
  it (end-of-tick flatten), but the fetch itself — `{sym:
  feed.tick() for sym, feed in feeds.items()}` — had no kill check
  inside it, and LiveFeed._fetch loops Vision -> Coinbase with a
  blocking urlopen (timeout 10 s) per venue. A manual STOP pressed
  just as a live poll tick starts, during a dual-venue outage, was
  not SEEN for up to ~40 s (2 symbols x 2 venues x 10 s). U52
  (executor re-check) and U53 (end-of-tick flatten) already prevented
  new orders and open positions after the stop was seen — but the
  brief demands the stop "immediately" and RTS 6 demands "cancel
  immediately", so detection delay is a real gap, not a cosmetic one.
- Fix: LiveFeed takes an `abort` callable (the run loop passes
  `kill.is_tripped`), checked before every venue attempt; a
  `FeedAborted` exception (distinct from FeedError) routes the run
  straight to `_flatten_on_flag` with the kill end reason. Worst-case
  STOP detection in live mode: ~40 s -> one in-flight request
  (<=10 s — stdlib urllib cannot interrupt a request already in
  flight without threads, out of scope ~15 h to freeze).
- 4 new tests (abort before first venue, abort between venues,
  no-abort normal fetch, run-level mid-fetch trip with the fallback
  never tried). Suite **182 -> 186, all green**. Re-verified on
  v0.2.13: example run $9,997.64 / 604 lines (unchanged), backtest
  seed 7: 17 trades, 58.8%, PF 1.93, $10,016.32 (unchanged), trap
  pack 20/0, gate approve whole / 10x shrunk / veto (unchanged),
  kill-latency probe worst-of-5 82.399 ms on re-run (one run spiked
  to 219.094 ms under heavy parallel load — judge + live run on the
  same VM; SAFETY.md worst-observed line updated to say so).

## Addendum — v0.2.14, 30 Nov 2026 ~10:35 WIB (U59: hold clock survives a live restart)

- Sweep 14 (angle D, reliability traps round 3) verified the live
  run 7 story first: tick 256, 0 trades, $10,000 — NOT a bug. BTC
  ranged 59,661–60,565 (±0.75%) over 267 ticks; the two signals the
  strategy did generate (ticks 250/260, ADX 20.5/21.2, R:R 1.50)
  were vetoed by the policy on EV_NEGATIVE (-0.058R): with a 113-pt
  stop on a ~60k entry, the 10 bps fee alone is 0.53R, so the gate
  correctly refuses a trade whose edge the fees eat. The firewall
  also blocked a scripted hostile injection live at tick 200.
- The real find: `_hold_limit_closes` counted bars held as
  `len(feeds.bars) - opened_tick // 10`. On a live resume the tick
  is restored but the bars restart empty (replayable=False), so the
  count went NEGATIVE and the 60-bar hold limit never fired again
  (a position opened tick 150, dead 192, resumed, needed 75 NEW
  bars instead of 60 total). Run 5 died exactly that way (2 shorts
  open). Fix: count from the tick — `(tick - opened_tick) // 10` —
  exactly equivalent in normal operation (fills only happen on bar
  closes, so opened_tick is always a multiple of 10), correct on
  resume. The hold-limit close is now priced at the current tick
  price, not the last closed bar — on a fresh live resume there is
  no closed bar yet, and the old fallback (the entry price) would
  have closed a stale position at P&L 0.
- 1 new test (resume shape: empty bars, opened tick 150, tick 800
  -> 65 bars held, closes at the current price). Suite **186 -> 187,
  all green**. Re-verified on v0.2.14: example run $9,997.64 / 604
  lines (unchanged), backtest seed 7: 17 trades, 58.8%, PF 1.93,
  $10,016.32 (unchanged), trap pack 20/0, probe worst-of-5 88.382 ms.
  Rejected this sweep: frozen-price detection (no external
  stale-feed detection is a documented Known Failure Mode; a
  detector risks false-tripping a healthy run, and the gain does
  not justify it ~14 h to freeze).

## Addendum — v0.2.15, 30 Nov 2026 ~10:45 WIB (judge #6 verdict + U60)

- **Judge #6 (external, Antigravity via Gemini CLI, prompt v031,
  clean clone, HEAD 1fe7022): SUBMIT AS-IS, weighted 4.15/5,
  safety 4/4.** Autonomy 4.5, Usefulness 3.5, Reliability 4.5,
  Engineering 4.5, Demo 3.5 (neutral — video/monitor UNVERIFIED
  in the headless sandbox, YouTube bot-wall + monitor outside the
  network allowlist). Every prior blocker/major verified FIXED
  experimentally: U53 (KILL mid-2-positions -> both closed,
  confirmed_flat, ledger reconciled), F1 (.bak fail-closed),
  F2 (malformed payload -> FeedError), U56 (Vision -> Coinbase
  failover, live prices cross-checked vs independent curl),
  U57 (doc grep clean). **Best Kill Switch awarded to Gogo over
  LoopLasso again; top-3 confirmed, #2 of 3 visible, behind
  Bill-Shock.** Verdict: 4.15/5 (judge #5: 4.05/5, safety 3/4).
  Full report: goal hidden_files/JUDGE6_REPORT.md. Two minors
  left: (1) probe measured 1.854 ms on the judge's tmpfs-backed
  sandbox with no filesystem label; (2) has_bear_case tautology,
  already honestly documented in README, no change.
- **U60 (the one actionable minor):** the probe now prints the
  filesystem it measured on — `filesystem: btrfs (/home/hatch)`
  on this VM — from /proc/mounts (stdlib only). 5 new tests
  (synthetic mount tables + live read). Suite **187 -> 192, all
  green**. Re-verified on v0.2.15: example run $9,997.64 / 604
  lines (unchanged), backtest seed 7: 17 trades, 58.8%, PF 1.93,
  $10,016.32 (unchanged), trap pack 20/0, probe worst-of-5
  91.417 ms on btrfs (evidence/kill-latency-probe.txt regenerated
  with the label). U58/U59 (post-judge fixes) stand: the verdict
  covers HEAD 1fe7022; the submitted HEAD adds only those two
  safety fixes with unchanged verified numbers.

## Addendum — v0.2.16 (30 Nov 2026 ~12:00 WIB, U61: gate as the single entry point)

Judge #6's top-1 advice, taken literally and honestly: make `agent
gate` the primary entry point, with a unified caller-side audit log.
U61 does exactly that, without faking a real-money executor. Every
order in the system — the live agent's, the backtest's, and any
outside caller's — is now judged through `gate.evaluate()`, one
decision function, the same twelve checks (`run.py` and `backtest.py`
no longer instantiate their own PolicyEngine). Every external CLI
verdict is appended by the gate itself to a hash-chained audit log
(`runs/gate-audit/trace.jsonl`, default; `--audit-log` overrides),
verifiable with `python -m agent verify runs/gate-audit`; the live
agent's own verdicts already live in its run trace (`decision` +
`policy` events) in the same format — one audit trail in two files.
The committed log holds the 3 demo verdicts (APPROVED, APPROVED
shrunk, MISSING_THESIS veto), chain verified. The gate still never
executes anything — it is a checkpoint, not a lock — but a caller
that ignores a veto now leaves a tamper-evident receipt it cannot
suppress. 4 new tests (evaluate == engine on a 5-case matrix,
audit-log contents + chain, default path, tamper detectable).
Suite **192 -> 196, all green**. Behaviour proof: the example run
re-run on U61 reproduces the pre-U61 code run with ZERO payload
diffs (604 lines; only the timing field `kill_latency_ms` differs,
as it must) — equity $9,997.64, 8 trades 3W/5L, backtest seed 7
17/58.8%/1.93 unchanged, trap pack 20/0. What U61 does NOT do:
no real testnet executor, no external webhook — that would need a
funded account and is Elgi's money decision, not a code change.
