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

from .atomicio import atomic_write_text, load_json_with_backup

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
        path = self._state_path()
        if not path.exists():
            return KillState()
        data = load_json_with_backup(path)
        if data is None:
            # Fail CLOSED (U49): an unreadable state file must never
            # silently un-latch a kill. A torn write after a trip used
            # to return "untripped" here. A human resets with a reason.
            return KillState(tripped=True, layer="corrupt-state",
                             reason="kill state unreadable — fail closed",
                             tick=0)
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
