"""Tests for SIM-34: Command lifecycle state machine."""

from digital_twin.twin.commands import CommandService


def test_command_lifecycle_draft_to_completed():
    cs = CommandService()
    rec = cs.submit(
        "cmd-1", "run1", "turbine1", "pitch.set", "turbine.pitch",
        15.0, "deg", effective_tick=10, idempotency_key="idem-1", actor="op1",
    )
    assert rec.status == "VALIDATING"

    cs.validate(rec, {"range_min": -5, "range_max": 90, "unit": "deg", "interlocks": []})
    assert rec.status == "ACCEPTED"

    cs.apply_at_tick(rec, 15.0, 10)
    assert rec.status == "APPLIED"
    assert rec.applied_tick == 10
    assert rec.applied_value == 15.0

    cs.complete(rec)
    assert rec.status == "COMPLETED"


def test_command_range_rejection():
    cs = CommandService()
    rec = cs.submit(
        "cmd-2", "run1", "turbine1", "pitch.set", "turbine.pitch",
        200.0, "deg", effective_tick=10, idempotency_key="idem-2",
    )
    cs.validate(rec, {"range_min": -5, "range_max": 90, "unit": "deg", "interlocks": []})
    assert rec.status == "REJECTED"
    assert "range_max" in rec.reason


def test_command_unit_rejection():
    cs = CommandService()
    rec = cs.submit(
        "cmd-3", "run1", "turbine1", "pitch.set", "turbine.pitch",
        15.0, "rad", effective_tick=10, idempotency_key="idem-3",
    )
    cs.validate(rec, {"range_min": -5, "range_max": 90, "unit": "deg", "interlocks": []})
    assert rec.status == "REJECTED"
    assert "unit" in rec.reason


def test_idempotency_duplicate_applies_once():
    cs = CommandService()
    rec1 = cs.submit(
        "cmd-4", "run1", "turbine1", "pitch.set", "turbine.pitch",
        15.0, "deg", effective_tick=10, idempotency_key="idem-4",
    )
    cs.validate(rec1, {"range_min": -5, "range_max": 90, "unit": "deg", "interlocks": []})

    rec2 = cs.submit(
        "cmd-4-dup", "run1", "turbine1", "pitch.set", "turbine.pitch",
        999.0, "deg", effective_tick=10, idempotency_key="idem-4",
    )
    assert rec2.command_id == rec1.command_id  # same record returned
    assert rec2.value == 15.0  # not overwritten with 999


def test_timeout_transition():
    cs = CommandService()
    rec = cs.submit(
        "cmd-5", "run1", "turbine1", "pitch.set", "turbine.pitch",
        15.0, "deg", effective_tick=10, idempotency_key="idem-5",
    )
    cs.validate(rec, {"range_min": -5, "range_max": 90, "unit": "deg", "interlocks": []})
    cs.timeout(rec)
    assert rec.status == "TIMED_OUT"


def test_audit_entry_contains_correlation_id():
    cs = CommandService()
    rec = cs.submit(
        "cmd-6", "run1", "turbine1", "pitch.set", "turbine.pitch",
        15.0, "deg", effective_tick=10, idempotency_key="idem-6",
    )
    audit = rec.to_audit_entry()
    assert "correlation_id" in audit
    assert "run1" in audit["correlation_id"]
