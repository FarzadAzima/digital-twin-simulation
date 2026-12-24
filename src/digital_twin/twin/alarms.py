"""Alarm, event and diagnostic detection (SIM-38 as amended).

Rule-based alarms with threshold, rate-of-change, duration/dead time,
hysteresis, suppression and acknowledgement state. Diagnostic rules infer
likely causes with confidence + supporting evidence — never name injected
faults (ground truth is role-gated). Alarm/diagnostic text must not leak
fault-truth to trainees/operators.

Role-gating: every rule carries `permitted_roles`; evaluation results are
tagged with the roles allowed to see them. The caller (twin API layer) must
suppress events for roles not in `permitted_roles`. Ground-truth fault
signals are visible only to engineer/instructor roles (enforced at the
negotiation/binding layer — see SIM-11A / SIM-47).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal
from enum import Enum


class AlarmState(str, Enum):
    NORMAL = "NORMAL"
    ACTIVE = "ACTIVE"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    SUPPRESSED = "SUPPRESSED"


VisibilityRole = Literal["operator", "engineer", "instructor", "maintenance", "manager"]


@dataclass
class AlarmRule:
    alarm_id: str
    name: str
    signal_id: str
    operator: Literal = "gt"  # gt | lt | eq | rate_of_change
    threshold: float | None = None
    duration_ticks: int = 0  # must persist N ticks before firing
    dead_time_ticks: int = 0  # suppress re-alert for N ticks after clear
    hysteresis: float = 0.0  # re-arm band: after clear, value must cross
                             # threshold + hysteresis (gt) / threshold - hysteresis (lt)
    permitted_roles: list[VisibilityRole] = field(
        default_factory=lambda: ["operator", "engineer", "instructor"]
    )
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
    permitted_roles: list[VisibilityRole] = field(default_factory=list)


class AlarmService:
    """Detects alarms and diagnostics from twin state.

    Ground-truth fault data is never exposed through alarm text. Diagnostics
    carry confidence + evidence only, and are role-gated.
    """

    def __init__(self):
        self._rules: dict[str, AlarmRule] = {}
        self._state: dict[str, AlarmState] = {}  # alarm_id -> current state
        self._persist_count: dict[str, int] = {}  # alarm_id -> consecutive triggered ticks
        self._dead_until: dict[str, int] = {}  # alarm_id -> tick until which suppressed
        self._previous_value: dict[str, float | None] = {}  # alarm_id -> last value (rate_of_change)
        self._armed: dict[str, bool] = {}  # alarm_id -> armed after hysteresis clear
        self._history: list[AlarmEvent] = []

    def register_rule(self, rule: AlarmRule) -> None:
        self._rules[rule.alarm_id] = rule
        self._state[rule.alarm_id] = AlarmState.NORMAL
        self._armed[rule.alarm_id] = True

    def evaluate(
        self,
        alarm_id: str,
        tick: int,
        sim_time_ns: int,
        value: float | None,
        viewer_role: VisibilityRole = "operator",
    ) -> AlarmEvent | None:
        """Evaluate the rule at this tick.

        Returns None if the viewer role is not permitted to see this alarm
        (role-gating for ground-truth protection).
        """
        rule = self._rules.get(alarm_id)
        if rule is None or not rule.enabled:
            return None

        # Role-gating: viewer must be permitted to see this alarm
        if viewer_role not in rule.permitted_roles:
            return None

        # Dead time suppression
        if tick < self._dead_until.get(alarm_id, 0):
            return None

        current = self._state[alarm_id]
        event: AlarmEvent | None = None

        if value is None:
            # No data — don't fire, keep current
            return None

        triggered = self._evaluate_trigger(rule, alarm_id, value)

        # Hysteresis / dead-band logic:
        # - armed=True : normal triggering applies (value > threshold)
        # - armed=False: alarm just cleared or just activated; re-trigger
        #   requires crossing threshold + hysteresis (gt) / threshold - hysteresis (lt)
        # This creates a dead band that prevents chattering around the threshold.
        if triggered and self._armed.get(alarm_id, True):
            # Normal trigger path
            self._persist_count[alarm_id] = self._persist_count.get(alarm_id, 0) + 1
            if self._persist_count[alarm_id] >= max(1, rule.duration_ticks):
                if current != AlarmState.ACTIVE:
                    self._state[alarm_id] = AlarmState.ACTIVE
                    self._armed[alarm_id] = False  # disarmed until clear + re-arm
                    self._dead_until[alarm_id] = tick + rule.dead_time_ticks
                    event = AlarmEvent(
                        alarm_id=alarm_id, tick=tick, sim_time_ns=sim_time_ns,
                        state=AlarmState.ACTIVE, value=value, threshold=rule.threshold,
                        message=f"{rule.name}: {rule.signal_id} {rule.operator} {rule.threshold}",
                        permitted_roles=list(rule.permitted_roles),
                    )
                    self._history.append(event)
        elif triggered and not self._armed.get(alarm_id, True):
            # Re-trigger path: must cross threshold + hysteresis (dead band)
            if self._crosses_rearm_threshold(rule, value):
                self._state[alarm_id] = AlarmState.ACTIVE
                self._armed[alarm_id] = False
                self._dead_until[alarm_id] = tick + rule.dead_time_ticks
                event = AlarmEvent(
                    alarm_id=alarm_id, tick=tick, sim_time_ns=sim_time_ns,
                    state=AlarmState.ACTIVE, value=value, threshold=rule.threshold,
                    message=f"{rule.name}: {rule.signal_id} {rule.operator} {rule.threshold}",
                    permitted_roles=list(rule.permitted_roles),
                )
                self._history.append(event)
        else:
            # Not triggered: check for clear (hysteresis in the opposite direction)
            self._persist_count[alarm_id] = 0
            if current == AlarmState.ACTIVE:
                if self._check_hysteresis_clear(rule, value):
                    self._state[alarm_id] = AlarmState.NORMAL
                    self._armed[alarm_id] = False  # stay disarmed; need re-arm threshold
                    event = AlarmEvent(
                        alarm_id=alarm_id, tick=tick, sim_time_ns=sim_time_ns,
                        state=AlarmState.NORMAL, value=value, threshold=rule.threshold,
                        message=f"{rule.name}: cleared",
                        permitted_roles=list(rule.permitted_roles),
                    )
                    self._history.append(event)

        # Store previous value for rate_of_change
        self._previous_value[alarm_id] = value
        return event

    def _evaluate_trigger(self, rule: AlarmRule, alarm_id: str, value: float) -> bool:
        if rule.operator == "gt" and rule.threshold is not None:
            return value > rule.threshold
        if rule.operator == "lt" and rule.threshold is not None:
            return value < rule.threshold
        if rule.operator == "eq" and rule.threshold is not None:
            return abs(value - rule.threshold) < 1e-9
        if rule.operator == "rate_of_change" and rule.threshold is not None:
            prev = self._previous_value.get(alarm_id)
            if prev is None:
                return False
            return abs(value - prev) > rule.threshold
        return False

    def _check_hysteresis_clear(self, rule: AlarmRule, value: float) -> bool:
        """Return True if value has cleared the hysteresis band."""
        if rule.hysteresis <= 0:
            return True
        if rule.operator == "gt" and rule.threshold is not None:
            return value < rule.threshold - rule.hysteresis
        if rule.operator == "lt" and rule.threshold is not None:
            return value > rule.threshold + rule.hysteresis
        if rule.operator == "eq" and rule.threshold is not None:
            return abs(value - rule.threshold) > rule.hysteresis
        return True

    def _crosses_rearm_threshold(self, rule: AlarmRule, value: float) -> bool:
        """After clearing, value must cross threshold + hysteresis to re-trigger."""
        if rule.hysteresis <= 0:
            return True
        if rule.operator == "gt" and rule.threshold is not None:
            return value > rule.threshold + rule.hysteresis
        if rule.operator == "lt" and rule.threshold is not None:
            return value < rule.threshold - rule.hysteresis
        if rule.operator == "eq" and rule.threshold is not None:
            return abs(value - rule.threshold) > rule.hysteresis
        return True

    def acknowledge(self, alarm_id: str, viewer_role: VisibilityRole = "operator") -> None:
        rule = self._rules.get(alarm_id)
        if rule is None or viewer_role not in rule.permitted_roles:
            return
        if self._state.get(alarm_id) == AlarmState.ACTIVE:
            self._state[alarm_id] = AlarmState.ACKNOWLEDGED

    def diagnostic(
        self,
        alarm_id: str,
        tick: int,
        sim_time_ns: int,
        supporting_signals: dict[str, float],
        confidence: str,
        viewer_role: VisibilityRole = "operator",
        permitted_roles: list[VisibilityRole] | None = None,
    ) -> AlarmEvent | None:
        """Create a diagnostic event — infers cause with confidence + evidence,
        NEVER names the injected fault directly.

        Returns None if viewer_role not permitted.
        """
        roles = permitted_roles or ["engineer", "instructor"]
        if viewer_role not in roles:
            return None
        return AlarmEvent(
            alarm_id=alarm_id, tick=tick, sim_time_ns=sim_time_ns,
            state=AlarmState.ACTIVE, message=f"Diagnostic: {alarm_id} (confidence: {confidence})",
            confidence=confidence,
            evidence=list(supporting_signals.keys()),
            permitted_roles=list(roles),
        )

    def history(self) -> list[AlarmEvent]:
        return list(self._history)


__all__ = [
    "AlarmService", "AlarmRule", "AlarmEvent", "AlarmState", "VisibilityRole",
]
