"""Trace tests: the hash chain verifies, tampering is caught."""

import json
import tempfile
import unittest
from pathlib import Path

from agent.trace import TraceWriter, verify_trace


class TestTrace(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "trace.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_chain_verifies(self):
        writer = TraceWriter(self.path, "run-test")
        for i in range(5):
            writer.append("tick", {"price": 50000 + i}, ts=i)
        ok, seq, _ = verify_trace(self.path)
        self.assertTrue(ok)
        self.assertEqual(seq, 5)

    def test_tampered_line_fails_at_that_line(self):
        writer = TraceWriter(self.path, "run-test")
        for i in range(5):
            writer.append("tick", {"price": 50000 + i}, ts=i)
        lines = self.path.read_text(encoding="utf-8").splitlines()
        tampered = json.loads(lines[2])
        tampered["data"]["price"] = 1.0
        lines[2] = json.dumps(tampered, sort_keys=True)
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        ok, seq, _ = verify_trace(self.path)
        self.assertFalse(ok)
        self.assertEqual(seq, 3)  # first broken line (1-based)

    def test_missing_file_fails(self):
        ok, seq, _ = verify_trace(Path(self.tmp.name) / "nope.jsonl")
        self.assertFalse(ok)
        self.assertEqual(seq, 0)

    def test_resume_continues_chain(self):
        writer = TraceWriter(self.path, "run-test")
        writer.append("tick", {"price": 50000}, ts=1)
        resumed = TraceWriter(self.path, "run-test")
        resumed.append("tick", {"price": 50001}, ts=2)
        ok, seq, _ = verify_trace(self.path)
        self.assertTrue(ok)
        self.assertEqual(seq, 2)

    def test_refuses_to_append_to_broken_trace(self):
        writer = TraceWriter(self.path, "run-test")
        writer.append("tick", {"price": 50000}, ts=1)
        lines = self.path.read_text(encoding="utf-8").splitlines()
        tampered = json.loads(lines[0])
        tampered["data"]["price"] = 999.0
        self.path.write_text(json.dumps(tampered, sort_keys=True) + "\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            TraceWriter(self.path, "run-test")


if __name__ == "__main__":
    unittest.main()
