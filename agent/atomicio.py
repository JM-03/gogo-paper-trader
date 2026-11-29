"""Crash-safe durable writes (U49).

The kill latch, the broker state and the audit trail are the state a
restart needs — and all three were written with a plain truncating
write, so a crash mid-write could destroy exactly the state the
restart depends on. The worst case was the kill latch: a torn
``state.json`` made ``_load`` return "untripped", silently releasing
a latch that was set.

Rules here:
- Write atomically: temp file in the same directory, flush, fsync,
  ``os.replace``, fsync the directory. A crash leaves either the old
  file or the new file, never a half-written one.
- Keep one last-good ``.bak`` copy before each replace, so a restore
  can fall back to it.
- Reads validate: a torn ``.bak`` is rejected by JSON parsing, never
  trusted.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path


def _fsync_dir(directory: Path) -> None:
    """Persist a directory entry (best effort — some filesystems refuse)."""
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_write_text(path: str | Path, text: str) -> None:
    """Write ``text`` to ``path`` so a crash can never tear it.

    The previous good copy is kept at ``<path>.bak`` (best effort)
    before the replace. A crash mid-write leaves the old file, the
    new file, or a stale ``.tmp`` — never a torn primary.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    if path.exists():
        try:
            shutil.copyfile(path, path.with_name(path.name + ".bak"))
        except OSError:
            pass  # the atomic replace below still protects this write
    os.replace(tmp, path)
    _fsync_dir(path.parent)


def load_json_with_backup(path: str | Path) -> dict | None:
    """Load a JSON object, falling back to the ``.bak`` copy.

    Returns None when both copies are missing or unparsable. The
    caller decides the fail direction — the kill latch fails closed,
    the broker refuses to trade.
    """
    path = Path(path)
    for candidate in (path, path.with_name(path.name + ".bak")):
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            return data
    return None
