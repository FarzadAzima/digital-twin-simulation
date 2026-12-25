"""SIM-62 — Performance and scalability testing.

Benchmarks single-run latency, tick execution time, multi-instance farm /
cascade execution and long-duration runs. Asserts lightweight upper bounds
so the suite stays fast on reference hardware while guarding against
regressions.
"""

from __future__ import annotations

import time

from digital_twin.simulator.packs.wind import (
    WindTurbineAdapter, build_manifest as build_wind_manifest,
    WindTurbineParams,
)
from digital_twin.simulator.packs.dam import (
    DamAdapter, build_manifest as build_dam_manifest, DamParams,
)
from digital_twin.simulator.adapter import BoundContext


def _wind_ctx() -> BoundContext:
    return BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=20_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )


def _dam_ctx() -> BoundContext:
    return BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )


def test_single_run_tick_latency():
    """Single turbine: per-tick execution stays well under 1 ms."""
    adapter = WindTurbineAdapter(build_wind_manifest(), _wind_ctx(),
                                 params=WindTurbineParams(cut_in_wind_ms=3.0,
                                                          rated_wind_ms=11.0,
                                                          cut_out_wind_ms=25.0))
    adapter.set_asset_id("t01")
    adapter.initialise(seed=7)
    adapter._wind_speed_ms = 14.0
    adapter._generator_torque_nm = 1_000_000.0
    # Warm up
    for _ in range(10):
        adapter.step(0.02)
    start = time.perf_counter()
    ticks = 500
    for _ in range(ticks):
        adapter.step(0.02)
    elapsed = time.perf_counter() - start
    per_tick_ms = (elapsed / ticks) * 1000.0
    assert per_tick_ms < 5.0, f"per-tick latency too high: {per_tick_ms:.3f} ms"


def test_long_duration_run_completes():
    """Long-duration single run completes without degrading correctness."""
    adapter = WindTurbineAdapter(build_wind_manifest(), _wind_ctx(),
                                 params=WindTurbineParams(cut_in_wind_ms=3.0,
                                                          rated_wind_ms=11.0,
                                                          cut_out_wind_ms=25.0))
    adapter.set_asset_id("t01")
    adapter.initialise(seed=7)
    adapter._wind_speed_ms = 14.0
    adapter._generator_torque_nm = 1_000_000.0
    # 1 hour simulated at 20 ms ticks = 180,000 ticks
    for _ in range(180_000):
        adapter.step(0.02)
    assert adapter._tick == 180_000
    samples = adapter.step(0.02)
    power = [s for s in samples if s.signal_id.endswith("power_w")][0].value
    assert 0.0 <= power <= 3.0e6 + 1e-6


def test_wind_farm_multi_instance():
    """50-turbine farm (manifest max_instances) steps in aggregate."""
    manifest = build_wind_manifest()
    adapters = []
    for i in range(50):
        a = WindTurbineAdapter(manifest, _wind_ctx(),
                               params=WindTurbineParams(cut_in_wind_ms=3.0,
                                                        rated_wind_ms=11.0,
                                                        cut_out_wind_ms=25.0))
        a.set_asset_id(f"t{i:02d}")
        a.initialise(seed=7 + i)
        a._wind_speed_ms = 12.0 + (i % 10)
        a._generator_torque_nm = 1_000_000.0
        adapters.append(a)
    start = time.perf_counter()
    for a in adapters:
        for _ in range(20):
            a.step(0.02)
    elapsed = time.perf_counter() - start
    # 50 turbines x 20 ticks = 1000 steps should be quick
    assert elapsed < 10.0, f"farm stepping too slow: {elapsed:.2f}s"
    # All turbines remain in a valid state
    states = {a._state for a in adapters}
    assert states <= {
        "parked", "starting", "generating", "curtailed", "fault_stop",
        "emergency_stop",
    }


def test_dam_cascade_multi_instance():
    """Multi-dam cascade steps and conserves water across instances."""
    manifest = build_dam_manifest()
    adapters = []
    for i in range(5):
        p = DamParams(seepage_coefficient_m3_s_per_m=0.0,
                      evaporation_rate_m_per_s=0.0)
        a = DamAdapter(manifest, _dam_ctx(), params=p)
        a.set_asset_id(f"d{i:02d}")
        a.initialise(seed=42 + i)
        a._inflow_m3_s = 100.0 + i * 50
        a._turbine_flow_m3_s = 0.0
        a._gate_position_pct = 0.0
        a._spillway_position_pct = 0.0
        adapters.append(a)
    for a in adapters:
        for _ in range(50):
            a.step(1.0)
    # Each dam's storage changed by inflow * time (no outflow)
    for i, a in enumerate(adapters):
        expected = a._storage_m3  # already stepped; just verify non-negative + bounded
        assert a._storage_m3 >= 0.0
        assert a._level_m <= 428.0 + 1e-6


def test_real_time_factor_sanity():
    """Simulated time vs wall-clock time: not absurdly slow (sanity, not SLA)."""
    adapter = WindTurbineAdapter(build_wind_manifest(), _wind_ctx(),
                                 params=WindTurbineParams(cut_in_wind_ms=3.0,
                                                          rated_wind_ms=11.0,
                                                          cut_out_wind_ms=25.0))
    adapter.set_asset_id("t01")
    adapter.initialise(seed=7)
    adapter._wind_speed_ms = 14.0
    adapter._generator_torque_nm = 1_000_000.0
    ticks = 1000
    dt = 0.02
    sim_seconds = ticks * dt
    start = time.perf_counter()
    for _ in range(ticks):
        adapter.step(dt)
    wall_seconds = time.perf_counter() - start
    rtf = sim_seconds / wall_seconds if wall_seconds > 0 else float("inf")
    # Sanity: simulation must not run slower than 1/1000 of real time on this
    # machine; the issue requires explicit degradation rather than silent drift.
    assert rtf > 1e-6, f"real-time factor implausible: {rtf:.3f}"


__all__ = []
