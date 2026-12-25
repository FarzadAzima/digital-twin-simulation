"""Tests for SIM-45: Instructor/training mode."""

from digital_twin.twin.experiment import ExperimentRegistry
from digital_twin.twin.instructor import (
    InstructorMode,
    InstructorSession,
    FaultInjectionRecord,
    TraineeAction,
    DebriefReport,
)


def test_instructor_session_create():
    reg = ExperimentRegistry()
    instructor = InstructorMode(reg)

    session = instructor.create_session(
        name="wind-turbine-training",
        scenario_id="scen-1",
        template_id="tpl-wind",
        instructor_id="instructor-1",
        description="Wind turbine fault response training",
    )

    assert session.session_id is not None
    assert session.name == "wind-turbine-training"
    assert session.scenario_id == "scen-1"
    assert session.template_id == "tpl-wind"
    assert session.instructor_id == "instructor-1"
    assert session.status == "PREPARING"
    assert session.ground_truth_released is False


def test_instructor_start_pause_resume_complete():
    reg = ExperimentRegistry()
    instructor = InstructorMode(reg)

    session = instructor.create_session(
        name="test-session",
        scenario_id="scen-1",
        template_id="tpl-1",
        instructor_id="instructor-1",
    )

    # Start session
    assert instructor.start_session(session.session_id) is True
    assert instructor.get_session(session.session_id).status == "ACTIVE"

    # Pause session
    assert instructor.pause_session(session.session_id) is True
    assert instructor.get_session(session.session_id).status == "PAUSED"

    # Resume session
    assert instructor.resume_session(session.session_id) is True
    assert instructor.get_session(session.session_id).status == "ACTIVE"

    # Complete session
    assert instructor.complete_session(session.session_id) is True
    assert instructor.get_session(session.session_id).status == "COMPLETED"
    assert instructor.get_session(session.session_id).ground_truth_released is True


def test_instructor_abort_session():
    reg = ExperimentRegistry()
    instructor = InstructorMode(reg)

    session = instructor.create_session(
        scenario_id="scen-1",
        template_id="tpl-1",
        instructor_id="instructor-1",
    )

    instructor.start_session(session.session_id)
    assert instructor.abort_session(session.session_id) is True
    assert instructor.get_session(session.session_id).status == "ABORTED"

    # Cannot abort again
    assert instructor.abort_session(session.session_id) is False


def test_instructor_inject_fault():
    reg = ExperimentRegistry()
    instructor = InstructorMode(reg)

    session = instructor.create_session(
        scenario_id="scen-1",
        template_id="tpl-1",
        instructor_id="instructor-1",
    )
    instructor.start_session(session.session_id)

    run_id = "run-1"
    injection = instructor.inject_fault(
        session_id=session.session_id,
        run_id=run_id,
        fault_id="bearing_degradation",
        severity=0.5,
        tick=100,
        sim_time_ns=100_000_000_000,
        instructor_id="instructor-1",
    )

    assert injection is not None
    assert injection.fault_id == "bearing_degradation"
    assert injection.severity == 0.5
    assert injection.start_tick == 100
    assert injection.injected_by == "instructor-1"
    assert injection.detected_by_trainee is False


def test_instructor_detect_fault():
    reg = ExperimentRegistry()
    instructor = InstructorMode(reg)

    session = instructor.create_session(
        scenario_id="scen-1",
        template_id="tpl-1",
        instructor_id="instructor-1",
    )
    instructor.start_session(session.session_id)

    injection = instructor.inject_fault(
        session_id=session.session_id,
        run_id="run-1",
        fault_id="bearing_degradation",
        severity=0.5,
        tick=100,
        sim_time_ns=100_000_000_000,
        instructor_id="instructor-1",
    )

    # Detect the fault
    assert instructor.detect_fault(session.session_id, injection.injection_id, tick=150) is True

    # Verify detection
    injections = instructor.get_session_faults(session.session_id)
    assert len(injections) == 1
    assert injections[0].detected_by_trainee is True
    assert injections[0].detection_tick == 150


def test_instructor_record_trainee_action():
    reg = ExperimentRegistry()
    instructor = InstructorMode(reg)

    session = instructor.create_session(
        scenario_id="scen-1",
        template_id="tpl-1",
        instructor_id="instructor-1",
    )
    instructor.start_session(session.session_id)

    action = instructor.record_trainee_action(
        session_id=session.session_id,
        run_id="run-1",
        action_type="command",
        target="pitch.set",
        value=15.0,
        tick=50,
        sim_time_ns=50_000_000_000,
        actor="trainee-1",
        result="success",
    )

    assert action.action_type == "command"
    assert action.target == "pitch.set"
    assert action.value == 15.0
    assert action.tick == 50
    assert action.actor == "trainee-1"
    assert action.result == "success"

    # Verify action is recorded
    actions = instructor.get_session_actions(session.session_id)
    assert len(actions) == 1
    assert actions[0].action_id == action.action_id


def test_instructor_debrief_report():
    reg = ExperimentRegistry()
    instructor = InstructorMode(reg)

    session = instructor.create_session(
        scenario_id="scen-1",
        template_id="tpl-1",
        instructor_id="instructor-1",
    )
    instructor.start_session(session.session_id)

    # Inject a fault
    injection = instructor.inject_fault(
        session_id=session.session_id,
        run_id="run-1",
        fault_id="bearing_degradation",
        severity=0.5,
        tick=100,
        sim_time_ns=100_000_000_000,
        instructor_id="instructor-1",
    )

    # Detect the fault
    instructor.detect_fault(session.session_id, injection.injection_id, tick=150)

    # Record a trainee action
    instructor.record_trainee_action(
        session_id=session.session_id,
        run_id="run-1",
        action_type="command",
        target="pitch.set",
        value=15.0,
        tick=60,
        sim_time_ns=60_000_000_000,
        actor="trainee-1",
        result="success",
    )

    # Complete the session
    instructor.complete_session(session.session_id)

    # Generate debrief
    debrief = instructor.generate_debrief(session.session_id, trainee_id="trainee-1")
    assert debrief is not None
    assert debrief.session_id == session.session_id
    assert debrief.trainee_id == "trainee-1"
    assert len(debrief.faults_injected) == 1
    assert len(debrief.faults_detected) == 1
    assert len(debrief.faults_missed) == 0
    assert len(debrief.actions_taken) == 1
    assert debrief.overall_score == 100.0  # 100% detection rate


def test_instructor_list_sessions():
    reg = ExperimentRegistry()
    instructor = InstructorMode(reg)

    s1 = instructor.create_session("s1", "scen-1", "tpl-1", "instructor-1")
    s2 = instructor.create_session("s2", "scen-1", "tpl-1", "instructor-1")

    instructor.start_session(s1.session_id)
    instructor.start_session(s2.session_id)
    instructor.complete_session(s1.session_id)

    all_sessions = instructor.list_sessions()
    assert len(all_sessions) == 2

    active_sessions = instructor.list_sessions(status="ACTIVE")
    assert len(active_sessions) == 1
    assert active_sessions[0].session_id == s2.session_id

    completed_sessions = instructor.list_sessions(status="COMPLETED")
    assert len(completed_sessions) == 1
    assert completed_sessions[0].session_id == s1.session_id


__all__ = []
