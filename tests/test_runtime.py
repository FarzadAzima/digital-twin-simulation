"""Tests for SIM-16: Simulation runtime and run lifecycle."""

from digital_twin.simulator.runtime import (
    SimulationRuntime, RunContext, LifecycleState, VALID_TRANSITIONS,
)


def _run_through_ready(rt: SimulationRuntime, run_id: str) -> RunContext:
    """Helper: create + configure + negotiate + calibrate to READY."""
    ctx = rt.create_run(run_id, seed=42, scenario_ref="scen-1")
    rt.transition(run_id, LifecycleState.CONFIGURED)
    rt.transition(run_id, LifecycleState.NEGOTIATING)
    rt.transition(run_id, LifecycleState.CALIBRATING)
    rt.calibrate(run_id, passed=True)
    return ctx


def test_admission_respects_max_concurrent():
    rt = SimulationRuntime(max_concurrent_runs=1)
    assert rt.can_admit()
    rt.admit("run1")
    assert not rt.can_admit()
    rt.release("run1")
    assert rt.can_admit()


def test_illegal_transition_rejected():
    rt = SimulationRuntime(max_concurrent_runs=8)
    ctx = rt.create_run("run1", seed=42, scenario_ref="scen-1")
    assert ctx.state == LifecycleState.CREATED

    # CREATED -> CONFIGURED is valid
    rt.transition("run1", LifecycleState.CONFIGURED)
    assert ctx.state == LifecycleState.CONFIGURED

    # CONFIGURED -> RUNNING is NOT valid (must go through NEGOTIATING/CALIBRATING/READY)
    try:
        rt.transition("run1", LifecycleState.RUNNING)
        assert False, "illegal transition should be rejected"
    except RuntimeError:
        pass


def test_negotiating_to_ready_requires_calibration():
    rt = SimulationRuntime(max_concurrent_runs=8)
    ctx = _run_through_ready(rt, "run2")
    assert ctx.state == LifecycleState.READY

    # Now can start
    rt.start("run2")
    assert ctx.state == LifecycleState.RUNNING


def test_calibration_failed_goes_to_failed():
    rt = SimulationRuntime(max_concurrent_runs=8)
    ctx = rt.create_run("run3", seed=1, scenario_ref="scen-3")
    rt.transition("run3", LifecycleState.CONFIGURED)
    rt.transition("run3", LifecycleState.NEGOTIATING)
    rt.transition("run3", LifecycleState.CALIBRATING)
    rt.calibrate("run3", passed=False)
    assert ctx.state == LifecycleState.FAILED
    assert ctx.diagnostic == "calibration failed"


def test_fail_from_created_is_valid():
    rt = SimulationRuntime(max_concurrent_runs=8)
    ctx = rt.create_run("run5", seed=3, scenario_ref="scen-5")
    rt.fail("run5", diagnostic="simulator crash", exit_code=1)
    assert ctx.state == LifecycleState.FAILED
    assert ctx.exit_code == 1


def test_abort_from_ready():
    rt = SimulationRuntime(max_concurrent_runs=8)
    ctx = _run_through_ready(rt, "run6")
    rt.abort("run6")
    assert ctx.state == LifecycleState.ABORTED


def test_pause_resume():
    rt = SimulationRuntime(max_concurrent_runs=8)
    ctx = _run_through_ready(rt, "run4")
    rt.start("run4")
    assert ctx.state == LifecycleState.RUNNING

    rt.pause("run4")
    assert ctx.state == LifecycleState.PAUSED

    rt.resume("run4")
    assert ctx.state == LifecycleState.RUNNING


def test_is_active_only_for_running_paused_ready():
    rt = SimulationRuntime(max_concurrent_runs=8)
    ctx = rt.create_run("run7", seed=5, scenario_ref="scen-7")
    assert rt.is_active("run7") is False  # CREATED
    _run_through_ready(rt, "run7")
    rt.start("run7")
    assert rt.is_active("run7") is True  # RUNNING
    rt.pause("run7")
    assert rt.is_active("run7") is True  # PAUSED
    rt.resume("run7")
    rt.complete("run7")
    assert rt.is_active("run7") is False  # COMPLETED
