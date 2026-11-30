# KILL-REPORT — kill switch with positions open, measured end to end

One artifact, one run, every number checkable. This is the kill-switch
evidence in a single file: the run, the positions, the trip, the
flatten, the confirmation, and the command to re-verify it.

> **What this number means.** Gogo's kill metric is **trip →
> confirmed flat**: the exposure is actually closed AND verified flat
> by re-reading the broker's live position list and reconciling the
> ledger. It is NOT "kill accepted" (a flag or state committed while
> exposure may still be open). A rival quoting a sub-millisecond
> "kill" is usually measuring acceptance, not closure — different
> things being measured. See "Semantics" below.

## The run

- **Run id:** `kill-midpos`
- **When:** 29 Nov 2026 ~21:17 WIB (`status.json` ts 1795961856.917269)
- **Command:** `python -m agent run --run-id kill-midpos --cycles 600 --pace 0.05`
- **Feed:** seeded simulation, seed 7, BTC/USD + ETH/USD, $10,000 paper
- **Outcome:** 152 ticks, 2 trades opened, 2 closed (0 wins / 2 losses),
  final equity **$9,998.41**, P&L **-$1.59**, max drawdown **0.01%**
- **End reason:** kill switch tripped (file)

## Timeline (tick-anchored)

The trace records ticks, not wall-clock time per step, so the sequence
below is anchored to ticks. The one wall-clock-measured number is the
trip → confirmed-flat latency, timed in-process with
`time.monotonic()` (see "How the latency is measured").

1. **Tick 151 — 2 positions open.**
   - BTC/USD **short 0.004402567340932639**
   - ETH/USD **long 0.06926993378015806** (entry 2887.2555, stop 2832.07,
     target 2970.03)
   - Prices at tick 151: BTC 45,454.99, ETH 2,887.36
2. **KILL flag written (layer: file)** between tick 151 and tick 152.
3. **Tick 152 — trip detected, positions flattened, flatness confirmed.**
   Measured **trip → confirmed flat: 34.286 ms**.
4. **Tick 152 — run ends.** End reason: "kill switch tripped (file)".
   Final equity $9,998.41.

## The kill event (trace seq 164, hash-chained)

```json
{
  "confirmed_flat": true,
  "kill_latency_ms": 34.286,
  "layer": "file",
  "ledger_reconciled": true,
  "positions_closed": 2,
  "positions_failed": [],
  "positions_remaining": [],
  "reason": "KILL flag present",
  "tick": 152
}
```

Event hash:
`a19c9ce8902fca8bafd5970b41af021f3f7be80e42da879774d91918250c93c2`

## How the latency is measured

`agent/run.py::_trip_and_flatten` starts a `time.monotonic()` clock
just before the trip and stops it after flatness is verified. The
measured path is: trip → `close_all` → re-read the broker's live
position list → ledger check (fills journal reconciled against live
cash/positions). The check does **not** trust the close calls' return
values, and a fault in one close is recorded, never aborts the kill.
The 34.286 ms therefore covers trip through *verified* flat — not
flag-write to detection (the flag is polled each tick; no wall-clock
timestamp for the write itself is recorded, so none is claimed).

## Verify it yourself

```bash
python -m agent verify runs/kill-midpos
# trace OK: 165 lines verified, chain intact
```

Files: `runs/kill-midpos/` (`trace.jsonl`, `status.json`, `summary.md`,
`KILL`, `bars.json`, `positions.json`, `positions.json.bak`,
`state.json`). Narrative + full position detail:
`evidence/kill-mid-position.txt`,
`evidence/kill-mid-position-summary.md`,
`evidence/kill-midpos-verify.txt`.

## Reproduce it

```bash
python -m agent run --run-id kill-midpos --cycles 600 --pace 0.05
# in a second shell, once positions are open:
python -m agent kill --reason "kill-mid-position demo"
```

The run trips at the next tick and the kill event lands in the trace
with the same shape as above. (Re-running writes a fresh run dir; the
committed `runs/kill-midpos` is the recorded evidence, not a live dir.)

## The same path, measured elsewhere

Same measured path (trip → confirmed flat), different setups:

| Setup | Worst of 5 / measured | Source |
|---|---|---|
| This run (seeded feed, 2 positions) | **34.286 ms** | this report |
| `kill-latency-probe`, repo disk (btrfs), 3 positions | 91.417 ms | judge #6 run, 30 Nov 2026 |
| `kill-latency-probe`, independent clean clone | 77.292 ms | competitive audit, 30 Nov 2026 |
| `kill-latency-probe`, Simular Box | 9.859 ms | 30 Nov 2026 |
| Repo disk, typical | 75–91 ms | SAFETY.md |
| Repo disk, one spike under heavy parallel load | 219.094 ms | SAFETY.md (disclosed) |

## Latch

After the trip the run directory is latched: no further orders can
execute from it, and reset requires a human reason
(`python -m agent reset --reason "..."`). The latch **fails closed**
on unreadable or corrupt state — a latch file that cannot be read is
treated as tripped, never as clear. That fail-closed behaviour was
the F1 finding of external judge #5 and was verified fixed two ways
by judge #6.

## Semantics — read this before comparing numbers

- **Gogo: trip → confirmed flat.** The clock stops only when the
  broker's live position list is empty AND the ledger reconciles.
  Exposure is closed and proven closed.
- **"Kill accepted" (e.g. LoopLasso ≤1.04 ms):** the kill is
  received and the state is committed. Nothing in that number says
  an open exposure was closed — in LoopLasso's case the protected
  artefact is a draft, and the same metric measured 38–44 ms on an
  independent VM.
- Comparing 34 ms (or 77–91 ms) against 1.04 ms without naming the
  metric compares closure against acceptance. The panel question is
  which metric protects something real.
