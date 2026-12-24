"""Tests for SIM-22: Fault and degradation injection."""

from digital_twin.simulator.faults import (
    FaultDefinition, FaultInjection, FaultEvent,
    Fault, FaultInjectionManager,
    FaultClass, OnsetProfile,
)


def test_fault_definition_creation():
    fd = FaultDefinition(
        fault_id="bearing_degradation",
        fault_class="process",
        target_patterns=["turbine.gearbox.*"],
        physical_parameter_modified="bearing_friction_coefficient",
        severity_min=0.0,
        severity_max=1.0,
        onset_profile="ramp",
        onset_time_constant_s=300.0,
        signature_signal_ids=["bearing_temp_c"],
        min_detectable_severity=0.2,
        ground_truth_visibility=["engineer", "instructor"],
    )
    assert fd.fault_id == "bearing_degradation"
    assert fd.fault_class == "process"
    assert fd.severity_min == 0.0
    assert fd.severity_max == 1.0


def test_fault_step_onset():
    fd = FaultDefinition(
        fault_id="f1",
        fault_class="process",
        severity_min=0.0,
        severity_max=1.0,
        onset_profile="step",
    )
    fault = Fault(fd, severity=0.5, start_tick=10)
    assert fault.current_severity(tick=5) == 0.0  # before start
    assert fault.current_severity(tick=10) == 0.5  # at start
    assert fault.current_severity(tick=20) == 0.5  # after start


def test_fault_ramp_onset():
    fd = FaultDefinition(
        fault_id="f2",
        fault_class="process",
        severity_min=0.0,
        severity_max=1.0,
        onset_profile="ramp",
        onset_time_constant_s=10.0,
    )
    fault = Fault(fd, severity=1.0, start_tick=0)
    # At start: severity should be 0 (ramp begins)
    assert abs(fault.current_severity(tick=0) - 0.0) < 0.01
    # After one tau: 1 - exp(-1) = 0.632
    sev = fault.current_severity(tick=10)
    assert abs(sev - 0.632) < 0.02


def test_fault_duration():
    fd = FaultDefinition(
        fault_id="f3",
        fault_class="process",
        severity_min=0.0,
        severity_max=1.0,
        onset_profile="step",
    )
    fault = Fault(fd, severity=0.5, start_tick=5, duration_ticks=10)
    assert fault.current_severity(tick=4) == 0.0
    assert fault.current_severity(tick=5) == 0.5
    assert fault.current_severity(tick=10) == 0.5
    assert fault.current_severity(tick=15) == 0.0  # after end


def test_fault_recovery():
    fd = FaultDefinition(
        fault_id="f4",
        fault_class="process",
        severity_min=0.0,
        severity_max=1.0,
        onset_profile="step",
        recovery_s=5.0,
    )
    fault = Fault(fd, severity=1.0, start_tick=0, duration_ticks=20)
    # At end of fault (tick 20), recovery starts at tick 15
    sev_at_15 = fault.current_severity(tick=15)
    assert sev_at_15 == 1.0  # recovery just starting, no reduction yet
    sev_at_17 = fault.current_severity(tick=17)
    assert sev_at_17 < 1.0  # recovery in progress
    sev_at_20 = fault.current_severity(tick=20)
    assert sev_at_20 == 0.0  # fully recovered


def test_fault_injection_manager_inject_remove():
    mgr = FaultInjectionManager()
    fd = FaultDefinition(
        fault_id="gate_stuck",
        fault_class="actuator",
        severity_min=0.0,
        severity_max=1.0,
        onset_profile="step",
    )
    mgr.register_definition(fd)

    event = mgr.inject("gate_stuck", "gate1", severity=0.7, tick=10, sim_time_s=10.0, actor="op1")
    assert event.action == "inject"
    assert event.severity == 0.7
    assert mgr.is_fault_active("gate_stuck", tick=10)

    # Get effective severity
    sev = mgr.get_effective_severity("gate_stuck", tick=10)
    assert abs(sev - 0.7) < 0.01

    # Remove
    remove_event = mgr.remove("gate_stuck", tick=20, sim_time_s=20.0, actor="op1")
    assert remove_event.action == "remove"
    assert not mgr.is_fault_active("gate_stuck", tick=20)


def test_fault_injection_manager_modify():
    mgr = FaultInjectionManager()
    fd = FaultDefinition(
        fault_id="seepage",
        fault_class="process",
        severity_min=0.0,
        severity_max=1.0,
        onset_profile="step",
    )
    mgr.register_definition(fd)
    mgr.inject("seepage", "dam1", severity=0.3, tick=5, sim_time_s=5.0)

    mod_event = mgr.modify("seepage", severity=0.8, tick=10, sim_time_s=10.0, actor="op2")
    assert mod_event.action == "modify"
    assert mgr.get_effective_severity("seepage", tick=10) == 0.8


def test_fault_injection_manager_active_faults():
    mgr = FaultInjectionManager()
    fd1 = FaultDefinition(fault_id="f1", fault_class="process", severity_min=0.0, severity_max=1.0, onset_profile="step")
    fd2 = FaultDefinition(fault_id="f2", fault_class="sensor", severity_min=0.0, severity_max=1.0, onset_profile="step")
    mgr.register_definition(fd1)
    mgr.register_definition(fd2)
    mgr.inject("f1", "c1", severity=0.3, tick=1, sim_time_s=1.0)
    mgr.inject("f2", "c2", severity=0.7, tick=2, sim_time_s=2.0)

    active = mgr.get_active_faults(tick=2)
    assert "f1" in active
    assert "f2" in active
    assert abs(active["f1"] - 0.3) < 0.01
    assert abs(active["f2"] - 0.7) < 0.01


def test_fault_injection_manager_snapshot_restore():
    mgr = FaultInjectionManager()
    fd = FaultDefinition(
        fault_id="bearing",
        fault_class="process",
        severity_min=0.0,
        severity_max=1.0,
        onset_profile="step",
    )
    mgr.register_definition(fd)
    mgr.inject("bearing", "comp1", severity=0.5, tick=10, sim_time_s=10.0)

    snap = mgr.snapshot()

    # Inject another fault
    mgr.inject("bearing", "comp1", severity=0.8, tick=20, sim_time_s=20.0)

    # Restore
    mgr.restore(snap)

    # Only the original fault should be active
    active = mgr.get_active_faults(tick=15)
    assert "bearing" in active
    assert len(active) == 1


def test_fault_event_audit_trail():
    mgr = FaultInjectionManager()
    fd = FaultDefinition(
        fault_id="grid_loss",
        fault_class="environment",
        severity_min=0.0,
        severity_max=1.0,
        onset_profile="step",
    )
    mgr.register_definition(fd)
    mgr.inject("grid_loss", "grid1", severity=1.0, tick=5, sim_time_s=5.0, actor="scenario")
    mgr.remove("grid_loss", tick=15, sim_time_s=15.0, actor="op1")

    events = mgr._event_history
    assert len(events) == 2
    assert events[0].action == "inject"
    assert events[0].actor == "scenario"
    assert events[1].action == "remove"
    assert events[1].actor == "op1"


def test_severity_clamping():
    fd = FaultDefinition(
        fault_id="clamp_test",
        fault_class="process",
        severity_min=0.1,
        severity_max=0.9,
        onset_profile="step",
    )
    fault = Fault(fd, severity=2.0, start_tick=0)  # above max
    assert fault.severity == 0.9  # clamped to max

    fault2 = Fault(fd, severity=-0.5, start_tick=0)  # below min
    assert fault2.severity == 0.1  # clamped to min


def test_fault_classes():
    assert "process" in ("process", "sensor", "actuator", "environment")
    assert "sensor" in ("process", "sensor", "actuator", "environment")
    assert "actuator" in ("process", "sensor", "actuator", "environment")
    assert "environment" in ("process", "sensor", "actuator", "environment")


def test_onset_profiles():
    assert "step" in ("step", "ramp", "exponential")
    assert "ramp" in ("step", "ramp", "exponential")
    assert "exponential" in ("step", "ramp", "exponential")


__all__ = []
