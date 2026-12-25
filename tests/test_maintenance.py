"""Tests for SIM-50: Maintenance / health diagnostic views.

Covers: health indicators derived from observed data + alarm history,
symptom vs inference vs ground truth structurally distinct per role,
diagnostic inference with confidence + supporting evidence, and evidence
click-through setting global cursor + signal + asset.
"""

from digital_twin.app.maintenance import (
    MaintenanceDashboard,
    HealthIndicator,
    Symptom,
    Inference,
    GroundTruth,
    EvidenceClickResult,
    HEALTHY, DEGRADED, FAULTY, UNKNOWN, NO_DATA,
    SEVERITY_LOW, SEVERITY_MEDIUM, SEVERITY_HIGH, SEVERITY_CRITICAL,
    CONFIDENCE_LOW, CONFIDENCE_MEDIUM, CONFIDENCE_HIGH,
)
from digital_twin.twin.alarms import AlarmService, AlarmRule, AlarmState
from digital_twin.twin.history import TwinHistory
from digital_twin.twin.state import TwinStateService, Quality


# ---------------------------------------------------------------------- #
# Health indicators from observed data + alarm history
# ---------------------------------------------------------------------- #
def test_register_and_compute_health_indicator_healthy():
    dash = MaintenanceDashboard(role="operator")
    dash.register_indicator("rotor.health", "asset-1", "Rotor Health",
                            derived_from=["rotor.speed", "rotor.vib"])
    ind = dash.compute_health_indicator(
        "rotor.health", tick=10, sim_time_ns=10_000_000_000,
        observed_values={"rotor.speed": 120.0, "rotor.vib": 2.0},
        qualities={"rotor.speed": Quality.GOOD.value,
                   "rotor.vib": Quality.GOOD.value},
    )
    assert ind is not None
    assert ind.status == HEALTHY
    assert ind.score == 100.0
    assert ind.last_tick == 10
    assert ind.last_sim_time_ns == 10_000_000_000


def test_compute_health_indicator_degraded_poor_quality():
    dash = MaintenanceDashboard(role="operator")
    dash.register_indicator("rotor.health", "asset-1", "Rotor Health",
                            derived_from=["rotor.speed"])
    ind = dash.compute_health_indicator(
        "rotor.health", tick=10, sim_time_ns=10_000_000_000,
        observed_values={"rotor.speed": 120.0},
        qualities={"rotor.speed": Quality.STALE.value},
    )
    assert ind.status == DEGRADED
    assert ind.score == 50.0


def test_compute_health_indicator_no_data_when_missing():
    dash = MaintenanceDashboard(role="operator")
    dash.register_indicator("rotor.health", "asset-1", "Rotor Health",
                            derived_from=["rotor.speed", "rotor.vib"])
    ind = dash.compute_health_indicator(
        "rotor.health", tick=10, sim_time_ns=10_000_000_000,
        observed_values={},
    )
    assert ind.status == NO_DATA
    assert ind.score == 0.0


def test_health_indicator_alarm_history_degrades_healthy():
    dash = MaintenanceDashboard(role="operator")
    alarm = AlarmService()
    alarm.register_rule(AlarmRule(
        alarm_id="vib.high", name="High Vibration",
        signal_id="rotor.vib", operator="gt", threshold=5.0,
        duration_ticks=1,
    ))
    alarm.evaluate("vib.high", tick=95, sim_time_ns=95_000_000_000,
                   value=6.0)  # within recent window of tick 100
    dash._alarm_service = alarm
    dash.register_indicator("rotor.health", "asset-1", "Rotor Health",
                            derived_from=["rotor.speed"])
    ind = dash.compute_health_indicator(
        "rotor.health", tick=100, sim_time_ns=100_000_000_000,
        observed_values={"rotor.speed": 120.0},
        qualities={"rotor.speed": Quality.GOOD.value},
    )
    # Healthy but recent alarm -> degraded
    assert ind.status == DEGRADED
    assert ind.score <= 75.0


def test_health_trend_degrading_improving_stable():
    dash = MaintenanceDashboard(role="operator")
    dash.register_indicator("rotor.health", "asset-1", "Rotor Health",
                            derived_from=["rotor.speed"])
    dash.compute_health_indicator(
        "rotor.health", tick=10, sim_time_ns=10_000_000_000,
        observed_values={"rotor.speed": 120.0},
        qualities={"rotor.speed": Quality.GOOD.value},
    )
    ind1 = dash.get_indicator("rotor.health")
    assert ind1.trend == "stable"
    # Drop score -> degrading
    dash.compute_health_indicator(
        "rotor.health", tick=20, sim_time_ns=20_000_000_000,
        observed_values={"rotor.speed": 120.0},
        qualities={"rotor.speed": Quality.STALE.value},
    )
    ind2 = dash.get_indicator("rotor.health")
    assert ind2.trend == "degrading"


def test_get_and_list_indicators():
    dash = MaintenanceDashboard(role="operator")
    dash.register_indicator("a", "asset-1", "A")
    dash.register_indicator("b", "asset-2", "B")
    assert dash.get_indicator("a") is not None
    assert dash.get_indicator("missing") is None
    all_inds = dash.list_indicators()
    assert len(all_inds) == 2
    asset1 = dash.list_indicators(asset_id="asset-1")
    assert len(asset1) == 1
    assert asset1[0].indicator_id == "a"


# ---------------------------------------------------------------------- #
# Symptoms
# ---------------------------------------------------------------------- #
def test_detect_symptom_is_observation_not_cause():
    dash = MaintenanceDashboard(role="operator")
    s = dash.detect_symptom(
        symptom_id="sym-1", asset_id="asset-1", signal_id="bearing.temp",
        description="Bearing temperature above normal band",
        tick=5, sim_time_ns=5_000_000_000,
        observed_value=85.0, threshold=80.0,
        severity=SEVERITY_HIGH, quality=Quality.GOOD.value,
    )
    assert s.symptom_id == "sym-1"
    assert s.severity == SEVERITY_HIGH
    assert s.observed_value == 85.0
    assert s.threshold == 80.0
    # Description never names a fault
    assert "fault" not in s.description.lower()


def test_detect_symptom_updates_existing():
    dash = MaintenanceDashboard(role="operator")
    dash.detect_symptom(
        symptom_id="sym-1", asset_id="asset-1", signal_id="bearing.temp",
        description="Temp high", tick=1, sim_time_ns=1_000_000_000,
        observed_value=81.0, severity=SEVERITY_LOW,
    )
    s2 = dash.detect_symptom(
        symptom_id="sym-1", asset_id="asset-1", signal_id="bearing.temp",
        description="Temp high", tick=5, sim_time_ns=5_000_000_000,
        observed_value=90.0, severity=SEVERITY_HIGH,
    )
    assert s2.last_seen_tick == 5
    assert s2.observed_value == 90.0
    assert s2.first_seen_tick == 1  # unchanged


def test_list_symptoms_filtered_by_asset_and_signal():
    dash = MaintenanceDashboard(role="operator")
    dash.detect_symptom("s1", "asset-1", "sig.a", "d", 1, 1_000_000_000, 1.0)
    dash.detect_symptom("s2", "asset-2", "sig.a", "d", 1, 1_000_000_000, 2.0)
    dash.detect_symptom("s3", "asset-1", "sig.b", "d", 1, 1_000_000_000, 3.0)
    assert len(dash.list_symptoms(asset_id="asset-1")) == 2
    assert len(dash.list_symptoms(signal_id="sig.a")) == 2
    assert len(dash.list_symptoms(asset_id="asset-1", signal_id="sig.a")) == 1


# ---------------------------------------------------------------------- #
# Inference: role-gated, confidence + evidence, never names ground truth
# ---------------------------------------------------------------------- #
def test_infer_diagnosis_engineer_visible():
    dash = MaintenanceDashboard(role="engineer")
    inf = dash.infer_diagnosis(
        inference_id="inf-1",
        symptom_ids=["sym-1"],
        description="Likely bearing lubrication issue based on temp trend",
        confidence=CONFIDENCE_HIGH,
        confidence_score=0.85,
        supporting_evidence=["bearing.temp", "rotor.vib"],
        evidence_values={"bearing.temp": 85.0, "rotor.vib": 6.2},
        viewer_role="engineer",
        first_seen_tick=5,
        last_sim_time_ns=5_000_000_000,
        role_visible=["engineer", "instructor"],
    )
    assert inf is not None
    assert inf.confidence == CONFIDENCE_HIGH
    assert inf.confidence_score == 0.85
    assert "bearing.temp" in inf.supporting_evidence
    # Never names the injected fault
    assert "fault" not in inf.description.lower()
    assert "injected" not in inf.description.lower()


def test_inference_role_gated_operator_cannot_see_engineer_inference():
    dash = MaintenanceDashboard(role="operator")
    inf = dash.infer_diagnosis(
        inference_id="inf-1", symptom_ids=["sym-1"],
        description="Likely cause", confidence=CONFIDENCE_MEDIUM,
        confidence_score=0.5, viewer_role="operator",
        role_visible=["engineer", "instructor"],
    )
    # Operator not in role_visible -> None
    assert inf is None


def test_list_inferences_role_filtered():
    dash = MaintenanceDashboard(role="operator")
    dash.infer_diagnosis(
        inference_id="inf-eng", symptom_ids=["s1"],
        description="eng inference", confidence=CONFIDENCE_HIGH,
        confidence_score=0.9, viewer_role="engineer",
        role_visible=["engineer", "instructor"],
    )
    dash.infer_diagnosis(
        inference_id="inf-op", symptom_ids=["s2"],
        description="op inference", confidence=CONFIDENCE_LOW,
        confidence_score=0.3, viewer_role="operator",
        role_visible=["operator", "engineer"],
    )
    # Operator sees only op-visible inference
    op_infs = dash.list_inferences(viewer_role="operator")
    assert len(op_infs) == 1
    assert op_infs[0].inference_id == "inf-op"
    eng_infs = dash.list_inferences(viewer_role="engineer")
    assert len(eng_infs) == 2


def test_get_inference_role_gated():
    dash = MaintenanceDashboard(role="operator")
    dash.infer_diagnosis(
        inference_id="inf-1", symptom_ids=["s1"],
        description="x", confidence=CONFIDENCE_HIGH,
        confidence_score=0.9, viewer_role="engineer",
        role_visible=["engineer", "instructor"],
    )
    assert dash.get_inference("inf-1", viewer_role="operator") is None
    assert dash.get_inference("inf-1", viewer_role="engineer") is not None


# ---------------------------------------------------------------------- #
# Ground truth: structurally separate, role-gated
# ---------------------------------------------------------------------- #
def test_set_and_get_ground_truth_engineer_only():
    dash = MaintenanceDashboard(role="operator")
    dash.set_ground_truth(
        fault_id="ft-1", fault_name="Bearing outer race fault",
        asset_id="asset-1", injected_at_tick=50,
        injected_at_sim_time_ns=50_000_000_000, severity=0.8,
        viewer_role="engineer",
    )
    # Operator cannot see ground truth
    assert dash.get_ground_truth("ft-1", viewer_role="operator") is None
    # Engineer can
    gt = dash.get_ground_truth("ft-1", viewer_role="engineer")
    assert gt is not None
    assert gt.fault_name == "Bearing outer race fault"
    assert gt.asset_id == "asset-1"
    assert gt.severity == 0.8
    assert gt.active is True
    # Ground truth role_visible is engineer/instructor only
    assert "operator" not in gt.role_visible


def test_list_ground_truth_role_gated():
    dash = MaintenanceDashboard(role="engineer")
    dash.set_ground_truth("ft-1", "Fault A", "asset-1", 1, 1_000_000_000,
                          0.5, viewer_role="engineer")
    assert len(dash.list_ground_truth(viewer_role="engineer")) == 1
    assert len(dash.list_ground_truth(viewer_role="operator")) == 0


# ---------------------------------------------------------------------- #
# Evidence click-through -> cursor + signal + asset
# ---------------------------------------------------------------------- #
def test_bind_and_click_evidence_resolves_cursor_target():
    dash = MaintenanceDashboard(role="engineer")
    dash.bind_evidence_cursor(
        evidence_id="ev-1", signal_id="bearing.temp",
        asset_id="asset-1", tick=120, sim_time_ns=120_000_000_000,
    )
    result = dash.click_evidence("ev-1", viewer_role="engineer")
    assert result is not None
    assert isinstance(result, EvidenceClickResult)
    assert result.evidence_id == "ev-1"
    assert result.signal_id == "bearing.temp"
    assert result.asset_id == "asset-1"
    assert result.tick == 120
    assert result.sim_time_ns == 120_000_000_000
    assert result.cursor_target == {
        "signal_id": "bearing.temp",
        "asset_id": "asset-1",
        "tick": 120,
        "sim_time_ns": 120_000_000_000,
    }


def test_click_unknown_evidence_returns_none():
    dash = MaintenanceDashboard(role="engineer")
    assert dash.click_evidence("no-such-evidence") is None


def test_click_evidence_without_binding_returns_none():
    dash = MaintenanceDashboard(role="engineer")
    assert dash.click_evidence("ev-1") is None


# ---------------------------------------------------------------------- #
# Role accessor
# ---------------------------------------------------------------------- #
def test_get_role():
    dash = MaintenanceDashboard(role="maintenance")
    assert dash.get_role() == "maintenance"


# ---------------------------------------------------------------------- #
# Symptom vs inference vs ground truth are distinct types
# ---------------------------------------------------------------------- #
def test_symptom_inference_ground_truth_distinct_types():
    dash = MaintenanceDashboard(role="engineer")
    s = dash.detect_symptom("s1", "asset-1", "sig.a", "temp high", 1,
                            1_000_000_000, 5.0, severity=SEVERITY_HIGH)
    assert isinstance(s, Symptom)
    inf = dash.infer_diagnosis(
        inference_id="i1", symptom_ids=["s1"], description="likely cause",
        confidence=CONFIDENCE_MEDIUM, confidence_score=0.6,
        viewer_role="engineer",
    )
    assert isinstance(inf, Inference)
    dash.set_ground_truth("ft-1", "Real Fault", "asset-1", 1,
                          1_000_000_000, 0.9, viewer_role="engineer")
    gt = dash.get_ground_truth("ft-1", viewer_role="engineer")
    assert isinstance(gt, GroundTruth)
    # Structurally different: symptom has observed_value, inference has
    # confidence_score + supporting_evidence, ground truth has fault_name.
    assert s.observed_value == 5.0
    assert inf.confidence_score == 0.6
    assert gt.fault_name == "Real Fault"
