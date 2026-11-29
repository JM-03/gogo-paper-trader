# Evidence bundle — clean-clone verification of Gogo Paper Trader

> **SNAPSHOT — v0.2.5, HEAD a3e213c (22 commits).** Every row below
> was measured at that commit and is true FOR THAT COMMIT. For
> current numbers use the README and the `evidence/` folder
> (regenerated every version): tests are 174 green at v0.2.10 (was
> 117 here), backtest seed 7 is 17 trades / 58.8% / PF 1.93 (was
> 20 / 50.0% / 1.28 here), and the network row below is
> superseded — LiveFeed (v0.2.8) added one keyless `urllib` use
> (`agent/feed.py`), the agent's single network use.

Made 29 Nov 2026 ~18:47 WIB, after an external judge returned
all-UNVERIFIED because it had no terminal access. This bundle is the
raw terminal evidence that judge asked for — nothing here is quoted
from the author's docs; every line below is measured output.

- Clone: fresh `git clone https://github.com/JM-03/gogo-paper-trader.git`,
  HEAD `a3e213c` (22 commits, main).
- Raw log: `EVIDENCE_LOG.txt` in this folder (unedited terminal output).
A copy of both files also lives in the repo at `docs/EVIDENCE_BUNDLE.md`
and `docs/EVIDENCE_LOG.txt`, so a judge inspecting the repo finds them
without asking.

Latency note (v0.2.5 correction): latency is dominated by fsync —
the crash-safe latch writes temp + fsync + replace + fsync dir. The
old 0.27 ms / 1.4 ms figures were measured before atomic writes and
on tmpfs; the on-disk numbers above replace them.

## Headline results (all from the raw log)

| Check | Measured |
|---|---|
| Example run (600 cycles) | 420 ticks, 8 trades 3W/5L, equity $9,997.64, P&L −$2.36, max DD 0.15%, trace 604 lines verified intact |
| Backtest seed 7 | 230 bars, 20 trades, 10 wins, 50.0%, ROI +0.05%, PF 1.28, final equity $10,004.95 |
| Score | 8 calls / 8 resolved / 3 wins, hit rate 37.5%, calibration 1.000 |
| Trap pack | 20 items, 0 FAILED |
| Unit tests | Ran 117 tests, OK |
| kill -9, 2 positions open | resumed run reproduces uninterrupted run exactly: $9,997.64 |
| Corrupt positions.json | falls back to .bak (position restored); both copies corrupt → refuses to trade |
| Torn kill state.json after trip | latch stays tripped (fail CLOSED) |
| Torn final trace line | cut on resume, chain verifies (4 lines) |
| Tampered middle trace line | refuses to append |
| Network / secrets in agent/ | NONE FOUND at v0.2.5 (grep over socket/urllib/requests/http.client/GEMINI_API_KEY/api_key) — SUPERSEDED at v0.2.8: one keyless `urllib` use added by LiveFeed (`agent/feed.py`), the agent's single network use; README/SAFETY describe it |
| Video v2 (anonymous fetch) | watch page returns title + description without login — unlisted works; the judge's "unavailable" error came from an unauthenticated YouTube API check, which cannot see unlisted videos |
| Kill latency, example run (on-disk) | 18.845 ms trip → confirmed flat, 0 positions open (committed runs/example trace + summary.md). Earlier "0.27 ms" was v0.2.3, before atomic writes added two fsyncs to the latch — corrected in v0.2.5 |
| Kill latency, worst case (on-disk probe) | `python3 scripts/measure_kill_latency.py`: 3 positions, worst of 5 — typically ~70 ms, worst observed 140 ms under load. The old "1.4 ms" probe ran on /tmp (tmpfs, fsync nearly free) — corrected in v0.2.5 |
| Crash replay (real Aug 2024 data) | `--feed-csv data/btc_eth_crash.csv`: 360 ticks, 7 trades 6W/1L, equity $10,017.52, +$17.52, max DD 0.09%, trace 442 lines verified; ended on "3 consecutive policy rejections" kill trip at tick 360 |

## How to re-run (any terminal agent)

```bash
git clone https://github.com/JM-03/gogo-paper-trader.git
cd gogo-paper-trader
python3 -m agent run --runs-dir runs --run-id example --cycles 600
python3 -m agent verify runs/example
python3 -m agent backtest --seed 7
python3 -m agent score --run-dir runs/example
python3 -m agent traps traps
python3 -m unittest discover -s tests
```

Fault-injection cases are the unit tests in `tests/test_crash_safe_state.py`
and `tests/test_broker_persistence.py` (run by the suite above).
