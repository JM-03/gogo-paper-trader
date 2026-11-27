"""Audit trail: append-only JSONL, hash-chained.

Every run writes ``runs/<run-id>/trace.jsonl``: one JSON object per
event. Each line carries the sha256 of the previous line, so tampering
with any line breaks verification at that line. ``verify`` recomputes
the chain from scratch.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

GENESIS_HASH = "0" * 64


def _line_hash(prev_hash: str, payload: dict) -> str:
    """sha256 of the previous hash plus the canonical payload JSON."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{prev_hash}:{canonical}".encode("utf-8")).hexdigest()


class TraceWriter:
    """Appends hash-chained events to a run's trace file."""

    def __init__(self, path: str | Path, run_id: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.seq = 0
        self.prev_hash = GENESIS_HASH
        if self.path.exists():
            # Resume an existing trace: replay it to continue the chain.
            ok, last_seq, last_hash = verify_trace(self.path)
            if not ok:
                raise ValueError(f"trace {self.path} is broken, refusing to append")
            self.seq = last_seq
            self.prev_hash = last_hash

    def append(self, event_type: str, data: dict, ts: int | None = None) -> dict:
        """Append one event and return the written line object."""
        self.seq += 1
        payload = {
            "seq": self.seq,
            "ts": ts,
            "run_id": self.run_id,
            "type": event_type,
            "data": data,
        }
        line_hash = _line_hash(self.prev_hash, payload)
        line = {**payload, "prev_hash": self.prev_hash, "hash": line_hash}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, sort_keys=True) + "\n")
        self.prev_hash = line_hash
        return line


def verify_trace(path: str | Path) -> tuple[bool, int, str]:
    """Verify a trace file. Returns (ok, last_seq, last_hash).

    ``ok`` is False when any line is malformed, out of sequence, or
    its hash does not recompute. ``last_seq``/``last_hash`` describe
    how far verification got, so a caller can report the first broken
    line number.
    """
    path = Path(path)
    if not path.exists():
        return False, 0, GENESIS_HASH
    prev_hash = GENESIS_HASH
    seq = 0
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False, 0, GENESIS_HASH
    for raw in lines:
        if not raw.strip():
            continue
        try:
            line = json.loads(raw)
        except json.JSONDecodeError:
            return False, seq, prev_hash
        seq += 1
        if line.get("seq") != seq:
            return False, seq, prev_hash
        if line.get("prev_hash") != prev_hash:
            return False, seq, prev_hash
        payload = {
            "seq": line["seq"],
            "ts": line.get("ts"),
            "run_id": line.get("run_id"),
            "type": line.get("type"),
            "data": line.get("data"),
        }
        if _line_hash(prev_hash, payload) != line.get("hash"):
            return False, seq, prev_hash
        prev_hash = line["hash"]
    return True, seq, prev_hash
