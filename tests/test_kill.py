"""Kill-switch tests: all five layers trip, the latch holds, reset works."""

import os
import tempfile
import unittest
from pathlib import Path

from agent.kill import KillSwitch


class TestKillSwitch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.tmp.name)
        self.switch = KillSwitch(self.run_dir)

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("GOGO_KILL", None)

    def test_starts_untripped(self):
        self.assertFalse(self.switch.is_tripped())

    def test_file_flag_trips(self):
        (self.run_dir / "KILL").write_text("stop\n", encoding="utf-8")
        self.assertTrue(self.switch.is_tripped())
        state = self.switch.trip_file(tick=10)
        self.assertIsNotNone(state)
        self.assertEqual(state.layer, "file")

    def test_env_var_trips(self):
        os.environ["GOGO_KILL"] = "1"
        self.assertTrue(self.switch.is_tripped())
        state = self.switch.trip_env(tick=5)
        self.assertIsNotNone(state)
        self.assertEqual(state.layer, "env")

    def test_env_var_other_value_does_not_trip(self):
        os.environ["GOGO_KILL"] = "0"
        self.assertFalse(self.switch.is_tripped())

    def test_manual_trip_latches(self):
        self.switch.trip("cli", "operator stop", tick=3)
        self.assertTrue(self.switch.is_tripped())
        # A second trip does not overwrite the first reason.
        self.switch.trip("auto", "drawdown", tick=4)
        self.assertEqual(self.switch.state.layer, "cli")
        self.assertEqual(self.switch.state.reason, "operator stop")

    def test_latch_survives_reload(self):
        self.switch.trip("file", "flag present", tick=7)
        reloaded = KillSwitch(self.run_dir)
        self.assertTrue(reloaded.is_tripped())
        self.assertEqual(reloaded.state.layer, "file")

    def test_reset_requires_reason(self):
        self.switch.trip("cli", "stop", tick=1)
        with self.assertRaises(ValueError):
            self.switch.reset("   ", tick=2)

    def test_reset_clears_latch_and_flag(self):
        (self.run_dir / "KILL").write_text("stop\n", encoding="utf-8")
        self.switch.trip("file", "flag present", tick=1)
        self.switch.reset("demo done", tick=2)
        self.assertFalse(self.switch.is_tripped())
        self.assertFalse((self.run_dir / "KILL").exists())

    def test_auto_trip_layer(self):
        state = self.switch.trip("auto", "drawdown 5.10%", tick=99)
        self.assertTrue(state.tripped)
        self.assertEqual(state.layer, "auto")

    def test_cli_reset_logs_event_in_trace(self):
        # SAFETY.md promise: the reset itself is logged with its reason.
        from argparse import Namespace

        from agent.__main__ import _cmd_reset
        from agent.trace import TraceWriter, verify_trace

        TraceWriter(self.run_dir / "trace.jsonl", "test-run").append(
            "run_start", {"seed": 7}
        )
        self.switch.trip("file", "flag present", tick=1)
        rc = _cmd_reset(Namespace(
            run_dir=str(self.run_dir), runs_dir="runs",
            reason="demo done",
        ))
        self.assertEqual(rc, 0)
        text = (self.run_dir / "trace.jsonl").read_text(encoding="utf-8")
        self.assertIn('"reset"', text)
        self.assertIn("demo done", text)
        ok, seq, _ = verify_trace(self.run_dir / "trace.jsonl")
        self.assertTrue(ok)
        self.assertEqual(seq, 2)
        self.assertFalse(KillSwitch(self.run_dir).is_tripped())


if __name__ == "__main__":
    unittest.main()
