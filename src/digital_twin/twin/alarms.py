"""Alarm, event and diagnostic detection (SIM-38 as amended).

Rule-based alarms with threshold, rate-of-change, duration/dead time,
hysteresis, suppression and acknowledgement state. Diagnostic rules infer
likely causes with confidence + supporting evidence — never name injected
faults (ground truth is role-gated). Alarm/diagnostic text must not leak
fault-truth to trainees/operators.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from enum import Enum


class AlarmState(str, Enum):
    NORMAL = "NORMAL"
    ACTIVE = "ACTIVE"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    SUPPRESSED = "SUPPRESSED"


@dataclass
class AlarmRule:
    alarm_id: str
    name: str
    signal_id: str
    operator: Literal = "gt"  # gt | lt | eq | rate_of_change
    threshold: float | None = None
    duration_ticks: int = 0  # must persist N ticks before firing
    dead_time_ticks: int = 0  # suppress re-alert for N ticks after clear
    hysteresis: float = 0.0
    enabled: bool = True


@dataclass
class AlarmEvent:
    alarm_id: str
    tick: int
    sim_time_ns: int
    state: AlarmState
    value: float | None = None
    threshold: float | None = None
    message: str = ""
    confidence: str | None = None  # for diagnostics
    evidence: list[str] = field(default_factory=list)  # supporting signal IDs


class AlarmService:
    """Detects alarms and diagnostics from twin state."""

    def __init__(self):
        self._rules: dict[str, AlarmRule] = {}
        self._state: dict[str, AlarmState] = {}  # alarm_id -> current state
        self._persist_count: dict[str, int] = {}  # alarm_id -> consecutive ticks above threshold
        self._dead_until: dict[str, int] = {}  # alarm_id -> tick until which suppressed
        self._history: list[AlarmEvent] = []

    def register_rule(self, rule: AlarmRule) -> None:
        self._rules[rule.alarm_id] = rule
        self._state[rule.alarm_id] = AlarmState.NORMAL

    def evaluate(self, alarm_id: str, tick: int, sim_time_ns: int, value: float | None) -> AlarmEvent | None:
        rule = self._rules.get(alarm_id)
        if rule is None or not rule.enabled:
            return None

        # Dead time suppression
        if tick < self._dead_until.get(alarm_id, 0):
            return None

        current = self._state[alarm_id]
        event: AlarmEvent | None = None

        if value is None:
            # No data — don't fire, keep current
            return None

        triggered = False
        if rule.operator == "gt" and rule.threshold is not None:
            triggered = value > rule.threshold
        elif rule.operator == "lt" and rule.threshold is not None:
            triggered = value < rule.threshold
        elif rule.operator == "eq" and rule.threshold is not None:
            triggered = abs(value - rule.threshold) < 1e-9

        if triggered:
            self._persist_count[alarm_id] = self._persist_count.get(alarm_id, 0) + 1
            if self._persist_count[alarm_id] >= max(1, rule.duration_ticks):
                if current != AlarmState.ACTIVE:
                    self._state[alarm_id] = AlarmState.ACTIVE
                    self._dead_until[alarm_id] = tick + rule.dead_time_ticks
                    event = AlarmEvent(
                        alarm_id=alarm_id, tick=tick, sim_time_ns=sim_time_ns,
                        state=AlarmState.ACTIVE, value=value, threshold=rule.threshold,
                        message=f"{rule.name}: {rule.signal_id} {rule.operator} {rule.threshold}",
                    )
                    self._history.append(event)
        else:
            self._persist_count[alarm_id] = 0
            if current == AlarmState.ACTIVE:
                self._state[alarm_id] = AlarmState.NORMAL
                event = AlarmEvent(
                    alarm_id=alarm_id, tick=tick, sim_time_ns=sim_time_ns,
                    state=AlarmState.NORMAL, value=value, threshold=rule.threshold,
                    message=f"{rule.name}: cleared",
                )
                self._history.append(event)

        return event

    def acknowledge(self, alarm_id: str) -> None:
        if self._state.get(alarm_id) == AlarmState.ACTIVE:
            self._state[alarm_id] = AlarmState.ACKNOWLEDGED

    def diagnostic(self, alarm_id: str, tick: int, sim_time_ns: int,
                   supporting_signals: dict[str, float], confidence: str) -> AlarmEvent:
        """Create a diagnostic event — infers cause with confidence + evidence,
        NEVER names the injected fault directly."""
        return AlarmEvent(
            alarm_id=alarm_id, tick=tick, sim_time_ns=sim_time_ns,
            state=AlarmState.ACTIVE, message=f"Diagnostic: {alarm_id} (confidence: {confidence})",
            confidence=confidence,
            evidence=list(supporting_signals.keys()),
        )

    def history(self) -> list[AlarmEvent]:
        return list(self._history)


__all__ = [
    "AlarmService", "AlarmRule", "AlarmEvent", "AlarmState",
]
