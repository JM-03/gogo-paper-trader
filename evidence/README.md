# Evidence — everything a judge needs, already run

Every file here is the output of a real command, not a claim. Re-run
any of them from the repo root; the README's rehearsal section gives
the exact commands.

| File | What it proves | Command |
|---|---|---|
| `tests.txt` | 174 tests green (14.9 s) | `python -m unittest discover -s tests` |
| `traps.txt` | Trap pack 20 items, 0 failed | `python -m agent traps traps/` |
| `backtest.txt` | Seeded backtest: 17 trades, 58.8% win, PF 1.93 | `python -m agent backtest` |
| `kill-latency-probe.txt` | Trip → confirmed flat, worst of 5 on this machine | `python -m agent kill-latency-probe` |
| `gate-demo.txt` | Outside proposals judged: approve / shrink / veto | `python examples/external_agent.py` |
| `live-proof.txt` | Live paper prices vs an independent curl cross-check | `python -m agent run --feed-live --run-id live-proof --cycles 12 --pace 5` |
| `kill-mid-position.txt` | Kill with 2 positions open: both flattened, latch, 34.286 ms | `runs/kill-midpos` (see summary below) |
| `long-run.md` | Overnight live-paper run (started 29 Nov ~21:17 WIB) | `runs/live-overnight/` |
| `example-run.md` | The documented example run (seeded, reproducible) | `runs/example/` |
| `*-verify.txt` | Hash-chain verification of each run's trace | `python -m agent verify <run-dir>` |

Run directories themselves are gitignored (except `runs/example/`);
the files above are the committed excerpts a judge can check without
re-running anything. The full traces live in `runs/` on the author's
machine and in any clean clone that re-runs the commands.
