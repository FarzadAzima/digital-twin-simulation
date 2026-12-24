"""Tests for SIM-18: Generic component models."""

from digital_twin.simulator.components import (
    Reservoir, ReservoirParams,
    Valve, Rotor, RotorParams, ThermalMass, Generator, PIController,
)


def test_reservoir_mass_balance():
    """dV/dt = Qin - Qout - losses should conserve mass."""
    res = Reservoir("res1", ReservoirParams(
        storage_a=1.0e6, storage_b=5.0e6, storage_c=1.0e8,
        min_level_m=380.0, max_level_m=420.0,
    ))
    initial_storage = res._storage_m3

    # Step with inflow=100, outflow=0, losses=0 for 10 seconds (dt=1)
    for _ in range(10):
        res.step(1.0, {"inflow_m3_s": 100.0, "outflow_m3_s": 0.0, "losses_m3_s": 0.0})

    expected_storage = initial_storage + 100.0 * 10 * 1.0
    assert abs(res._storage_m3 - expected_storage) < 1.0


def test_reservoir_level_limits():
    res = Reservoir("res1", ReservoirParams(
        storage_a=1.0e6, storage_b=5.0e6, storage_c=1.0e8,
        min_level_m=380.0, max_level_m=420.0,
    ))
    # Massive inflow should clamp at max level
    for _ in range(100):
        res.step(1.0, {"inflow_m3_s": 100000.0, "outflow_m3_s": 0.0, "losses_m3_s": 0.0})
    assert res._level_m <= 420.0 + 1e-6


def test_valve_orifice():
    v = Valve("v1", cd=0.6, max_area_m2=1.0, rate_limit_per_s=100.0)
    # High opening, high head -> high flow
    out = v.step(0.1, {"target_opening_pct": 100.0, "head_m": 10.0})
    assert out["flow_m3_s"] > 0
    assert out["opening_pct"] <= 100.0

    # Zero head -> zero flow
    out = v.step(0.1, {"target_opening_pct": 100.0, "head_m": 0.0})
    assert out["flow_m3_s"] == 0.0


def test_valve_rate_limit():
    v = Valve("v1", cd=0.6, max_area_m2=1.0, rate_limit_per_s=10.0)  # 10%/s
    v.step(0.1, {"target_opening_pct": 100.0, "head_m": 10.0})
    # First step: max delta = 10 * 0.1 = 1%, from 50 -> 51
    assert abs(v._opening_pct - 51.0) < 0.01


def test_rotor():
    r = Rotor("r1", RotorParams(inertia_kgm2=1000.0, max_speed_rad_s=10.0))
    # Apply constant torque: omega = torque * t / J
    r.step(1.0, {"net_torque_nm": 1000.0})
    assert abs(r._speed_rad_s - 1.0) < 0.01  # 1000 * 1 / 1000 = 1.0


def test_rotor_speed_clamp():
    r = Rotor("r1", RotorParams(inertia_kgm2=1.0, max_speed_rad_s=5.0))
    # Huge torque should clamp
    r.step(10.0, {"net_torque_nm": 1000000.0})
    assert r._speed_rad_s <= 5.0 + 1e-6


def test_thermal_mass():
    tm = ThermalMass("tm1", heat_capacity_j_per_k=1000.0, loss_coeff_w_per_k=0.0, ambient_c=20.0)
    # P = 1000W, C = 1000 J/K, dt = 1s -> dT = 1K
    tm.step(1.0, {"power_in_w": 1000.0})
    assert abs(tm._temp_c - 21.0) < 0.01


def test_generator():
    gen = Generator("g1", efficiency=0.9, max_power_w=10000.0)
    out = gen.step(0.1, {"torque_nm": 100.0, "speed_rad_s": 100.0})
    # P = 100 * 100 * 0.9 = 9000 W
    assert abs(out["power_w"] - 9000.0) < 0.01

    # Clamp at max
    out = gen.step(0.1, {"torque_nm": 10000.0, "speed_rad_s": 1000.0})
    assert out["power_w"] <= 10000.0


def test_pi_controller():
    pi = PIController("pi1", kp=1.0, ki=0.0, output_min=0.0, output_max=100.0)
    # With ki=0, output = kp * error
    out = pi.step(0.1, {"setpoint": 50.0, "measurement": 30.0})
    assert abs(out["output"] - 20.0) < 0.01

    # Output clamping
    out = pi.step(0.1, {"setpoint": 200.0, "measurement": 0.0})
    assert out["output"] <= 100.0


def test_component_snapshot_restore():
    res = Reservoir("res1", ReservoirParams())
    res.step(1.0, {"inflow_m3_s": 100.0, "outflow_m3_s": 0.0, "losses_m3_s": 0.0})
    snap = res.snapshot()
    res.step(1.0, {"inflow_m3_s": 0.0, "outflow_m3_s": 0.0, "losses_m3_s": 0.0})
    res.restore(snap)
    # Restored to snapshot state (had 100 inflow)
    assert res._storage_m3 > res._level_to_storage(400.0)


__all__ = []
