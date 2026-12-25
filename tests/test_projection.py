"""Tests for SIM-47: Role-based access and view projection.

Covers:
- Server-side allowlist projection per signal class × role × run
- Fields absent (not hidden/disabled) for unauthorized roles
- Per-session entitlements rechecked on every command / fault / export
- Role projections: operator, engineer, instructor, maintenance, manager
- Ground truth (true-state, fault-truth) only visible to engineer/instructor
"""

from __future__ import annotations

from digital_twin.auth.projection import (
    COMMAND_ROLES,
    DEFAULT_FIELD_ALLOWLIST,
    DEFAULT_ROLE_CLASSES,
    EXPORT_ROLES,
    FAULT_ROLES,
    GROUND_TRUTH_CLASSES,
    ProjectionEngine,
    ProjectionPolicy,
    Role,
    SignalClass,
)


# ---------------------------------------------------------------------------
# Role class allowlists
# ---------------------------------------------------------------------------


def test_role_classes_defaults():
    # Ground truth only for engineer / instructor.
    assert "true_state" in DEFAULT_ROLE_CLASSES["engineer"]
    assert "true_state" in DEFAULT_ROLE_CLASSES["instructor"]
    assert "fault_truth" in DEFAULT_ROLE_CLASSES["engineer"]
    assert "fault_truth" in DEFAULT_ROLE_CLASSES["instructor"]
    assert "true_state" not in DEFAULT_ROLE_CLASSES["operator"]
    assert "fault_truth" not in DEFAULT_ROLE_CLASSES["operator"]
    assert "true_state" not in DEFAULT_ROLE_CLASSES["maintenance"]
    assert "fault_truth" not in DEFAULT_ROLE_CLASSES["maintenance"]
    assert "true_state" not in DEFAULT_ROLE_CLASSES["manager"]
    assert "fault_truth" not in DEFAULT_ROLE_CLASSES["manager"]

    # Everyone sees observed / kpi / alarm / event.
    for role in DEFAULT_ROLE_CLASSES:
        assert "observed" in DEFAULT_ROLE_CLASSES[role]
        assert "kpi" in DEFAULT_ROLE_CLASSES[role]
        assert "alarm" in DEFAULT_ROLE_CLASSES[role]
        assert "event" in DEFAULT_ROLE_CLASSES[role]


def test_ground_truth_classes():
    assert GROUND_TRUTH_CLASSES == frozenset({"true_state", "fault_truth"})


def test_command_fault_export_roles():
    assert COMMAND_ROLES == frozenset(
        {"operator", "engineer", "instructor", "maintenance"}
    )
    assert FAULT_ROLES == frozenset({"instructor"})
    assert EXPORT_ROLES == frozenset(
        {"operator", "engineer", "instructor", "maintenance", "manager"}
    )


# ---------------------------------------------------------------------------
# ProjectionEngine: fields absent, not hidden
# ---------------------------------------------------------------------------


def test_project_signal_drops_unauthorized_class():
    engine = ProjectionEngine()
    signal = {
        "signal_class": "true_state",
        "signal_id": "rotor.truth.speed",
        "asset_id": "wind-1",
        "true_value": 12.5,
        "unit": "m/s",
        "tick": 10,
        "sim_time_ns": 10_000_000_000,
    }
    # Operator cannot see true_state -> whole signal absent (None).
    assert engine.project_signal(signal, "operator", "run-1") is None
    # Engineer can see it.
    projected = engine.project_signal(signal, "engineer", "run-1")
    assert projected is not None
    assert projected["true_value"] == 12.5


def test_project_signal_removes_unauthorized_fields():
    engine = ProjectionEngine()
    signal = {
        "signal_class": "observed",
        "signal_id": "rotor.speed",
        "asset_id": "wind-1",
        "value": 12.5,
        "unit": "m/s",
        "quality": "GOOD",
        "tick": 10,
        "sim_time_ns": 10_000_000_000,
        "seq": 3,
        # Internal field not in the field allowlist for observed.
        "internal_debug": "secret",
    }
    projected = engine.project_signal(signal, "operator", "run-1")
    assert projected is not None
    assert projected["value"] == 12.5
    assert projected["quality"] == "GOOD"
    # Unauthorized field is absent (not present as null/hidden).
    assert "internal_debug" not in projected


def test_project_signals_drops_unauthorized_entirely():
    engine = ProjectionEngine()
    signals = [
        {"signal_class": "observed", "signal_id": "a", "value": 1},
        {"signal_class": "true_state", "signal_id": "b", "true_value": 2},
        {"signal_class": "fault_truth", "fault_id": "f1", "fault_name": "x"},
        {"signal_class": "observed", "signal_id": "c", "value": 3},
    ]
    out = engine.project_signals(signals, "operator", "run-1")
    ids = [s["signal_id"] for s in out]
    assert ids == ["a", "c"]
    assert "b" not in ids   # true_state dropped
    assert "f1" not in [s.get("fault_id") for s in out]  # fault_truth dropped


def test_project_payload_removes_fields_absent():
    engine = ProjectionEngine()
    payload = {
        "run_id": "run-1",
        "signals": [
            {"signal_class": "observed", "signal_id": "a", "value": 1,
             "secret": "x"},
            {"signal_class": "true_state", "signal_id": "b", "true_value": 2},
        ],
        "meta": {"foo": "bar"},
    }
    out = engine.project_payload(payload, "operator", "run-1")
    # meta passes through.
    assert out["meta"] == {"foo": "bar"}
    # observed signal keeps value but loses secret.
    assert out["signals"][0]["value"] == 1
    assert "secret" not in out["signals"][0]
    # true_state signal absent entirely for operator.
    assert len(out["signals"]) == 1


def test_project_payload_engineer_sees_ground_truth():
    engine = ProjectionEngine()
    payload = {
        "signals": [
            {"signal_class": "true_state", "signal_id": "t", "true_value": 9.0},
        ],
    }
    out_op = engine.project_payload(payload, "operator", "run-1")
    assert out_op["signals"] == []
    out_eng = engine.project_payload(payload, "engineer", "run-1")
    assert len(out_eng["signals"]) == 1
    assert out_eng["signals"][0]["true_value"] == 9.0


# ---------------------------------------------------------------------------
# Per-run overrides
# ---------------------------------------------------------------------------


def test_run_override_restricts_role():
    policy = ProjectionPolicy(
        run_overrides={
            "run-1": {
                "operator": frozenset({"observed", "kpi"}),
            },
        }
    )
    engine = ProjectionEngine(policy=policy)
    signal = {
        "signal_class": "alarm",
        "signal_id": "alm",
        "message": "high temp",
        "tick": 1,
        "sim_time_ns": 1_000_000_000,
    }
    # Default operator can see alarm; override removes it.
    assert engine.project_signal(signal, "operator", "run-1") is None
    # Other runs unaffected.
    assert engine.project_signal(signal, "operator", "run-2") is not None


# ---------------------------------------------------------------------------
# Entitlement rechecks (no caching — every call)
# ---------------------------------------------------------------------------


def test_authorize_command_rechecked_each_call():
    engine = ProjectionEngine()
    # operator can command.
    assert engine.authorize_command("operator", "run-1") is True
    # manager cannot command.
    assert engine.authorize_command("manager", "run-1") is False
    # instructor can command.
    assert engine.authorize_command("instructor", "run-1") is True


def test_authorize_fault_only_instructor():
    engine = ProjectionEngine()
    assert engine.authorize_fault("instructor", "run-1") is True
    assert engine.authorize_fault("engineer", "run-1") is False
    assert engine.authorize_fault("operator", "run-1") is False
    assert engine.authorize_fault("maintenance", "run-1") is False


def test_authorize_export_all_roles():
    engine = ProjectionEngine()
    for role in ("operator", "engineer", "instructor", "maintenance", "manager"):
        assert engine.authorize_export(role, "run-1") is True


def test_can_see_ground_truth_engineer_instructor_only():
    engine = ProjectionEngine()
    assert engine.can_see_ground_truth("engineer", "run-1") is True
    assert engine.can_see_ground_truth("instructor", "run-1") is True
    assert engine.can_see_ground_truth("operator", "run-1") is False
    assert engine.can_see_ground_truth("maintenance", "run-1") is False
    assert engine.can_see_ground_truth("manager", "run-1") is False


def test_no_caching_entitlements_rechecked_each_call():
    engine = ProjectionEngine()
    # Repeated calls re-evaluate — no cached entitlement.
    for _ in range(3):
        assert engine.authorize_export("manager", "run-1") is True
        assert engine.authorize_fault("engineer", "run-1") is False
        assert engine.authorize_command("operator", "run-1") is True
