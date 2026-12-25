"""Instructor/training mode (SIM-45).

Supports operator training where faults are hidden from trainees and actions
are assessed. An instructor can prepare or live-inject faults without trainees
seeing ground truth. Trainees receive the operator view with alarms and
controls. Records trainee commands, acknowledgements, response times and
scenario progression for debrief analysis.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from datetime import datetime, timezone
import uuid


@dataclass
class InstructorSession:
    """An instructor-led training session."""

    session_id: str
    name: str
    description: str
    scenario_id: str
    template_id: str
    instructor_id: str | None
    status: str  # PREPARING, ACTIVE, PAUSED, COMPLETED, ABORTED
    ground_truth_released: bool
    created_at: str
    started_at: str | None
    completed_at: str | None


@dataclass
class FaultInjectionRecord:
    """Records a fault injection during training."""

    injection_id: str
    session_id: str
    run_id: str
    fault_id: str
    severity: float
    start_tick: int
    end_tick: int | None
    injected_at_tick: int
    injected_at_sim_time_ns: int
    injected_by: str | None  # instructor ID
    detected_by_trainee: bool  # Whether trainee detected the fault
    detection_tick: int | None


@dataclass
class TraineeAction:
    """Records a trainee action during training."""

    action_id: str
    session_id: str
    run_id: str
    action_type: str  # command, acknowledge, override, etc.
    target: str  # component or signal ID
    value: Any
    tick: int
    sim_time_ns: int
    actor: str  # trainee ID
    result: str  # success, rejected, etc.


@dataclass
class DebriefReport:
    """Post-simulation debrief report for training."""

    debrief_id: str
    session_id: str
    run_id: str
    trainee_id: str | None
    faults_injected: list[dict[str, Any]]
    faults_detected: list[dict[str, Any]]
    faults_missed: list[dict[str, Any]]
    actions_taken: list[dict[str, Any]]
    response_times: dict[str, float]  # action_type -> average response time
    overall_score: float | None
    created_at: str


class InstructorMode:
    """Manages instructor-led training sessions with hidden fault injection.

    Provides role-separated views: instructors see ground truth and can inject
    faults, while trainees see only the observable twin state with alarms and
    controls.
    """

    def __init__(self, experiment_registry, fault_injection_manager=None):
        self._run_registry = experiment_registry
        self._fault_manager = fault_injection_manager
        self._sessions: dict[str, InstructorSession] = {}
        self._fault_injections: dict[str, FaultInjectionRecord] = {}
        self._trainee_actions: dict[str, list[TraineeAction]] = {}  # session_id -> actions
        self._session_faults: dict[str, list[str]] = {}  # session_id -> [fault_injection_id]

    def create_session(
        self,
        name: str,
        scenario_id: str,
        template_id: str,
        instructor_id: str | None = None,
        description: str = "",
    ) -> InstructorSession:
        """Create a new instructor-led training session."""
        session_id = f"instr_{uuid.uuid4().hex[:12]}"
        now = self._now()

        session = InstructorSession(
            session_id=session_id,
            name=name,
            description=description,
            scenario_id=scenario_id,
            template_id=template_id,
            instructor_id=instructor_id,
            status="PREPARING",
            ground_truth_released=False,
            created_at=now,
            started_at=None,
            completed_at=None,
        )

        self._sessions[session_id] = session
        self._session_faults[session_id] = []

        return session

    def start_session(self, session_id: str) -> bool:
        """Start an instructor session."""
        session = self._sessions.get(session_id)
        if session is None:
            return False
        if session.status != "PREPARING":
            return False

        session.status = "ACTIVE"
        session.started_at = self._now()
        return True

    def pause_session(self, session_id: str) -> bool:
        """Pause an active session."""
        session = self._sessions.get(session_id)
        if session is None:
            return False
        if session.status != "ACTIVE":
            return False

        session.status = "PAUSED"
        return True

    def resume_session(self, session_id: str) -> bool:
        """Resume a paused session."""
        session = self._sessions.get(session_id)
        if session is None:
            return False
        if session.status != "PAUSED":
            return False

        session.status = "ACTIVE"
        return True

    def complete_session(self, session_id: str) -> bool:
        """Complete a session and release ground truth."""
        session = self._sessions.get(session_id)
        if session is None:
            return False
        if session.status not in ("ACTIVE", "PAUSED"):
            return False

        session.status = "COMPLETED"
        session.ground_truth_released = True
        session.completed_at = self._now()
        return True

    def abort_session(self, session_id: str) -> bool:
        """Abort a session."""
        session = self._sessions.get(session_id)
        if session is None:
            return False
        if session.status in ("COMPLETED", "ABORTED"):
            return False

        session.status = "ABORTED"
        session.completed_at = self._now()
        return True

    def inject_fault(
        self,
        session_id: str,
        run_id: str,
        fault_id: str,
        severity: float,
        tick: int,
        sim_time_ns: int,
        instructor_id: str | None = None,
    ) -> FaultInjectionRecord | None:
        """Inject a fault during a training session."""
        session = self._sessions.get(session_id)
        if session is None:
            return None
        if session.status != "ACTIVE":
            return None

        injection_id = f"inj_{uuid.uuid4().hex[:12]}"
        injection = FaultInjectionRecord(
            injection_id=injection_id,
            session_id=session_id,
            run_id=run_id,
            fault_id=fault_id,
            severity=severity,
            start_tick=tick,
            end_tick=None,
            injected_at_tick=tick,
            injected_at_sim_time_ns=sim_time_ns,
            injected_by=instructor_id,
            detected_by_trainee=False,
            detection_tick=None,
        )

        self._fault_injections[injection_id] = injection
        self._session_faults.setdefault(session_id, []).append(injection_id)

        return injection

    def detect_fault(self, session_id: str, fault_injection_id: str, detection_tick: int) -> bool:
        """Mark a fault as detected by a trainee."""
        injection = self._fault_injections.get(fault_injection_id)
        if injection is None:
            return False
        if injection.session_id != session_id:
            return False

        injection.detected_by_trainee = True
        injection.detection_tick = detection_tick
        return True

    def record_trainee_action(
        self,
        session_id: str,
        run_id: str,
        action_type: str,
        target: str,
        value: Any,
        tick: int,
        sim_time_ns: int,
        actor: str,
        result: str = "success",
    ) -> TraineeAction:
        """Record a trainee action during training."""
        action_id = f"action_{uuid.uuid4().hex[:12]}"
        action = TraineeAction(
            action_id=action_id,
            session_id=session_id,
            run_id=run_id,
            action_type=action_type,
            target=target,
            value=value,
            tick=tick,
            sim_time_ns=sim_time_ns,
            actor=actor,
            result=result,
        )

        self._trainee_actions.setdefault(session_id, []).append(action)
        return action

    def get_session(self, session_id: str) -> InstructorSession | None:
        """Get a session by ID."""
        return self._sessions.get(session_id)

    def list_sessions(self, status: str | None = None) -> list[InstructorSession]:
        """List sessions, optionally filtered by status."""
        sessions = list(self._sessions.values())
        if status:
            sessions = [s for s in sessions if s.status == status]
        return sessions

    def get_session_faults(self, session_id: str) -> list[FaultInjectionRecord]:
        """Get all fault injections for a session."""
        injection_ids = self._session_faults.get(session_id, [])
        return [self._fault_injections[iid] for iid in injection_ids if iid in self._fault_injections]

    def get_session_actions(self, session_id: str) -> list[TraineeAction]:
        """Get all trainee actions for a session."""
        return self._trainee_actions.get(session_id, [])

    def generate_debrief(
        self,
        session_id: str,
        trainee_id: str | None = None,
    ) -> DebriefReport | None:
        """Generate a debrief report for a completed session."""
        session = self._sessions.get(session_id)
        if session is None:
            return None
        if session.status != "COMPLETED":
            return None

        faults = self.get_session_faults(session_id)
        actions = self.get_session_actions(session_id)

        faults_detected = [f for f in faults if f.detected_by_trainee]
        faults_missed = [f for f in faults if not f.detected_by_trainee]

        # Calculate response times by action type
        response_times: dict[str, list[float]] = {}
        for action in actions:
            atype = action.action_type
            if atype not in response_times:
                response_times[atype] = []
            # Use tick difference as a proxy for response time
            response_times[atype].append(float(action.tick))

        avg_response_times = {}
        for atype, times in response_times.items():
            avg_response_times[atype] = sum(times) / len(times) if times else 0.0

        # Calculate overall score
        total_faults = len(faults)
        detected_faults = len(faults_detected)
        detection_rate = detected_faults / total_faults if total_faults > 0 else 0.0
        overall_score = detection_rate * 100.0

        debrief = DebriefReport(
            debrief_id=f"debrief_{uuid.uuid4().hex[:12]}",
            session_id=session_id,
            run_id=session.scenario_id,  # Use scenario_id as run reference
            trainee_id=trainee_id,
            faults_injected=[
                {
                    "fault_id": f.fault_id,
                    "severity": f.severity,
                    "start_tick": f.start_tick,
                }
                for f in faults
            ],
            faults_detected=[
                {
                    "fault_id": f.fault_id,
                    "detection_tick": f.detection_tick,
                }
                for f in faults_detected
            ],
            faults_missed=[
                {
                    "fault_id": f.fault_id,
                    "severity": f.severity,
                }
                for f in faults_missed
            ],
            actions_taken=[
                {
                    "action_type": a.action_type,
                    "target": a.target,
                    "tick": a.tick,
                    "result": a.result,
                }
                for a in actions
            ],
            response_times=avg_response_times,
            overall_score=overall_score,
            created_at=self._now(),
        )

        return debrief

    def _now(self) -> str:
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()


__all__ = [
    "InstructorSession",
    "FaultInjectionRecord",
    "TraineeAction",
    "DebriefReport",
    "InstructorMode",
]
