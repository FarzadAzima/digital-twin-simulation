"""Tests for SIM-26/27: Wind turbine physics pack."""

from digital_twin.simulator.packs.wind import (
    WindTurbineAdapter, build_manifest, WindTurbineParams, TurbineState,
)
from digital_twin.simulator.adapter import BoundContext


def test_wind_manifest_publishes():
    m = build_manifest()
    assert m.simulator.simulator_id == "wind-turbine"
    assert m.simulator.build_hash == "wind-v1.0.0"
    assert m.compute_manifest_hash() is not None
    assert len(m.signals) == 16
    assert len(m.commands) == 5  # pitch, yaw, generator_torque, power_setpoint, emergency_stop
    assert m.capabilities.supports_step is True
    assert m.capabilities.supports_branching is True
    assert m.checkpoint.snapshot_support == "full"


def test_wind_signal_true_state_role_gated():
    m = build_manifest()
    true_signals = [s for s in m.signals if s.classification == "true"]
    for sig in true_signals:
        assert "operator" not in sig.visibility_by_role
        assert "engineer" in sig.visibility_by_role or "instructor" in sig.visibility_by_role


def test_wind_adapter_generating_state():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=20_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = WindTurbineAdapter(build_manifest(), ctx,
                                 params=WindTurbineParams(cut_in_wind_ms=3.0,
                                                          rated_wind_ms=11.0,
                                                          cut_out_wind_ms=25.0))
    adapter.set_asset_id("t01")
    adapter.initialise(seed=42)
    adapter._wind_speed_ms = 12.0  # above rated
    adapter._generator_torque_nm = 1000000.0
    samples = adapter.step(0.02)
    assert len(samples) == 6
    # Power should be positive when generating
    power_sample = [s for s in samples if s.signal_id.endswith("power_w")][0]
    assert power_sample.value > 0
    assert power_sample.quality == "GOOD"


def test_wind_pitch_command_rate_limited():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=20_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = WindTurbineAdapter(build_manifest(), ctx)
    adapter.set_asset_id("t01")
    adapter.initialise(seed=42)
    # Command pitch from 0 to 90 in one tick — should be rate-limited
    from digital_twin.simulator.adapter import CommandRequest
    req = CommandRequest(run_id="run", command_id="pitch.set",
                         target_component_ref="turbine.pitch", value=90.0,
                         unit="deg", effective_tick=1, idempotency_key="idem-1")
    result = adapter.apply_command(req)
    assert result.status == "applied"
    # 8 deg/s * 0.02 s = 0.16 deg max step
    assert result.applied_value <= 0.16 + 1e-9


def test_wind_snapshot_restore():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=20_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = WindTurbineAdapter(build_manifest(), ctx)
    adapter.set_asset_id("t01")
    adapter.initialise(seed=42)
    adapter._power_w = 1_500_000.0
    adapter._tick = 100
    snap = adapter.snapshot()
    assert snap.sha256 is not None
    # Modify state
    adapter._power_w = 999.0
    adapter._tick = 999
    # Restore
    adapter.restore(snap)
    assert adapter._power_w == 1_500_000.0
    assert adapter._tick == 100


def test_wind_emergency_stop_command():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=20_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = WindTurbineAdapter(build_manifest(), ctx)
    adapter.set_asset_id("t01")
    adapter.initialise(seed=42)
    from digital_twin.simulator.adapter import CommandRequest
    req = CommandRequest(run_id="run", command_id="emergency_stop",
                         target_component_ref="turbine.brake", value=1,
                         unit="bool", effective_tick=1, idempotency_key="idem-es")
    result = adapter.apply_command(req)
    assert result.status == "applied"
    assert adapter._emergency_stop is True


def test_wind_cutout_restart_hysteresis():
    """Cut-out at >25 m/s, restart only when wind < 23 m/s (hysteresis band)."""
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=20_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = WindTurbineAdapter(build_manifest(), ctx,
                                 params=WindTurbineParams(cut_in_wind_ms=3.0,
                                                          rated_wind_ms=11.0,
                                                          cut_out_wind_ms=25.0,
                                                          restart_wind_ms=23.0))
    adapter.set_asset_id("t01")
    adapter.initialise(seed=42)

    # Generate at 24 m/s
    adapter._wind_speed_ms = 24.0
    adapter._generator_torque_nm = 1000000.0
    adapter.step(0.02)
    assert adapter._state == TurbineState.GENERATING

    # Cut out at 26 m/s
    adapter._wind_speed_ms = 26.0
    adapter.step(0.02)
    assert adapter._state == TurbineState.PARKED
    assert adapter._cut_out_high_wind is True

    # Wind drops to 24 m/s — still above restart (23), should stay parked
    adapter._wind_speed_ms = 24.0
    adapter.step(0.02)
    assert adapter._state == TurbineState.PARKED
    assert adapter._cut_out_high_wind is True

    # Wind drops to 22 m/s — below restart (23), should go to PARKED (ready to start)
    adapter._wind_speed_ms = 22.0
    adapter.step(0.02)
    assert adapter._cut_out_high_wind is False
    assert adapter._state == TurbineState.PARKED

    # Wind rises to 24 m/s — above cut_in (3) and above rated (11), so GENERATING
    adapter._wind_speed_ms = 24.0
    adapter.step(0.02)
    assert adapter._state == TurbineState.GENERATING


__all__ = []
