"""U49 tests: crash-safe durable state.

A crash mid-write must never destroy the state a restart needs:
- kill latch fails CLOSED on an unreadable state file (never silently
  un-latches), and only trusts a .bak copy that is itself tripped —
  a stale untripped .bak must never release the latch (F1, judge #5);
- broker state restores from .bak, and refuses to trade only when
  both copies are unusable;
- a torn final trace line is cut on resume; a break anywhere else
  still refuses.
"""

import json
import tempfile
import unittest
from pathlib import Path

from agent.atomicio import atomic_write_text, load_json_with_backup
from agent.broker import PaperBroker
from agent.kill import KillSwitch
from agent.trace import TraceWriter, verify_trace


class TestAtomicWrite(unittest.TestCase):
    def test_round_trip_and_backup_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            atomic_write_text(path, '{"v": 1}')
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"v": 1})
            self.assertFalse((Path(tmp) / "state.json.bak").exists())
            atomic_write_text(path, '{"v": 2}')
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"v": 2})
            self.assertEqual(
                json.loads((Path(tmp) / "state.json.bak").read_text(
                    encoding="utf-8")), {"v": 1})

    def test_load_falls_back_to_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            atomic_write_text(path, '{"v": 1}')
            atomic_write_text(path, '{"v": 2}')
            path.write_text('{"v": 2', encoding="utf-8")  # torn primary
            self.assertEqual(load_json_with_backup(path), {"v": 1})

    def test_load_returns_none_when_both_unusable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            atomic_write_text(path, '{"v": 1}')
            atomic_write_text(path, '{"v": 2}')
            path.write_text('{"v":', encoding="utf-8")
            (Path(tmp) / "state.json.bak").write_text('{"v":', encoding="utf-8")
            self.assertIsNone(load_json_with_backup(path))


class TestKillLatchFailClosed(unittest.TestCase):
    def test_torn_state_after_trip_stays_tripped(self):
        with tempfile.TemporaryDirectory() as tmp:
            kill = KillSwitch(tmp)
            kill.trip("auto", "test trip", 10)
            self.assertTrue(kill.is_tripped())
            # Simulate a crash mid-save: tear the state file.
            (Path(tmp) / "state.json").write_text('{"tripped": true, "lay',
                                                  encoding="utf-8")
            restarted = KillSwitch(tmp)
            self.assertTrue(restarted.is_tripped())  # fail CLOSED, not open
            self.assertEqual(restarted.state.layer, "corrupt-state")

    def test_torn_primary_restores_from_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            kill = KillSwitch(tmp)
            kill.trip("auto", "test trip", 10)
            kill._save()  # second save rotates the tripped state to .bak
            (Path(tmp) / "state.json").write_text('{"tripped": true, "lay',
                                                  encoding="utf-8")
            restarted = KillSwitch(tmp)
            self.assertTrue(restarted.is_tripped())
            self.assertEqual(restarted.state.reason, "test trip")

    def test_bak_untripped_never_releases_latch(self):
        """F1 (judge #5): trip -> reset -> trip leaves an UNTRIPPED
        .bak; tearing the primary must NOT release the latch."""
        with tempfile.TemporaryDirectory() as tmp:
            kill = KillSwitch(tmp)
            kill.trip("auto", "first trip", 10)
            kill.reset("human reset", 11)
            kill.trip("auto", "second trip", 12)
            # The trap: the .bak now holds the reset (untripped) state.
            bak = json.loads((Path(tmp) / "state.json.bak").read_text(
                encoding="utf-8"))
            self.assertFalse(bak["tripped"])
            (Path(tmp) / "state.json").write_text('{"tripped": true, "lay',
                                                  encoding="utf-8")
            restarted = KillSwitch(tmp)
            self.assertTrue(restarted.is_tripped())  # fail CLOSED, not open
            self.assertEqual(restarted.state.layer, "corrupt-state")

    def test_missing_state_is_still_a_fresh_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(KillSwitch(tmp).is_tripped())


class TestBrokerBackupRestore(unittest.TestCase):
    def _broker(self, tmp):
        return PaperBroker(starting_equity=10000.0, fee_bps=10,
                           slippage_atr=0.1,
                           state_path=Path(tmp) / "positions.json")

    def test_restore_falls_back_to_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker = self._broker(tmp)
            broker.open_position("BTC/USD", "long", 0.01, 50000.0,
                                 49000.0, 51500.0, tick=1, atr=1000.0)
            broker.close_position(broker.positions[0], 50500.0, tick=2,
                                  reason="target")  # second save -> .bak
            # Tear the primary: restore must use the .bak (open position).
            (Path(tmp) / "positions.json").write_text('{"cash": 100',
                                                     encoding="utf-8")
            restored = self._broker(tmp)
            self.assertEqual(len(restored.positions), 1)
            self.assertEqual(restored.positions[0].symbol, "BTC/USD")

    def test_both_corrupt_still_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker = self._broker(tmp)
            broker.open_position("BTC/USD", "long", 0.01, 50000.0,
                                 49000.0, 51500.0, tick=1, atr=1000.0)
            (Path(tmp) / "positions.json").write_text('{"cash": 100',
                                                     encoding="utf-8")
            with self.assertRaises(ValueError):
                self._broker(tmp)


class TestTraceTornTail(unittest.TestCase):
    def test_torn_final_line_is_cut_on_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            writer = TraceWriter(path, "run-test")
            writer.append("a", {"x": 1})
            writer.append("b", {"x": 2})
            writer.append("c", {"x": 3})
            # Simulate a crash mid-append: a torn partial fourth line.
            with path.open("a", encoding="utf-8") as fh:
                fh.write('{"seq": 4, "ts": null, "run_id": "run-test", "ty')
            self.assertFalse(verify_trace(path)[0])
            resumed = TraceWriter(path, "run-test")
            self.assertEqual(resumed.seq, 3)
            resumed.append("d", {"x": 4})
            ok, seq, _ = verify_trace(path)
            self.assertTrue(ok)
            self.assertEqual(seq, 4)

    def test_broken_middle_line_still_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            writer = TraceWriter(path, "run-test")
            writer.append("a", {"x": 1})
            writer.append("b", {"x": 2})
            writer.append("c", {"x": 3})
            lines = path.read_text(encoding="utf-8").splitlines()
            tampered = json.loads(lines[1])
            tampered["data"] = {"x": 999}  # breaks the hash of line 2
            lines[1] = json.dumps(tampered, sort_keys=True)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                TraceWriter(path, "run-test")


if __name__ == "__main__":
    unittest.main()
