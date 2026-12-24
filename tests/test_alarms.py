"""Tests for SIM-38: Alarm, event and diagnostic detection."""

from digital_twin.twin.alarms import AlarmService, AlarmRule, AlarmState


def test_alarm_fires_above_threshold():
    svc = AlarmService()
    svc.register_rule(AlarmRule(
        alarm_id="temp.high",
        name="High Temperature",
        signal_id="bearing.temp",
        operator="gt",
        threshold=80.0,
        duration_ticks=1,
    ))
    # Below threshold
    e = svc.evaluate("temp.high", tick=1, sim_time_ns=10_000_000, value=70.0)
    assert e is None or e.state == AlarmState.NORMAL
    # Above threshold
    e = svc.evaluate("temp.high", tick=2, sim_time_ns=20_000_000, value=85.0)
    assert e is not None
    assert e.state == AlarmState.ACTIVE
    assert e.value == 85.0


def test_alarm_persist_duration():
    svc = AlarmService()
    svc.register_rule(AlarmRule(
        alarm_id="vib.high",
        name="High Vibration",
        signal_id="rotor.vib",
        operator="gt",
        threshold=5.0,
        duration_ticks=3,  # needs 3 consecutive ticks
    ))
    # First two ticks above threshold — not active yet
    e1 = svc.evaluate("vib.high", tick=1, sim_time_ns=10_000_000, value=6.0)
    e2 = svc.evaluate("vib.high", tick=2, sim_time_ns=20_000_000, value=6.0)
    assert e1 is None or e1.state != AlarmState.ACTIVE
    assert e2 is None or e2.state != AlarmState.ACTIVE
    # Third tick — active
    e3 = svc.evaluate("vib.high", tick=3, sim_time_ns=30_000_000, value=6.0)
    assert e3 is not None
    assert e3.state == AlarmState.ACTIVE


def test_alarm_clear_and_hysteresis():
    svc = AlarmService()
    svc.register_rule(AlarmRule(
        alarm_id="level.low",
        name="Low Level",
        signal_id="dam.level",
        operator="lt",
        threshold=100.0,
        duration_ticks=1,
        hysteresis=5.0,
    ))
    e = svc.evaluate("level.low", tick=1, sim_time_ns=10_000_000, value=90.0)
    assert e is not None and e.state == AlarmState.ACTIVE
    # Back above threshold — clears
    e2 = svc.evaluate("level.low", tick=2, sim_time_ns=20_000_000, value=110.0)
    assert e2 is not None and e2.state == AlarmState.NORMAL


def test_alarm_acknowledge():
    svc = AlarmService()
    svc.register_rule(AlarmRule(
        alarm_id="gate.stuck",
        name="Gate Stuck",
        signal_id="gate.position",
        operator="gt",
        threshold=90.0,
        duration_ticks=1,
    ))
    svc.evaluate("gate.stuck", tick=1, sim_time_ns=10_000_000, value=95.0)
    assert svc._state["gate.stuck"] == AlarmState.ACTIVE
    svc.acknowledge("gate.stuck")
    assert svc._state["gate.stuck"] == AlarmState.ACKNOWLEDGED


def test_diagnostic_never_names_fault():
    svc = AlarmService()
    svc.register_rule(AlarmRule(
        alarm_id="bearing.deg",
        name="Bearing Degradation",
        signal_id="bearing.temp",
        operator="gt",
        threshold=80.0,
        duration_ticks=1,
    ))
    diag = svc.diagnostic(
        alarm_id="bearing.deg", tick=5, sim_time_ns=50_000_000,
        supporting_signals={"bearing.temp": 85.0, "rotor.vib": 6.2},
        confidence="high",
        viewer_role="engineer",
        permitted_roles=["engineer", "instructor"],
    )
    # Diagnostic must NOT contain the word "fault" or injected fault name
    msg = diag.message.lower()
    assert "fault" not in msg
    assert "injected" not in msg
    assert diag.confidence == "high"
    assert "bearing.temp" in diag.evidence


def test_rate_of_change_operator():
    svc = AlarmService()
    svc.register_rule(AlarmRule(
        alarm_id="temp.rise",
        name="Rapid Temp Rise",
        signal_id="bearing.temp",
        operator="rate_of_change",
        threshold=5.0,
        duration_ticks=1,
        permitted_roles=["operator", "engineer"],
    ))
    # First value — no previous, should not trigger
    e1 = svc.evaluate("temp.rise", tick=1, sim_time_ns=10_000_000,
                      value=20.0, viewer_role="operator")
    assert e1 is None or e1.state != AlarmState.ACTIVE
    # Big jump — should trigger
    e2 = svc.evaluate("temp.rise", tick=2, sim_time_ns=20_000_000,
                      value=30.0, viewer_role="operator")
    assert e2 is not None and e2.state == AlarmState.ACTIVE


def test_hysteresis_rearm():
    svc = AlarmService()
    svc.register_rule(AlarmRule(
        alarm_id="level.high",
        name="High Level",
        signal_id="dam.level",
        operator="gt",
        threshold=100.0,
        duration_ticks=1,
        hysteresis=5.0,
        permitted_roles=["operator", "engineer"],
    ))
    # Above threshold -> active
    e1 = svc.evaluate("level.high", tick=1, sim_time_ns=10_000_000,
                      value=105.0, viewer_role="operator")
    assert e1 is not None and e1.state == AlarmState.ACTIVE
    # Drop to 103 (still above threshold but within hysteresis band) -> should stay active / not clear
    e2 = svc.evaluate("level.high", tick=2, sim_time_ns=20_000_000,
                      value=103.0, viewer_role="operator")
    # With hysteresis=5, clear requires value < 100 - 5 = 95. 103 > 95 so stays active
    assert svc._state["level.high"] == AlarmState.ACTIVE
    # Drop to 90 (below hysteresis band) -> clears
    e3 = svc.evaluate("level.high", tick=3, sim_time_ns=30_000_000,
                      value=90.0, viewer_role="operator")
    assert e3 is not None and e3.state == AlarmState.NORMAL
    # Re-arm: now at 90, need to exceed 100 + 5 = 105 to re-trigger
    e4 = svc.evaluate("level.high", tick=4, sim_time_ns=40_000_000,
                      value=101.0, viewer_role="operator")
    assert svc._state["level.high"] == AlarmState.NORMAL  # not re-armed yet (101 < 105)
    e5 = svc.evaluate("level.high", tick=5, sim_time_ns=50_000_000,
                      value=106.0, viewer_role="operator")
    assert e5 is not None and e5.state == AlarmState.ACTIVE


def test_role_gating_operator_cannot_see_engineer_alarm():
    svc = AlarmService()
    svc.register_rule(AlarmRule(
        alarm_id="true_state.deg",
        name="True State Degradation",
        signal_id="bearing.true_temp",
        operator="gt",
        threshold=80.0,
        duration_ticks=1,
        permitted_roles=["engineer", "instructor"],  # operator NOT permitted
    ))
    # Operator tries to evaluate — should be None (role-gated)
    e_op = svc.evaluate("true_state.deg", tick=1, sim_time_ns=10_000_000,
                        value=90.0, viewer_role="operator")
    assert e_op is None, "operator should not see engineer-only alarm"
    # Engineer can see it
    e_eng = svc.evaluate("true_state.deg", tick=1, sim_time_ns=10_000_000,
                         value=90.0, viewer_role="engineer")
    assert e_eng is not None and e_eng.state == AlarmState.ACTIVE


def test_acknowledge_role_gated():
    svc = AlarmService()
    svc.register_rule(AlarmRule(
        alarm_id="gate.stuck",
        name="Gate Stuck",
        signal_id="gate.position",
        operator="gt",
        threshold=90.0,
        duration_ticks=1,
        permitted_roles=["engineer"],
    ))
    svc.evaluate("gate.stuck", tick=1, sim_time_ns=10_000_000,
                 value=95.0, viewer_role="engineer")
    assert svc._state["gate.stuck"] == AlarmState.ACTIVE
    # Operator cannot acknowledge (not permitted)
    svc.acknowledge("gate.stuck", viewer_role="operator")
    assert svc._state["gate.stuck"] == AlarmState.ACTIVE
    # Engineer can acknowledge
    svc.acknowledge("gate.stuck", viewer_role="engineer")
    assert svc._state["gate.stuck"] == AlarmState.ACKNOWLEDGED
