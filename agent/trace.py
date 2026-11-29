"""Audit trail: append-only JSONL, hash-chained.

Every run writes ``runs/<run-id>/trace.jsonl``: one JSON object per
event. Each line carries the sha256 of the previous line, so tampering
with any line breaks verification at that line. ``verify`` recomputes
the chain from scratch.

The append is deliberately the one non-atomic write in the agent:
rewriting the whole file per event (temp + fsync + replace) would be
O(n) per event on a hot path that writes ~600 events a run. The
trade-off is explicit: a crash mid-append leaves a torn FINAL line,
which resume detects and cuts (see ``_torn_tail``) — a break anywhere
else is tampering and still refuses. A transient I/O error retries
twice, then fails loudly: an audit event is never silently dropped.
"""

from __future__ import annotations

import hashlib
import json
import time

from .atomicio import atomic_write_text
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
                # U49: a crash mid-append leaves a torn FINAL line. Cut
                # just that line and continue the chain from the last
                # good one — the audit trail must not brick the agent
                # it protects. A break anywhere else is tampering:
                # still refuse.
                good, last_hash, torn_tail = _torn_tail(self.path)
                if not torn_tail:
                    raise ValueError(f"trace {self.path} is broken, refusing to append")
                atomic_write_text(
                    self.path, "".join(line + "\n" for line in good))
                last_seq = len(good)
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
        text = json.dumps(line, sort_keys=True) + "\n"
        # Retry a transient I/O error (a sandbox once raised Errno 5
        # on some appends) — then fail loudly. An audit event is never
        # silently dropped, and a failed append must not masquerade as
        # a written one: self.prev_hash only advances on success.
        last_exc: OSError | None = None
        for delay in (0.0, 0.05, 0.15):
            if delay:
                time.sleep(delay)
            try:
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(text)
                    fh.flush()  # U49: shrink the crash window to the write itself
                break
            except OSError as exc:  # noqa: BLE001 - retry, then re-raise below
                last_exc = exc
        else:
            raise last_exc  # type: ignore[misc]
        self.prev_hash = line_hash
        return line


def _torn_tail(path: str | Path) -> tuple[list[str], str, bool]:
    """Split a broken trace into its verified prefix and a verdict.

    Returns (good_lines, last_good_hash, torn_tail). ``torn_tail`` is
    True only when the LAST line fails to parse as JSON — the signature
    of a crash mid-append. A complete line that fails the chain (wrong
    seq, prev_hash or hash) is tampering, even at the tail, and the
    caller must refuse to resume.
    """
    path = Path(path)
    try:
        lines = [raw for raw in path.read_text(encoding="utf-8").splitlines()
                 if raw.strip()]
    except OSError:
        return [], GENESIS_HASH, False
    prev_hash = GENESIS_HASH
    good: list[str] = []
    for idx, raw in enumerate(lines):
        try:
            line = json.loads(raw)
        except json.JSONDecodeError:
            # A partial write: the line was cut off mid-append. That is
            # a crash signature — but only when it is the LAST line.
            # A partial line in the middle means the file was rewritten.
            return good, prev_hash, idx == len(lines) - 1
        seq = len(good) + 1
        if line.get("seq") != seq or line.get("prev_hash") != prev_hash:
            # Complete line, wrong chain: tampering, never a torn tail.
            return good, prev_hash, False
        payload = {
            "seq": line["seq"],
            "ts": line.get("ts"),
            "run_id": line.get("run_id"),
            "type": line.get("type"),
            "data": line.get("data"),
        }
        if _line_hash(prev_hash, payload) != line.get("hash"):
            return good, prev_hash, False
        prev_hash = line["hash"]
        good.append(raw)
    return good, prev_hash, False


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
