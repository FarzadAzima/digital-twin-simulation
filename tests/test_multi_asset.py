"""Tests for SIM-30: Multi-asset and interconnected-system packs."""

from digital_twin.simulator.packs.multi_asset import (
    WindFarmAdapter, DamCascadeAdapter,
    build_wind_farm_manifest, build_dam_cascade_manifest,
    WindFarmParams, DamCascadeParams,
)
from digital_twin.simulator.adapter import BoundContext, CommandRequest


def test_wind_farm_manifest_publishes():
    m = build_wind_farm_manifest()
    assert m.simulator.simulator_id == "wind-farm"
    assert m.simulator.build_hash == "wind-farm-v1.0.0"
    assert m.compute_manifest_hash() is not None
    assert len(m.signals) == 3  # turbine power, farm power, wind speed
    assert len(m.commands) == 1  # setpoint.set
    assert m.capabilities.supports_step is True


def test_wind_farm_adapter_steps():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = WindFarmAdapter(build_wind_farm_manifest(), ctx,
                              params=WindFarmParams(n_turbines=3))
    adapter.set_asset_id("farm01")
    adapter.initialise(seed=42)
    adapter._free_wind_speed = 12.0
    adapter._generator_torque_nm = 1000000.0
    samples = adapter.step(1.0)
    # 3 turbines * 3 samples each + 1 farm aggregate = 10 samples
    assert len(samples) == 10
    farm_power = [s for s in samples if s.signal_id.endswith("farm_power_w")][0]
    assert farm_power.value > 0
    assert farm_power.quality == "GOOD"


def test_wind_farm_setpoint_command():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = WindFarmAdapter(build_wind_farm_manifest(), ctx)
    adapter.set_asset_id("farm01")
    adapter.initialise(seed=42)
    adapter._free_wind_speed = 12.0
    adapter._generator_torque_nm = 1000000.0
    req = CommandRequest(run_id="run", command_id="setpoint.set",
                         target_component_ref="wind.farm",
                         value=500.0, unit="W", effective_tick=1,
                         idempotency_key="idem-1")
    result = adapter.apply_command(req)
    assert result.status == "applied"
    assert adapter._setpoint == 500.0


def test_wind_farm_snapshot_restore():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = WindFarmAdapter(build_wind_farm_manifest(), ctx)
    adapter.set_asset_id("farm01")
    adapter.initialise(seed=42)
    adapter._free_wind_speed = 15.0
    adapter._tick = 100
    for t in adapter._turbines:
        t._power_w = 500000.0
    snap = adapter.snapshot()
    assert snap.sha256 is not None
    adapter._free_wind_speed = 999.0
    adapter._tick = 999
    for t in adapter._turbines:
        t._power_w = 1.0
    adapter.restore(snap)
    assert abs(adapter._free_wind_speed - 15.0) < 0.01
    assert adapter._tick == 100
    assert all(abs(t._power_w - 500000.0) < 0.01 for t in adapter._turbines)


def test_dam_cascade_manifest_publishes():
    m = build_dam_cascade_manifest()
    assert m.simulator.simulator_id == "dam-cascade"
    assert m.simulator.build_hash == "dam-cascade-v1.0.0"
    assert m.compute_manifest_hash() is not None
    assert len(m.signals) == 3  # level, power, total outflow
    assert len(m.commands) == 1  # gate.set
    assert m.capabilities.supports_step is True


def test_dam_cascade_adapter_steps():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = DamCascadeAdapter(build_dam_cascade_manifest(), ctx,
                                params=DamCascadeParams(n_dams=3))
    adapter.set_asset_id("cascade01")
    adapter.initialise(seed=42)
    adapter._external_inflow_m3_s = 200.0
    for d in adapter._dams:
        d._turbine_flow_m3_s = 50.0
    samples = adapter.step(1.0)
    # 3 dams * 3 samples each + 2 aggregate = 11 samples
    assert len(samples) == 11
    farm_power = [s for s in samples if s.signal_id.endswith("farm_power_w")][0]
    assert farm_power.value >= 0
    total_outflow = [s for s in samples if s.signal_id.endswith("total_outflow_m3_s")][0]
    assert total_outflow.value >= 0


def test_dam_cascade_gate_command():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = DamCascadeAdapter(build_dam_cascade_manifest(), ctx)
    adapter.set_asset_id("cascade01")
    adapter.initialise(seed=42)
    req = CommandRequest(run_id="run", command_id="gate.set",
                         target_component_ref="dam.cascade",
                         value=60.0, unit="%", effective_tick=1,
                         idempotency_key="idem-g1")
    result = adapter.apply_command(req)
    assert result.status == "applied"
    assert adapter._gate_position_pct == 60.0


def test_dam_cascade_routing():
    """Verify that outflow from dam 0 becomes inflow to dam 1 after delay."""
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = DamCascadeAdapter(build_dam_cascade_manifest(), ctx,
                                params=DamCascadeParams(n_dams=3,
                                                        routing_delay_s=2.0))
    adapter.set_asset_id("cascade01")
    adapter.initialise(seed=42)
    adapter._external_inflow_m3_s = 300.0
    for d in adapter._dams:
        d._turbine_flow_m3_s = 0.0
        d._gate_position_pct = 100.0

    # Step several times to allow routing
    for _ in range(5):
        adapter.step(1.0)

    # Dam 1 should have received some routed inflow from dam 0
    assert adapter._dams[1]._inflow_m3_s >= adapter._external_inflow_m3_s


def test_dam_cascade_snapshot_restore():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = DamCascadeAdapter(build_dam_cascade_manifest(), ctx,
                                params=DamCascadeParams(n_dams=3))
    adapter.set_asset_id("cascade01")
    adapter.initialise(seed=42)
    adapter._external_inflow_m3_s = 150.0
    adapter._tick = 200
    for d in adapter._dams:
        d._level_m = 405.0
        d._power_w = 1_000_000.0
    snap = adapter.snapshot()
    assert snap.sha256 is not None
    adapter._external_inflow_m3_s = 999.0
    adapter._tick = 999
    for d in adapter._dams:
        d._level_m = 1.0
    adapter.restore(snap)
    assert abs(adapter._external_inflow_m3_s - 150.0) < 0.01
    assert adapter._tick == 200
    assert all(abs(d._level_m - 405.0) < 0.01 for d in adapter._dams)


__all__ = []
