"""Role-based access and view projection (SIM-47).

Server-side allowlist projection per signal class × role × run. Fields are
**absent** (not hidden/disabled) for unauthorized roles. Per-session
entitlements are rechecked on every command / fault / export — nothing is
cached across the session boundary.

Role projections: operator, engineer, instructor, maintenance, manager.

Ground truth (true-state, fault-truth) is visible only to the engineer and
instructor roles (GR-4). UI hiding alone is insufficient: unauthorized
fields are removed from the payload entirely.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal[
    "operator", "engineer", "instructor", "maintenance", "manager",
]

SignalClass = Literal[
    "observed", "true_state", "fault_truth", "command", "kpi", "alarm", "event",
]

# Signal classes that constitute ground truth — engineer / instructor only.
GROUND_TRUTH_CLASSES = frozenset({"true_state", "fault_truth"})

# Roles permitted to issue commands.
COMMAND_ROLES = frozenset({"operator", "engineer", "instructor", "maintenance"})

# Roles permitted to inject faults.
FAULT_ROLES = frozenset({"instructor"})

# Roles permitted to export data.
EXPORT_ROLES = frozenset(
    {"operator", "engineer", "instructor", "maintenance", "manager"}
)

# Default role -> signal classes allowed. Fields outside these classes are
# absent for the role (not hidden/disabled).
DEFAULT_ROLE_CLASSES: dict[Role, frozenset[SignalClass]] = {
    "operator": frozenset(
        {"observed", "command", "kpi", "alarm", "event"}
    ),
    "engineer": frozenset(
        {"observed", "true_state", "fault_truth", "command", "kpi", "alarm", "event"}
    ),
    "instructor": frozenset(
        {"observed", "true_state", "fault_truth", "command", "kpi", "alarm", "event"}
    ),
    "maintenance": frozenset(
        {"observed", "command", "kpi", "alarm", "event"}
    ),
    "manager": frozenset(
        {"observed", "kpi", "alarm", "event"}
    ),
}

# Fields allowed within each signal class. A field not listed here is
# dropped from the projection (absent, never null/hidden).
DEFAULT_FIELD_ALLOWLIST: dict[SignalClass, frozenset[str]] = {
    "observed": frozenset(
        {"signal_class", "signal_id", "asset_id", "value", "unit",
         "quality", "tick", "sim_time_ns", "seq"}
    ),
    "true_state": frozenset(
        {"signal_class", "signal_id", "asset_id", "true_value", "unit",
         "tick", "sim_time_ns", "seq"}
    ),
    "fault_truth": frozenset(
        {"signal_class", "fault_id", "asset_id", "fault_name", "severity",
         "active", "injected_at_tick", "injected_at_sim_time_ns"}
    ),
    "command": frozenset(
        {"signal_class", "command_id", "command_def_id",
         "target_component_ref", "value", "unit", "status",
         "effective_tick", "applied_tick", "reason", "actor"}
    ),
    "kpi": frozenset(
        {"signal_class", "kpi_id", "name", "value", "unit", "quality",
         "tick", "sim_time_ns", "formula_version"}
    ),
    "alarm": frozenset(
        {"signal_class", "alarm_id", "name", "tick", "sim_time_ns", "state",
         "value", "threshold", "message", "confidence", "evidence"}
    ),
    "event": frozenset(
        {"signal_class", "event_id", "tick", "sim_time_ns", "event_type",
         "payload", "message"}
    ),
}


@dataclass
class ProjectionPolicy:
    """Allowlist projection policy.

    ``run_overrides`` lets a run restrict a role's visible signal classes.
    Every accessor rechecks the policy — there is no caching, so
    entitlements are re-evaluated on each command / fault / export.
    """

    role_classes: dict[Role, frozenset[SignalClass]] = field(
        default_factory=lambda: dict(DEFAULT_ROLE_CLASSES)
    )
    field_allowlist: dict[SignalClass, frozenset[str]] = field(
        default_factory=lambda: dict(DEFAULT_FIELD_ALLOWLIST)
    )
    run_overrides: dict[str, dict[Role, frozenset[SignalClass]]] = field(
        default_factory=dict
    )  # run_id -> role -> classes

    def classes_for(self, role: Role, run_id: str) -> frozenset[SignalClass]:
        """Signal classes visible to *role* in *run_id* (rechecked each call)."""
        override = self.run_overrides.get(run_id)
        if override is not None:
            roles_classes = override.get(role)
            if roles_classes is not None:
                return roles_classes
        return self.role_classes.get(role, frozenset())

    def fields_for(self, signal_class: SignalClass) -> frozenset[str]:
        return self.field_allowlist.get(signal_class, frozenset())

    def allow_command(self, role: Role, run_id: str) -> bool:
        return role in COMMAND_ROLES

    def allow_fault(self, role: Role, run_id: str) -> bool:
        return role in FAULT_ROLES

    def allow_export(self, role: Role, run_id: str) -> bool:
        return role in EXPORT_ROLES

    def can_see_ground_truth(self, role: Role, run_id: str) -> bool:
        return bool(GROUND_TRUTH_CLASSES & self.classes_for(role, run_id))


class ProjectionEngine:
    """Applies server-side allowlist projection to payloads.

    Unauthorized signal classes are dropped entirely; unauthorized fields
    within an authorized class are removed (absent, not hidden/disabled).
    """

    def __init__(self, policy: ProjectionPolicy | None = None) -> None:
        self._policy = policy or ProjectionPolicy()

    @property
    def policy(self) -> ProjectionPolicy:
        return self._policy

    # ---- projection --------------------------------------------------

    def project_signal(
        self, signal: dict[str, Any], role: Role, run_id: str
    ) -> dict[str, Any] | None:
        """Project one signal dict.

        Returns ``None`` when the signal's class is not visible to the role
        (the whole signal is absent). Otherwise returns a dict containing
        only the allowed fields for that class.
        """
        signal_class = signal.get("signal_class", "observed")
        if signal_class not in self._policy.classes_for(role, run_id):
            return None
        allowed_fields = self._policy.fields_for(signal_class)
        return {k: v for k, v in signal.items() if k in allowed_fields}

    def project_signals(
        self, signals: list[dict[str, Any]], role: Role, run_id: str
    ) -> list[dict[str, Any]]:
        """Project a list of signals, dropping unauthorized ones entirely."""
        out: list[dict[str, Any]] = []
        for sig in signals:
            projected = self.project_signal(sig, role, run_id)
            if projected is not None:
                out.append(projected)
        return out

    def project_payload(
        self, payload: dict[str, Any], role: Role, run_id: str
    ) -> dict[str, Any]:
        """Project a nested payload.

        Any list of dicts is treated as a signal list and projected.
        Other values pass through unchanged. Unauthorized fields are absent.
        """
        out: dict[str, Any] = {}
        for key, value in payload.items():
            if (
                isinstance(value, list)
                and all(isinstance(item, dict) for item in value)
            ):
                out[key] = self.project_signals(value, role, run_id)
            else:
                out[key] = value
        return out

    # ---- entitlement rechecks (called on every command / fault / export) -

    def authorize_command(self, role: Role, run_id: str) -> bool:
        """Whether *role* may issue commands in *run_id*. Rechecked each call."""
        return self._policy.allow_command(role, run_id)

    def authorize_fault(self, role: Role, run_id: str) -> bool:
        """Whether *role* may inject faults in *run_id*. Rechecked each call."""
        return self._policy.allow_fault(role, run_id)

    def authorize_export(self, role: Role, run_id: str) -> bool:
        """Whether *role* may export data in *run_id*. Rechecked each call."""
        return self._policy.allow_export(role, run_id)

    def can_see_ground_truth(self, role: Role, run_id: str) -> bool:
        """Whether *role* may see true-state / fault-truth in *run_id*."""
        return self._policy.can_see_ground_truth(role, run_id)


__all__ = [
    "Role",
    "SignalClass",
    "GROUND_TRUTH_CLASSES",
    "COMMAND_ROLES",
    "FAULT_ROLES",
    "EXPORT_ROLES",
    "DEFAULT_ROLE_CLASSES",
    "DEFAULT_FIELD_ALLOWLIST",
    "ProjectionPolicy",
    "ProjectionEngine",
]
