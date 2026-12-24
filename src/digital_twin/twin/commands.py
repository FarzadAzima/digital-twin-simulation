"""Twin-to-simulator command synchronisation (SIM-34 as amended).

Closed loop from user/controller action to simulated physical response.
Command lifecycle is a first-class state machine:
  DRAFT -> VALIDATING -> QUEUED(applies at tick N+1) -> ACCEPTED -> APPLIED -> COMPLETED
  terminal: REJECTED | TIMED_OUT | SUPERSEDED

Commands valid only if present in the binding's command subset. Pre-validation
uses manifest ranges/interlocks/units before tick-boundary queueing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal
import time


CommandStatus = Literal[
    "DRAFT", "VALIDATING", "QUEUED", "ACCEPTED", "APPLIED", "COMPLETED",
    "REJECTED", "TIMED_OUT", "SUPERSEDED",
]


@dataclass
class CommandRecord:
    command_id: str
    run_id: str
    asset_id: str
    command_def_id: str  # e.g. "pitch.set"
    target_component_ref: str
    value: Any
    unit: str
    effective_tick: int  # first tick >= receipt (tick-boundary rule)
    idempotency_key: str | None
    correlation_id: str
    status: CommandStatus = "DRAFT"
    reason: str | None = None
    applied_tick: int | None = None
    applied_value: Any | None = None  # actual-applied (not requested)
    actor: str | None = None
    wall_created_s: float = field(default_factory=time.time)
    wall_updated_s: float = field(default_factory=time.time)

    def to_audit_entry(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "correlation_id": self.correlation_id,
            "idempotency_key": self.idempotency_key,
            "status": self.status,
            "reason": self.reason,
            "effective_tick": self.effective_tick,
            "applied_tick": self.applied_tick,
            "applied_value": self.applied_value,
            "actor": self.actor,
            "wall_created_s": self.wall_created_s,
            "wall_updated_s": self.wall_updated_s,
        }


class CommandService:
    """Manages the command lifecycle per run.

    Commands are never dropped silently. Rejected commands do not change
    commanded state. Duplicate idempotency keys apply once.
    """

    def __init__(self):
        self._commands: dict[str, CommandRecord] = {}  # correlation_id -> record
        self._by_idempotency: dict[str, str] = {}  # idempotency_key -> correlation_id
        self._pending: dict[str, CommandRecord] = {}  # command_id -> record awaiting tick

    # ---- submission ------------------------------------------------------

    def submit(
        self,
        command_id: str,
        run_id: str,
        asset_id: str,
        command_def_id: str,
        target_component_ref: str,
        value: Any,
        unit: str,
        effective_tick: int,
        idempotency_key: str | None,
        actor: str | None = None,
    ) -> CommandRecord:
        correlation_id = f"{run_id}:{command_id}:{effective_tick}"

        # Duplicate protection: same idempotency key applies once
        if idempotency_key and idempotency_key in self._by_idempotency:
            existing_cid = self._by_idempotency[idempotency_key]
            return self._commands[existing_cid]

        # Cannot issue while a command for the same target is pending
        pending = self._pending.get(command_def_id)
        if pending and pending.status in ("QUEUED", "ACCEPTED", "APPLIED"):
            pending.status = "SUPERSEDED"
            pending.wall_updated_s = time.time()

        record = CommandRecord(
            command_id=command_id,
            run_id=run_id,
            asset_id=asset_id,
            command_def_id=command_def_id,
            target_component_ref=target_component_ref,
            value=value,
            unit=unit,
            effective_tick=effective_tick,
            idempotency_key=idempotency_key,
            correlation_id=correlation_id,
            actor=actor,
        )
        record.status = "VALIDATING"
        record.wall_created_s = time.time()
        record.wall_updated_s = time.time()

        self._commands[correlation_id] = record
        if idempotency_key:
            self._by_idempotency[idempotency_key] = correlation_id
        self._pending[command_def_id] = record
        return record

    # ---- pre-validation (uses manifest ranges/interlocks/units) ---------

    def validate(self, record: CommandRecord, manifest_entry: dict[str, Any]) -> None:
        """Validate unit/range/expiry/interlocks before tick-boundary queueing."""
        # Range check
        if "range_min" in manifest_entry and record.value < manifest_entry["range_min"]:
            self._reject(record, f"value {record.value} below range_min {manifest_entry['range_min']}")
            return
        if "range_max" in manifest_entry and record.value > manifest_entry["range_max"]:
            self._reject(record, f"value {record.value} above range_max {manifest_entry['range_max']}")
            return
        # Unit check
        if manifest_entry.get("unit") and record.unit != manifest_entry["unit"]:
            self._reject(record, f"unit {record.unit} != manifest {manifest_entry['unit']}")
            return
        # Interlocks
        for interlock in manifest_entry.get("interlocks", []):
            if not self._interlock_satisfied(interlock):
                self._reject(record, f"interlock not satisfied: {interlock}")
                return
        record.status = "ACCEPTED"
        record.wall_updated_s = time.time()

    def _interlock_satisfied(self, interlock: str) -> bool:
        # Placeholder: actual implementation consults twin state / simulator
        return True

    def _reject(self, record: CommandRecord, reason: str) -> None:
        record.status = "REJECTED"
        record.reason = reason
        record.wall_updated_s = time.time()
        # Restore widget to last ACKed setpoint (caller handles UI)
        self._pending.pop(record.command_def_id, None)

    # ---- tick-boundary application ---------------------------------------

    def apply_at_tick(self, record: CommandRecord, applied_value: Any, tick: int) -> None:
        """Simulator acknowledges command applied at effective_tick."""
        if record.status != "ACCEPTED":
            return
        record.status = "APPLIED"
        record.applied_tick = tick
        record.applied_value = applied_value
        record.wall_updated_s = time.time()

    def complete(self, record: CommandRecord) -> None:
        if record.status == "APPLIED":
            record.status = "COMPLETED"
            record.wall_updated_s = time.time()
            self._pending.pop(record.command_def_id, None)

    def timeout(self, record: CommandRecord) -> None:
        if record.status in ("QUEUED", "ACCEPTED", "APPLIED"):
            record.status = "TIMED_OUT"
            record.reason = "command not applied within deadline"
            record.wall_updated_s = time.time()
            self._pending.pop(record.command_def_id, None)

    def get(self, correlation_id: str) -> CommandRecord | None:
        return self._commands.get(correlation_id)

    def pending_for(self, command_def_id: str) -> CommandRecord | None:
        return self._pending.get(command_def_id)


__all__ = [
    "CommandService",
    "CommandRecord",
    "CommandStatus",
]
