"""Tests for SIM-28/29: Dam/hydro physics pack."""

from digital_twin.simulator.packs.dam import (
    DamAdapter, build_manifest, DamParams,
)
from digital_twin.simulator.adapter import BoundContext, CommandRequest


def test_dam_manifest_publishes():
    m = build_manifest()
    assert m.simulator.simulator_id == "dam-hydro"
    assert m.simulator.build_hash == "dam-v1.0.0"
    assert m.compute_manifest_hash() is not None
    assert len(m.signals) == 15  # 13 observed/feedback/environment + 2 true
    assert len(m.commands) == 3  # gate, spillway, turbine
    assert m.capabilities.supports_step is True
    assert m.checkpoint.snapshot_support == "full"


def test_dam_signal_datum_declared():
    m = build_manifest()
    level_sig = [s for s in m.signals if s.signal_id.endswith("level_m")][0]
    assert level_sig.datum is not None
    assert level_sig.datum["datum_elevation_m"] == 350.0


def test_dam_true_state_role_gated():
    m = build_manifest()
    true_signals = [s for s in m.signals if s.classification == "true"]
    for sig in true_signals:
        assert "operator" not in sig.visibility_by_role


def test_dam_mass_balance_conserves_water():
    """With zero outflow, storage change should equal inflow."""
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = DamAdapter(build_manifest(), ctx,
                         params=DamParams(seepage_coefficient_m3_s_per_m=0.0,
                                          evaporation_rate_m_per_s=0.0))
    adapter.set_asset_id("d01")
    adapter.initialise(seed=42)
    adapter._inflow_m3_s = 100.0
    adapter._turbine_flow_m3_s = 0.0
    adapter._gate_position_pct = 0.0
    initial_storage = adapter._storage_m3
    # Step 10 seconds with 100 m3/s inflow, no outflow
    for _ in range(10):
        adapter.step(1.0)
    expected_storage = initial_storage + 100.0 * 10 * 1.0
    assert abs(adapter._storage_m3 - expected_storage) < 1.0


def test_dam_gate_command_rate_limited():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = DamAdapter(build_manifest(), ctx)
    adapter.set_asset_id("d01")
    adapter.initialise(seed=42)
    # Command gate from 50 to 100 in one tick — rate limited to 2%/s * 1s = 2%
    req = CommandRequest(run_id="run", command_id="gate.set",
                         target_component_ref="dam.gate", value=100.0,
                         unit="%", effective_tick=1, idempotency_key="idem-g1")
    result = adapter.apply_command(req)
    assert result.status == "applied"
    assert result.applied_value <= 52.0 + 1e-9  # 50 + 2% max step


def test_dam_snapshot_restore():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = DamAdapter(build_manifest(), ctx)
    adapter.set_asset_id("d01")
    adapter.initialise(seed=42)
    adapter._level_m = 405.0
    adapter._tick = 250
    snap = adapter.snapshot()
    assert snap.sha256 is not None
    # Modify state
    adapter._level_m = 999.0
    adapter._tick = 999
    # Restore
    adapter.restore(snap)
    assert adapter._level_m == 405.0
    assert adapter._tick == 250


def test_dam_power_zero_when_no_head():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = DamAdapter(build_manifest(), ctx,
                         params=DamParams())
    adapter.set_asset_id("d01")
    adapter.initialise(seed=42)
    # Set downstream level equal to reservoir level (zero head)
    adapter._level_m = 400.0
    adapter._downstream_level_m = 400.0
    adapter._turbine_flow_m3_s = 100.0
    adapter.step(1.0)
    # Power should be zero when head is zero
    assert adapter._power_w == 0.0


__all__ = []
