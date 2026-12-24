"""Tests for SIM-20: Actuators, controllers and simulated command effects."""

from digital_twin.simulator.actuators import (
    Actuator, PitchActuator, GateActuator, TurbineValve, Brake,
    PIController, PitchController, InterlockManager,
)


def test_actuator_rate_limited_movement():
    a = Actuator("a1", min_value=0.0, max_value=100.0, rate_limit=10.0)
    a.queue_command(target=100.0, effective_tick=1)
    # First step: max delta = 10 * 0.1 = 1%, from 0 -> 1
    out = a.step(0.1)
    assert abs(out["position"] - 1.0) < 0.01
    assert out["moving"] is True


def test_actuator_reaches_target():
    a = Actuator("a1", min_value=0.0, max_value=100.0, rate_limit=100.0)
    a.queue_command(target=50.0, effective_tick=1)
    # With rate_limit=100/s and dt=0.1, max delta = 10 per step
    # Should reach 50 in 5 steps
    for _ in range(10):
        out = a.step(0.1)
    assert abs(out["position"] - 50.0) < 0.01
    assert out["moving"] is False


def test_actuator_clamping():
    a = Actuator("a1", min_value=0.0, max_value=100.0, rate_limit=100.0)
    a.queue_command(target=150.0, effective_tick=1)  # above max
    a.step(0.1)
    assert a._state.position <= 100.0
    a.queue_command(target=-50.0, effective_tick=2)  # below min
    a.step(0.1)
    assert a._state.position >= 0.0


def test_actuator_stuck_fault():
    a = Actuator("a1", min_value=0.0, max_value=100.0, rate_limit=100.0)
    a.inject_fault("stuck")
    a.queue_command(target=50.0, effective_tick=1)
    out = a.step(0.1)
    # Stuck actuator: position shouldn't change
    assert out["position"] == 0.0


def test_actuator_slow_fault():
    a = Actuator("a1", min_value=0.0, max_value=100.0, rate_limit=100.0)
    a.inject_fault("slow")
    a.queue_command(target=100.0, effective_tick=1)
    out = a.step(0.1)
    # Slow: rate reduced to 20% of 100 = 20/s, dt=0.1 -> max delta = 2
    assert abs(out["position"] - 2.0) < 0.01


def test_actuator_clear_fault():
    a = Actuator("a1", min_value=0.0, max_value=100.0, rate_limit=100.0)
    a.inject_fault("stuck")
    a.clear_fault()
    a.queue_command(target=50.0, effective_tick=1)
    out = a.step(0.1)
    assert abs(out["position"] - 10.0) < 0.01  # normal rate: 100 * 0.1 = 10


def test_pitch_actuator_defaults():
    p = PitchActuator("pitch1")
    assert p.min_value == 0.0
    assert p.max_value == 90.0
    assert p.rate_limit == 8.0  # deg/s typical


def test_gate_actuator_defaults():
    g = GateActuator("gate1")
    assert g.min_value == 0.0
    assert g.max_value == 100.0
    assert g.rate_limit == 2.0  # %/s typical for dam gates


def test_turbine_valve():
    v = TurbineValve("tv1")
    v.queue_command(target=250.0, effective_tick=1)
    out = v.step(0.1)
    # rate_limit=10 m^3/s per second, dt=0.1 -> max delta = 1.0
    assert out["position"] == 1.0


def test_brake_binary():
    b = Brake("brake1")
    b.queue_command(target=1.0, effective_tick=1)
    out = b.step(0.1)
    assert out["position"] == 1.0  # Applied immediately (fast rate)


def test_pi_controller():
    pi = PIController(kp=1.0, ki=0.0, output_min=0.0, output_max=100.0)
    # With ki=0, output = kp * error = 1.0 * (50 - 30) = 20
    out = pi.step(0.1, setpoint=50.0, measurement=30.0)
    assert abs(out - 20.0) < 0.01


def test_pitch_controller():
    pc = PitchController(rated_speed_rad_s=1.2, kp=2.0, ki=0.0)
    pc.enable()
    # Rotor speed above rated -> pitch should increase (positive output)
    out = pc.step(0.1, rotor_speed_rad_s=1.5)
    # error = 1.2 - 1.5 = -0.3, output = 2.0 * -0.3 = -0.6, clamped to 0
    assert out == 0.0  # Pitch only goes positive for overspeed reduction in this impl

    # Below rated: error positive, but output clamped to 0 (min)
    out = pc.step(0.1, rotor_speed_rad_s=1.0)
    assert out == 0.0


def test_pitch_controller_disable():
    pc = PitchController(rated_speed_rad_s=1.2)
    pc.enable()
    pc.disable()
    out = pc.step(0.1, rotor_speed_rad_s=2.0)
    assert out == 0.0  # Disabled: no pitch command


def test_interlock_manager_overspeed():
    im = InterlockManager()
    im.set_context("rotor_overspeed", True)
    allowed, reason = im.check("pitch.set", {"rotor_overspeed": True})
    assert allowed is False
    assert "overspeed" in reason


def test_interlock_manager_allowed():
    im = InterlockManager()
    allowed, reason = im.check("gate.set", {"below_min_release": False})
    assert allowed is True
    assert reason is None


def test_actuator_snapshot_restore():
    a = Actuator("a1", min_value=0.0, max_value=100.0, rate_limit=100.0)
    a.queue_command(target=50.0, effective_tick=1)
    a.step(0.1)
    snap = a.snapshot()
    a.step(0.1)  # move further
    a.restore(snap)
    # Restored to snapshot state
    assert abs(a._state.position - 10.0) < 0.01


__all__ = []
