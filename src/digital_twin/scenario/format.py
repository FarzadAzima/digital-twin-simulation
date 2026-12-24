"""Declarative scenario format (SIM-39 as amended).

Scenarios are data, never code — no expression evaluation, no credentials,
no absolute paths. A scenario declares requested signals/rates/fidelity class
and is validated field-level pre-run via the negotiation handshake.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass
class DisturbanceProfile:
    input_id: str
    profile_type: Literal = "time_series"  # time_series | step | ramp | sine | hydrograph
    values: list[float] = field(default_factory=list)
    times_s: list[float] = field(default_factory=list)
    seed: int | None = None
    stochastic_model: str | None = None  # e.g. Kaimal/Mann + IEC class


@dataclass
class ScheduledEvent:
    event_id: str
    trigger_tick: int
    action: Literal = "set_parameter"  # set_parameter | inject_fault | change_disturbance
    target: str = ""
    value: Any = None


@dataclass
class FaultSchedule:
    fault_id: str
    start_tick: int
    severity: float
    duration_ticks: int | None = None
    ramp_ticks: int | None = None


@dataclass
class Scenario:
    scenario_id: str
    template_ref: str  # template + version
    template_version: str
    duration_s: float
    tick_duration_s: float
    seed: int
    fidelity_class: Literal["L0", "L1", "L2", "L3"] = "L1"
    parameters: dict[str, Any] = field(default_factory=dict)
    initial_conditions: dict[str, Any] = field(default_factory=dict)
    disturbances: list[DisturbanceProfile] = field(default_factory=list)
    scheduled_events: list[ScheduledEvent] = field(default_factory=list)
    fault_schedule: list[FaultSchedule] = field(default_factory=list)
    requested_signals: dict[str, float] = field(default_factory=dict)  # signal_id -> rate_hz
    requested_commands: list[str] = field(default_factory=list)
    expected_outputs: dict[str, Any] = field(default_factory=dict)  # golden values for tests

    def validate(self) -> list[str]:
        """Field-level validation — returns list of errors, empty = valid."""
        errors: list[str] = []
        if not self.scenario_id:
            errors.append("scenario_id required")
        if not self.template_ref:
            errors.append("template_ref required")
        if self.duration_s <= 0:
            errors.append("duration_s must be > 0")
        if self.tick_duration_s <= 0:
            errors.append("tick_duration_s must be > 0")
        if self.seed < 0:
            errors.append("seed must be >= 0")
        # No credentials or absolute paths (SIM-39 amendment)
        import re
        for key, val in self.parameters.items():
            if isinstance(val, str):
                if re.search(r"(password|secret|token|api_key)", key, re.I):
                    errors.append(f"parameter '{key}' appears to be a credential")
                if val.startswith("/") or "://" in val:
                    errors.append(f"parameter '{key}' contains absolute path or URL")
        return errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "template_ref": self.template_ref,
            "template_version": self.template_version,
            "duration_s": self.duration_s,
            "tick_duration_s": self.tick_duration_s,
            "seed": self.seed,
            "fidelity_class": self.fidelity_class,
            "parameters": self.parameters,
            "initial_conditions": self.initial_conditions,
            "disturbances": [
                {"input_id": d.input_id, "profile_type": d.profile_type,
                 "seed": d.seed, "stochastic_model": d.stochastic_model}
                for d in self.disturbances
            ],
            "scheduled_events": [
                {"event_id": e.event_id, "trigger_tick": e.trigger_tick,
                 "action": e.action, "target": e.target}
                for e in self.scheduled_events
            ],
            "fault_schedule": [
                {"fault_id": f.fault_id, "start_tick": f.start_tick,
                 "severity": f.severity} for f in self.fault_schedule
            ],
            "requested_signals": self.requested_signals,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Scenario":
        return cls(
            scenario_id=data["scenario_id"],
            template_ref=data["template_ref"],
            template_version=data["template_version"],
            duration_s=data["duration_s"],
            tick_duration_s=data["tick_duration_s"],
            seed=data["seed"],
            fidelity_class=data.get("fidelity_class", "L1"),
            parameters=data.get("parameters", {}),
            initial_conditions=data.get("initial_conditions", {}),
            requested_signals=data.get("requested_signals", {}),
        )


__all__ = [
    "Scenario", "DisturbanceProfile", "ScheduledEvent", "FaultSchedule",
]
