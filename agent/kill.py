"""Kill switch: five independent layers, one latched state.

Any layer stops everything immediately, mid-run, and cancels open
paper orders. Once tripped the switch is LATCHED: the agent cannot
restart itself. A human must run ``reset`` with a reason, and the
reset itself is logged.

Layers:
1. File flag — a file named ``KILL`` in the run directory.
2. Env var — ``GOGO_KILL=1``.
3. HTTP endpoint — ``POST /kill`` on the monitor server.
4. CLI — ``python -m agent kill --reason "..."``.
5. Auto-trip — drawdown / daily loss / injection storm / bad feed /
   repeated policy rejections (checked by the run loop).

State lives in ``state.json`` inside the run directory so a restart
(or a second process) sees the same latched state.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .atomicio import atomic_write_text

KILL_FILE = "KILL"
KILL_ENV = "GOGO_KILL"
STATE_FILE = "state.json"


@dataclass
class KillState:
    """Latched kill state, persisted to ``state.json``."""

    tripped: bool = False
    layer: str = ""
    reason: str = ""
    tick: int = 0


class KillSwitch:
    """Owns kill-switch state for one run directory."""

    def __init__(self, run_dir: str | Path) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.state = self._load()

    def _state_path(self) -> Path:
        return self.run_dir / STATE_FILE

    def _load(self) -> KillState:
        # F1 (judge #5): the .bak is trusted ONLY when it is itself
        # tripped. A stale untripped .bak — left behind by
        # trip -> reset -> trip — must never silently release the
        # latch when the primary tears. The U49 fail-closed rule
        # stands: an unreadable primary with no tripped backup
        # reads as tripped, and only a human reset clears it.
        path = self._state_path()
        data = self._read_json(path) if path.exists() else None
        if data is not None:
            return self._state_from(data)
        bak = self._read_json(path.with_name(path.name + ".bak"))
        if bak is not None and bak.get("tripped"):
            return self._state_from(bak)
        if path.exists():
            return KillState(tripped=True, layer="corrupt-state",
                             reason="kill state unreadable — fail closed",
                             tick=0)
        return KillState()

    @staticmethod
    def _read_json(path: Path) -> dict | None:
        """One JSON object from ``path``; None when missing, torn or
        not an object. Never raises."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def _state_from(data: dict) -> KillState:
        """KillState from parsed JSON; fail CLOSED on bad field types."""
        try:
            return KillState(
                tripped=bool(data.get("tripped", False)),
                layer=str(data.get("layer", "")),
                reason=str(data.get("reason", "")),
                tick=int(data.get("tick", 0)),
            )
        except (TypeError, ValueError):
            return KillState(tripped=True, layer="corrupt-state",
                             reason="kill state unreadable — fail closed",
                             tick=0)

    def _save(self) -> None:
        atomic_write_text(
            self._state_path(),
            json.dumps(
                {
                    "tripped": self.state.tripped,
                    "layer": self.state.layer,
                    "reason": self.state.reason,
                    "tick": self.state.tick,
                },
                indent=2,
            ),
        )

    def is_tripped(self) -> bool:
        """True if latched, or if the file flag / env var is set now."""
        if self.state.tripped:
            return True
        if (self.run_dir / KILL_FILE).exists():
            return True
        return os.environ.get(KILL_ENV) == "1"

    def trip(self, layer: str, reason: str, tick: int) -> KillState:
        """Latch the switch. Idempotent: the first trip wins, later
        trips are ignored so the original reason is preserved."""
        if self.state.tripped:
            return self.state
        self.state = KillState(tripped=True, layer=layer, reason=reason, tick=tick)
        self._save()
        return self.state

    def trip_file(self, tick: int) -> KillState | None:
        """Trip via the file flag if the file exists."""
        if (self.run_dir / KILL_FILE).exists():
            return self.trip("file", f"{KILL_FILE} flag present", tick)
        return None

    def trip_env(self, tick: int) -> KillState | None:
        """Trip via the environment variable if it is set."""
        if os.environ.get(KILL_ENV) == "1":
            return self.trip("env", f"{KILL_ENV}=1", tick)
        return None

    def reset(self, reason: str, tick: int) -> KillState:
        """Human-only reset. Requires a reason; clears the latch and
        removes the file flag so the next run starts clean. The caller
        is responsible for logging the reset in the trace.
        """
        if not reason.strip():
            raise ValueError("reset requires a non-empty reason")
        flag = self.run_dir / KILL_FILE
        if flag.exists():
            flag.unlink()
        self.state = KillState(tripped=False, layer="", reason="", tick=tick)
        self._save()
        return self.state
