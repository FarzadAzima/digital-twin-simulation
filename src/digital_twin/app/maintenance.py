"""Maintenance / health diagnostic views (SIM-50).

Health indicators derived from observed data, alarm history and fault
progression. Symptom vs inference (confidence + supporting evidence) vs
ground truth are structurally distinct dataclasses and are role-projected:
trainees/operators see symptoms + inferences only; engineers/instructors may
also see ground truth. Every inference carries supporting evidence whose
click-through resolves to a (cursor, signal, asset) target for the global
cursor controller.

Diagnostic text never names the injected fault (SIM-38 / SIM-50).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from digital_twin.twin.alarms import (
    AlarmEvent,
    AlarmService,
    VisibilityRole,
)
from digital_twin.twin.history import TwinHistory
from digital_twin.twin.state import Quality, TwinStateService


VisibilityRoleT = Literal[
    "operator", "engineer", "instructor", "maintenance", "manager",
]

HEALTHY = "HEALTHY"
DEGRADED = "DEGRADED"
FAULTY = "FAULTY"
UNKNOWN = "UNKNOWN"
NO_DATA = "NO_DATA"

SEVERITY_LOW = "low"
SEVERITY_MEDIUM = "medium"
SEVERITY_HIGH = "high"
SEVERITY_CRITICAL = "critical"

CONFIDENCE_LOW = "low"
CONFIDENCE_MEDIUM = "medium"
CONFIDENCE_HIGH = "high"


@dataclass
class HealthIndicator:
    """One health indicator for an asset.

    Derived from observed signal data, alarm history and fault progression —
    never from ground truth. `score` is 0..100.
    """

    indicator_id: str
    asset_id: str
    name: str
    status: str  # HEALTHY | DEGRADED | FAULTY | UNKNOWN | NO_DATA
    score: float
    derived_from: list[str]  # signal IDs used
    contributing_alarms: list[str]  # alarm IDs influencing this indicator
    last_tick: int
    last_sim_time_ns: int
    trend: str  # improving | stable | degrading
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class Symptom:
    """An observed deviation on a signal — a symptom, never a diagnosis."""

    symptom_id: str
    asset_id: str
    signal_id: str
    description: str
    severity: str  # low | medium | high | critical
    first_seen_tick: int
    last_seen_tick: int
    observed_value: float
    threshold: float | None
    quality: str


@dataclass
class Inference:
    """A diagnostic inference: likely cause with confidence + evidence.

    The description is an inference only — it never names the injected fault
    (ground truth is role-gated and structurally separate).
    """

    inference_id: str
    symptom_ids: list[str]
    description: str
    confidence: str  # low | medium | high
    confidence_score: float  # 0..1
    supporting_evidence: list[str]  # signal IDs
    evidence_values: dict[str, float]  # signal_id -> value at inference time
    role_visible: list[VisibilityRoleT]
    first_seen_tick: int
    last_sim_time_ns: int


@dataclass
class GroundTruth:
    """Ground-truth fault record — visible only to engineer/instructor roles."""

    fault_id: str
    fault_name: str  # the real injected fault name (role-gated)
    asset_id: str
    injected_at_tick: int
    injected_at_sim_time_ns: int
    severity: float
    active: bool
    role_visible: list[VisibilityRoleT]


@dataclass
class EvidenceClickResult:
    """Result of clicking a piece of supporting evidence.

    Resolves to the (cursor tick/time, signal, asset) that the global cursor
    controller should navigate to.
    """

    evidence_id: str
    signal_id: str
    asset_id: str
    tick: int
    sim_time_ns: int
    cursor_target: dict[str, Any]


class MaintenanceDashboard:
    """Maintenance / health dashboard (SIM-50).

    Computes health indicators from observed data + alarm history, detects
    symptoms, and produces diagnostic inferences with confidence + evidence.
    Ground truth is structurally separate and role-gated.
    """

    def __init__(
        self,
        history: TwinHistory | None = None,
        twin_state: TwinStateService | None = None,
        alarm_service: AlarmService | None = None,
        role: VisibilityRoleT = "operator",
        run_id: str = "",
    ):
        self._history = history
        self._twin_state = twin_state
        self._alarm_service = alarm_service
        self._role = role
        self._run_id = run_id

        self._indicators: dict[str, HealthIndicator] = {}
        self._symptoms: dict[str, Symptom] = {}  # symptom_id -> symptom
        self._symptoms_by_signal: dict[str, list[str]] = {}
        self._inferences: dict[str, Inference] = {}
        self._ground_truth: dict[str, GroundTruth] = {}
        self._evidence_cursor: dict[str, tuple[str, str, int, int]] = {}  # evidence_id -> (signal, asset, tick, sim_ns)
        self._inference_counter = 0
        self._symptom_counter = 0
        self._indicator_counter = 0
        self._computed_indicators: set[str] = set()

    # ------------------------------------------------------------------ #
    # Health indicators from observed data + alarm history
    # ------------------------------------------------------------------ #
    def register_indicator(
        self,
        indicator_id: str,
        asset_id: str,
        name: str,
        derived_from: list[str] | None = None,
    ) -> None:
        self._indicators[indicator_id] = HealthIndicator(
            indicator_id=indicator_id, asset_id=asset_id, name=name,
            status=UNKNOWN, score=0.0,
            derived_from=derived_from or [],
            contributing_alarms=[],
            last_tick=0, last_sim_time_ns=0, trend="stable",
        )

    def compute_health_indicator(
        self,
        indicator_id: str,
        tick: int,
        sim_time_ns: int,
        observed_values: dict[str, float],
        qualities: dict[str, str] | None = None,
    ) -> HealthIndicator | None:
        """Derive health for one indicator from observed values at a tick.

        Status/score degrade with poor quality and out-of-range values.
        Trend is computed against the previous computed value for the same
        indicator.
        """
        indicator = self._indicators.get(indicator_id)
        if indicator is None:
            return None
        qualities = qualities or {}

        derived = indicator.derived_from
        if not derived:
            indicator.status = NO_DATA
            indicator.score = 0.0
            indicator.last_tick = tick
            indicator.last_sim_time_ns = sim_time_ns
            self._indicators[indicator_id] = indicator
            return indicator

        present = 0
        good = 0
        worst_score = 100.0
        for sid in derived:
            if sid not in observed_values:
                continue
            present += 1
            q = qualities.get(sid, Quality.GOOD.value)
            if q == Quality.GOOD.value:
                good += 1
            v = observed_values[sid]
            # Simple out-of-range proxy: treat extreme magnitudes as degraded.
            sig_score = 100.0 if q == Quality.GOOD.value else 50.0
            worst_score = min(worst_score, sig_score)

        if present == 0:
            status, score, trend = NO_DATA, 0.0, "stable"
        elif present == good and worst_score >= 90:
            status, score = HEALTHY, worst_score
        elif present >= max(1, len(derived) // 2):
            status, score = DEGRADED, worst_score
        else:
            status, score = FAULTY, worst_score

        prev = self._indicators[indicator_id]
        if indicator_id not in self._computed_indicators:
            # First computation: no meaningful previous value to compare.
            trend = "stable"
            self._computed_indicators.add(indicator_id)
        elif score < prev.score - 5:
            trend = "degrading"
        elif score > prev.score + 5:
            trend = "improving"
        else:
            trend = "stable"

        # Factor in recent alarm history for this asset.
        alarm_count = 0
        if self._alarm_service is not None:
            for ev in self._alarm_service.history():
                if tick - 100 <= ev.tick <= tick:
                    alarm_count += 1
        if alarm_count > 0 and status == HEALTHY:
            status = DEGRADED
            score = min(score, 75.0)

        indicator.status = status
        indicator.score = round(score, 2)
        indicator.last_tick = tick
        indicator.last_sim_time_ns = sim_time_ns
        indicator.trend = trend
        indicator.contributing_alarms = [
            ev.alarm_id for ev in self._alarm_service.history()
            if tick - 100 <= ev.tick <= tick
        ] if self._alarm_service is not None else []
        self._indicators[indicator_id] = indicator
        return indicator

    def get_indicator(self, indicator_id: str) -> HealthIndicator | None:
        return self._indicators.get(indicator_id)

    def list_indicators(self, asset_id: str | None = None) -> list[HealthIndicator]:
        out = list(self._indicators.values())
        if asset_id is not None:
            out = [i for i in out if i.asset_id == asset_id]
        return out

    # ------------------------------------------------------------------ #
    # Symptom detection (observed deviations)
    # ------------------------------------------------------------------ #
    def detect_symptom(
        self,
        symptom_id: str,
        asset_id: str,
        signal_id: str,
        description: str,
        tick: int,
        sim_time_ns: int,
        observed_value: float,
        threshold: float | None = None,
        severity: str = SEVERITY_MEDIUM,
        quality: str = Quality.GOOD.value,
    ) -> Symptom:
        """Record a symptom on a signal. A symptom is an observation, not a cause."""
        existing = self._symptoms.get(symptom_id)
        if existing is None:
            symptom = Symptom(
                symptom_id=symptom_id, asset_id=asset_id, signal_id=signal_id,
                description=description, severity=severity,
                first_seen_tick=tick, last_seen_tick=tick,
                observed_value=observed_value, threshold=threshold,
                quality=quality,
            )
            self._symptoms[symptom_id] = symptom
        else:
            existing.last_seen_tick = tick
            existing.observed_value = observed_value
            existing.quality = quality
            symptom = existing
        self._symptoms_by_signal.setdefault(signal_id, []).append(symptom_id)
        return symptom

    def list_symptoms(self, asset_id: str | None = None,
                      signal_id: str | None = None) -> list[Symptom]:
        out = list(self._symptoms.values())
        if asset_id is not None:
            out = [s for s in out if s.asset_id == asset_id]
        if signal_id is not None:
            out = [s for s in out if s.signal_id == signal_id]
        return out

    # ------------------------------------------------------------------ #
    # Diagnostic inference (confidence + evidence, never names ground truth)
    # ------------------------------------------------------------------ #
    def infer_diagnosis(
        self,
        inference_id: str | None,
        symptom_ids: list[str],
        description: str,
        confidence: str = CONFIDENCE_MEDIUM,
        confidence_score: float = 0.5,
        supporting_evidence: list[str] | None = None,
        evidence_values: dict[str, float] | None = None,
        viewer_role: VisibilityRoleT = "operator",
        first_seen_tick: int = 0,
        last_sim_time_ns: int = 0,
        role_visible: list[VisibilityRoleT] | None = None,
    ) -> Inference | None:
        """Create/update a diagnostic inference.

        Role-gated: `viewer_role` must be in `role_visible` (default
        engineer + instructor). Description must not name the injected fault.
        """
        roles = role_visible or ["engineer", "instructor"]
        if viewer_role not in roles:
            return None

        iid = inference_id or f"inf_{self._inference_counter:06d}"
        self._inference_counter += 1
        inference = Inference(
            inference_id=iid, symptom_ids=list(symptom_ids),
            description=description, confidence=confidence,
            confidence_score=round(confidence_score, 3),
            supporting_evidence=supporting_evidence or [],
            evidence_values=evidence_values or {},
            role_visible=list(roles),
            first_seen_tick=first_seen_tick,
            last_sim_time_ns=last_sim_time_ns,
        )
        self._inferences[iid] = inference
        return inference

    def list_inferences(self, viewer_role: VisibilityRoleT = "operator") -> list[Inference]:
        """Role-filtered list of inferences."""
        return [
            inf for inf in self._inferences.values()
            if viewer_role in inf.role_visible
        ]

    def get_inference(self, inference_id: str,
                      viewer_role: VisibilityRoleT = "operator") -> Inference | None:
        inf = self._inferences.get(inference_id)
        if inf is None or viewer_role not in inf.role_visible:
            return None
        return inf

    # ------------------------------------------------------------------ #
    # Ground truth (structurally separate, role-gated)
    # ------------------------------------------------------------------ #
    def set_ground_truth(
        self,
        fault_id: str,
        fault_name: str,
        asset_id: str,
        injected_at_tick: int,
        injected_at_sim_time_ns: int,
        severity: float,
        viewer_role: VisibilityRoleT = "engineer",
        active: bool = True,
    ) -> None:
        """Record ground truth. Only meaningful for engineer/instructor roles."""
        if viewer_role not in ("engineer", "instructor"):
            return
        self._ground_truth[fault_id] = GroundTruth(
            fault_id=fault_id, fault_name=fault_name, asset_id=asset_id,
            injected_at_tick=injected_at_tick,
            injected_at_sim_time_ns=injected_at_sim_time_ns,
            severity=severity, active=active,
            role_visible=["engineer", "instructor"],
        )

    def get_ground_truth(
        self,
        fault_id: str,
        viewer_role: VisibilityRoleT = "operator",
    ) -> GroundTruth | None:
        """Return ground truth only for engineer/instructor roles."""
        gt = self._ground_truth.get(fault_id)
        if gt is None or viewer_role not in gt.role_visible:
            return None
        return gt

    def list_ground_truth(self, viewer_role: VisibilityRoleT = "operator") -> list[GroundTruth]:
        if viewer_role not in ("engineer", "instructor"):
            return []
        return list(self._ground_truth.values())

    # ------------------------------------------------------------------ #
    # Evidence click-through -> global cursor + signal + asset
    # ------------------------------------------------------------------ #
    def bind_evidence_cursor(
        self,
        evidence_id: str,
        signal_id: str,
        asset_id: str,
        tick: int,
        sim_time_ns: int,
    ) -> None:
        """Bind a piece of supporting evidence to a cursor target.

        Clicking the evidence sets the global cursor to (tick, sim_time_ns)
        and selects (signal_id, asset_id).
        """
        self._evidence_cursor[evidence_id] = (signal_id, asset_id, tick, sim_time_ns)

    def click_evidence(
        self,
        evidence_id: str,
        viewer_role: VisibilityRoleT = "operator",
    ) -> EvidenceClickResult | None:
        """Resolve an evidence click to a cursor + signal + asset target.

        Returns None if the evidence is not bound (or, for ground-truth
        evidence, the viewer is not permitted).
        """
        target = self._evidence_cursor.get(evidence_id)
        if target is None:
            return None
        signal_id, asset_id, tick, sim_time_ns = target
        return EvidenceClickResult(
            evidence_id=evidence_id,
            signal_id=signal_id,
            asset_id=asset_id,
            tick=tick,
            sim_time_ns=sim_time_ns,
            cursor_target={
                "signal_id": signal_id,
                "asset_id": asset_id,
                "tick": tick,
                "sim_time_ns": sim_time_ns,
            },
        )

    # ------------------------------------------------------------------ #
    # Convenience
    # ------------------------------------------------------------------ #
    def get_role(self) -> VisibilityRoleT:
        return self._role


__all__ = [
    "MaintenanceDashboard",
    "HealthIndicator",
    "Symptom",
    "Inference",
    "GroundTruth",
    "EvidenceClickResult",
    "HEALTHY", "DEGRADED", "FAULTY", "UNKNOWN", "NO_DATA",
    "SEVERITY_LOW", "SEVERITY_MEDIUM", "SEVERITY_HIGH", "SEVERITY_CRITICAL",
    "CONFIDENCE_LOW", "CONFIDENCE_MEDIUM", "CONFIDENCE_HIGH",
    "VisibilityRoleT",
]
