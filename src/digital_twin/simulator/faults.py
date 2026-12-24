"""Fault and degradation injection (SIM-22).

Provides a fault-plugin framework where faults target components/signals
with severity, onset, ramp, duration, and recovery behavior. Faults modify
physical parameters (not signal hacks) so coupled signals respond
consistently. Ground-truth fault records are separate from twin detection.

Fault classes:
- process: affects physics parameters (bearing friction, gate efficiency, etc.)
- sensor: affects measurement (bias, drift, dropout, stuck)
- actuator: affects actuator behavior (stuck, slow, failed)
- environment: affects boundary inputs (inflow multiplier, wind bias)

Each fault records its injection truth separately from twin-side detection,
so evaluation of detection delay and false alarm rate is possible.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal
import math


FaultClass = Literal["process", "sensor", "actuator", "environment"]
OnsetProfile = Literal["step", "ramp", "exponential"]


@dataclass
class FaultDefinition:
    """Declares a fault type: target, severity range, onset, signature."""

    fault_id: str
    fault_class: FaultClass = "process"
    target_patterns: list[str] = field(default_factory=list)
    physical_parameter_modified: str | None = None
    severity_min: float = 0.0
    severity_max: float = 1.0
    severity_physical_mapping: dict[str, Any] = field(default_factory=dict)
    onset_profile: OnsetProfile = "step"
    onset_time_constant_s: float | None = None
    duration_s: float | None = None
    recovery_s: float | None = None
    propagation_path: list[str] = field(default_factory=list)
    signature_signal_ids: list[str] = field(default_factory=list)
    min_detectable_severity: float | None = None
    ground_truth_visibility: list[str] = field(
        default_factory=lambda: ["engineer", "instructor"]
    )


@dataclass
class FaultInjection:
    """Records an active fault injection: truth data for evaluation."""

    fault_id: str
    target_component: str
    severity: float
    start_tick: int
    end_tick: int | None = None
    injected_at_tick: int | None = None
    removed_at_tick: int | None = None
    active: bool = True


@dataclass
class FaultEvent:
    """Audit event for fault injection/removal."""

    event_id: str
    tick: int
    sim_time_s: float
    fault_id: str
    action: str  # inject | remove | modify
    severity: float | None = None
    actor: str | None = None
    reason: str | None = None


class Fault:
    """A single active fault instance applied to a simulator component.

    Computes severity over time based on onset profile and tracks
    active/inactive state.
    """

    def __init__(
        self,
        definition: FaultDefinition,
        severity: float,
        start_tick: int,
        duration_ticks: int | None = None,
    ):
        self.definition = definition
        self.severity = max(definition.severity_min, min(definition.severity_max, severity))
        self.severity_max = definition.severity_max
        self.start_tick = start_tick
        self.duration_ticks = duration_ticks
        self.end_tick = start_tick + duration_ticks if duration_ticks else None
        self._tick = 0
        self._active = False
        self._removed = False

    def current_severity(self, tick: int) -> float:
        """Compute effective severity at given tick based on onset profile."""
        if self._removed or tick < self.start_tick:
            return 0.0
        if self.end_tick is not None and tick >= self.end_tick:
            return 0.0

        elapsed_ticks = tick - self.start_tick
        elapsed_s = elapsed_ticks  # assumes 1 tick = 1 second for severity calc

        if self.definition.onset_profile == "step":
            eff = self.severity
        elif self.definition.onset_profile == "ramp":
            if self.definition.onset_time_constant_s:
                tau = self.definition.onset_time_constant_s
                eff = self.severity * (1.0 - math.exp(-elapsed_s / tau))
            else:
                eff = self.severity
        elif self.definition.onset_profile == "exponential":
            if self.definition.onset_time_constant_s:
                tau = self.definition.onset_time_constant_s
                eff = self.severity * math.exp(-elapsed_s / tau)
            else:
                eff = self.severity
        else:
            eff = self.severity

        # Recovery: after end_tick - recovery_s, severity decays to 0
        if self.end_tick is not None and self.definition.recovery_s:
            recovery_start = self.end_tick - self.definition.recovery_s
            if tick >= recovery_start:
                recovery_elapsed = tick - recovery_start
                eff *= max(0.0, 1.0 - recovery_elapsed / self.definition.recovery_s)

        return max(0.0, min(self.severity_max, eff))

    def is_active(self, tick: int) -> bool:
        if self._removed:
            return False
        if tick < self.start_tick:
            return False
        if self.end_tick is not None and tick >= self.end_tick:
            return False
        return True

    def remove(self) -> None:
        self._removed = True

    def snapshot(self) -> dict[str, Any]:
        return {
            "fault_id": self.definition.fault_id,
            "severity": self.severity,
            "start_tick": self.start_tick,
            "end_tick": self.end_tick,
            "active": self._active,
            "removed": self._removed,
        }

    def restore(self, state: dict[str, Any]) -> None:
        self.severity = state.get("severity", 0.0)
        self.start_tick = state.get("start_tick", 0)
        self.end_tick = state.get("end_tick")
        self._active = state.get("active", False)
        self._removed = state.get("removed", False)


class FaultInjectionManager:
    """Manages fault injections for a simulation run.

    Tracks active faults, computes their effective severity, and audits
    all injection/removal actions. Ground-truth fault data is kept separate
    from twin-side detection.
    """

    def __init__(self, fault_definitions: dict[str, FaultDefinition] | None = None):
        self.definitions: dict[str, FaultDefinition] = fault_definitions or {}
        self._active_faults: dict[str, Fault] = {}
        self._event_history: list[FaultEvent] = []
        self._event_counter = 0

    def register_definition(self, definition: FaultDefinition) -> None:
        self.definitions[definition.fault_id] = definition

    def inject(
        self,
        fault_id: str,
        target_component: str,
        severity: float,
        tick: int,
        sim_time_s: float,
        duration_ticks: int | None = None,
        actor: str | None = None,
    ) -> FaultEvent:
        """Inject a fault. Returns audit event."""
        if fault_id not in self.definitions:
            raise ValueError(f"Unknown fault ID: {fault_id}")

        definition = self.definitions[fault_id]
        severity = max(definition.severity_min, min(definition.severity_max, severity))

        fault = Fault(definition, severity, tick, duration_ticks)
        fault._active = True
        self._active_faults[fault_id] = fault

        event = FaultEvent(
            event_id=f"evt_{self._event_counter}",
            tick=tick,
            sim_time_s=sim_time_s,
            fault_id=fault_id,
            action="inject",
            severity=severity,
            actor=actor,
        )
        self._event_counter += 1
        self._event_history.append(event)
        return event

    def remove(self, fault_id: str, tick: int, sim_time_s: float, actor: str | None = None) -> FaultEvent | None:
        """Remove an active fault. Returns audit event or None if not active."""
        if fault_id not in self._active_faults:
            return None

        fault = self._active_faults.pop(fault_id)
        fault.remove()

        event = FaultEvent(
            event_id=f"evt_{self._event_counter}",
            tick=tick,
            sim_time_s=sim_time_s,
            fault_id=fault_id,
            action="remove",
            severity=fault.severity,
            actor=actor,
        )
        self._event_counter += 1
        self._event_history.append(event)
        return event

    def modify(self, fault_id: str, severity: float, tick: int, sim_time_s: float, actor: str | None = None) -> FaultEvent | None:
        """Modify severity of an active fault."""
        if fault_id not in self._active_faults:
            return None

        fault = self._active_faults[fault_id]
        old_severity = fault.severity
        fault.severity = max(
            fault.definition.severity_min,
            min(fault.definition.severity_max, severity),
        )

        event = FaultEvent(
            event_id=f"evt_{self._event_counter}",
            tick=tick,
            sim_time_s=sim_time_s,
            fault_id=fault_id,
            action="modify",
            severity=fault.severity,
            actor=actor,
            reason=f"severity {old_severity} -> {fault.severity}",
        )
        self._event_counter += 1
        self._event_history.append(event)
        return event

    def get_effective_severity(self, fault_id: str, tick: int) -> float:
        """Get effective severity of a fault at given tick (0.0 if inactive)."""
        if fault_id not in self._active_faults:
            return 0.0
        return self._active_faults[fault_id].current_severity(tick)

    def get_active_faults(self, tick: int) -> dict[str, float]:
        """Return all active faults with their effective severities at tick."""
        result: dict[str, float] = {}
        for fid, fault in self._active_faults.items():
            sev = fault.current_severity(tick)
            if sev > 0:
                result[fid] = sev
        return result

    def get_fault_definition(self, fault_id: str) -> FaultDefinition | None:
        return self.definitions.get(fault_id)

    def is_fault_active(self, fault_id: str, tick: int) -> bool:
        if fault_id not in self._active_faults:
            return False
        return self._active_faults[fault_id].is_active(tick)

    def snapshot(self) -> dict[str, Any]:
        return {
            "active_faults": {
                fid: f.snapshot() for fid, f in self._active_faults.items()
            },
            "event_history": [
                {
                    "event_id": e.event_id,
                    "tick": e.tick,
                    "sim_time_s": e.sim_time_s,
                    "fault_id": e.fault_id,
                    "action": e.action,
                    "severity": e.severity,
                    "actor": e.actor,
                }
                for e in self._event_history
            ],
            "event_counter": self._event_counter,
        }

    def restore(self, state: dict[str, Any]) -> None:
        self._active_faults = {}
        for fid, fstate in state.get("active_faults", {}).items():
            definition = self.definitions.get(fid)
            if definition:
                fault = Fault(definition, fstate["severity"], fstate["start_tick"])
                fault._active = fstate.get("active", False)
                fault._removed = fstate.get("removed", False)
                if fstate.get("end_tick"):
                    fault.end_tick = fstate["end_tick"]
                self._active_faults[fid] = fault
        self._event_history = []
        self._event_counter = state.get("event_counter", 0)


__all__ = [
    "FaultDefinition", "FaultInjection", "FaultEvent",
    "Fault", "FaultInjectionManager",
    "FaultClass", "OnsetProfile",
]
