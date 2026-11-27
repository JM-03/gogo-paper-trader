"""Watchdog tests: heartbeat staleness trips the kill flag (U27)."""

import importlib.util
import json
import tempfile
import time
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "watchdog", Path(__file__).resolve().parent.parent / "scripts" / "watchdog.py"
)
assert _SPEC is not None and _SPEC.loader is not None
watchdog = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(watchdog)


class TestWatchdog(unittest.TestCase):
    def _run_dir_with_heartbeat(self, age_seconds: float) -> Path:
        tmp = Path(tempfile.mkdtemp())
        (tmp / "status.json").write_text(
            json.dumps({"run_id": "test", "tick": 10, "ts": time.time() - age_seconds}),
            encoding="utf-8",
        )
        return tmp

    def test_fresh_heartbeat_is_ok(self):
        run_dir = self._run_dir_with_heartbeat(age_seconds=5)
        self.assertEqual(watchdog.check(run_dir, max_stale=30), "ok")
        self.assertFalse((run_dir / "KILL").exists())

    def test_stale_heartbeat_trips(self):
        run_dir = self._run_dir_with_heartbeat(age_seconds=120)
        self.assertEqual(watchdog.check(run_dir, max_stale=30), "stale")
        flag = watchdog.trip(run_dir, "no heartbeat for >30s")
        self.assertTrue(flag.exists())
        self.assertIn("watchdog", flag.read_text(encoding="utf-8"))

    def test_no_heartbeat_does_not_trip(self):
        run_dir = Path(tempfile.mkdtemp())
        self.assertEqual(watchdog.check(run_dir, max_stale=30), "no-heartbeat")
        self.assertFalse((run_dir / "KILL").exists())


if __name__ == "__main__":
    unittest.main()
