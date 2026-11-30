"""Tests for the kill-latency probe's filesystem label (U60, judge #6).

The latency number is disk-dependent (two fsyncs), so the probe
must say which filesystem it measured on — otherwise a 1.854 ms
number from a tmpfs-backed sandbox and an 88 ms number from a disk
look like the same claim. No test touches the network.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from agent.latency_probe import filesystem_label

FAKE_MOUNTS = """\
overlay / overlay rw,relatime 0 0
tmpfs /tmp tmpfs rw,nosuid,nodev 0 0
/dev/sda1 /home ext4 rw,relatime 0 0
"""


class TestFilesystemLabel(unittest.TestCase):
    def test_tmpfs_path_labels_tmpfs(self):
        label = filesystem_label(Path("/tmp/foo"), FAKE_MOUNTS)
        self.assertEqual(label, "tmpfs (/tmp)")

    def test_repo_path_labels_longest_mount(self):
        label = filesystem_label(Path("/home/hatch/workspace"), FAKE_MOUNTS)
        self.assertEqual(label, "ext4 (/home)")

    def test_root_labels_overlay(self):
        label = filesystem_label(Path("/etc"), FAKE_MOUNTS)
        self.assertEqual(label, "overlay (/)")

    def test_unreadable_mounts_returns_unknown(self):
        label = filesystem_label(Path("/tmp"), "")
        self.assertTrue(label.startswith("unknown"))

    def test_real_proc_mounts_labels_repo(self):
        label = filesystem_label(Path(__file__).resolve().parents[1])
        self.assertIn("(", label)
        self.assertIn(")", label)


if __name__ == "__main__":
    unittest.main()
