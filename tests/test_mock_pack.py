"""Tests for SIM-25: Mock/simulated simulator pack."""

from digital_twin.simulator.packs.mock import (
    MockSimulatorAdapter, build_manifest, MockNegotiationService,
    MockSimulatorParams,
)
from digital_twin.manifests.schema import CapabilityManifest
from digital_twin.simulator.adapter import BoundContext, CommandRequest
from digital_twin.negotiation.service import (
    CapabilityQuery, SubscriptionProposal, CalibrationReport,
)


def test_mock_manifest_publishes():
    m = build_manifest()
    assert m.simulator.simulator_id == "mock-simulator"
    assert m.simulator.build_hash == "mock-v1.0.0"
    assert m.compute_manifest_hash() is not None
    assert len(m.signals) == 4  # value, setpoint, feedback, true_value
    assert len(m.commands) == 2  # setpoint.set, reset
    assert m.capabilities.supports_step is True
    assert m.capabilities.supports_true_state_debug is True
    assert m.capabilities.supports_branching is True


def test_mock_signal_true_state_role_gated():
    m = build_manifest()
    true_signals = [s for s in m.signals if s.classification == "true"]
    for sig in true_signals:
        assert "operator" not in sig.visibility_by_role
        assert "engineer" in sig.visibility_by_role or "instructor" in sig.visibility_by_role


def test_mock_adapter_generates_output():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = MockSimulatorAdapter(build_manifest(), ctx)
    adapter.set_asset_id("a01")
    adapter.initialise(seed=42)
    adapter._setpoint = 200.0
    samples = adapter.step(1.0)
    assert len(samples) == 4  # value, setpoint, feedback, true_value
    value_sample = [s for s in samples if s.signal_id.endswith(".value")][0]
    assert value_sample.quality == "GOOD"
    assert value_sample.value > 100.0  # should move toward setpoint


def test_mock_setpoint_command():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = MockSimulatorAdapter(build_manifest(), ctx)
    adapter.set_asset_id("a01")
    adapter.initialise(seed=42)
    req = CommandRequest(run_id="run", command_id="setpoint.set",
                         target_component_ref="mock.asset.actuator",
                         value=300.0, unit="unit", effective_tick=1,
                         idempotency_key="idem-1")
    result = adapter.apply_command(req)
    assert result.status == "applied"
    assert result.applied_value == 300.0
    assert adapter._setpoint == 300.0


def test_mock_reset_command():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = MockSimulatorAdapter(build_manifest(), ctx)
    adapter.set_asset_id("a01")
    adapter.initialise(seed=42)
    adapter._setpoint = 500.0
    adapter._value = 500.0
    req = CommandRequest(run_id="run", command_id="reset",
                         target_component_ref="mock.asset",
                         value=1.0, unit="bool", effective_tick=1,
                         idempotency_key="idem-reset")
    result = adapter.apply_command(req)
    assert result.status == "applied"
    assert adapter._setpoint == 100.0
    assert adapter._value == 100.0


def test_mock_snapshot_restore():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = MockSimulatorAdapter(build_manifest(), ctx)
    adapter.set_asset_id("a01")
    adapter.initialise(seed=42)
    adapter._value = 250.0
    adapter._setpoint = 300.0
    adapter._tick = 42
    snap = adapter.snapshot()
    assert snap.sha256 is not None
    # Modify state
    adapter._value = 999.0
    adapter._tick = 999
    # Restore
    adapter.restore(snap)
    assert abs(adapter._value - 250.0) < 0.01
    assert adapter._tick == 42


def test_mock_fault_injection():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = MockSimulatorAdapter(build_manifest(), ctx)
    adapter.set_asset_id("a01")
    adapter.initialise(seed=42)
    adapter.schedule_fault("stuck_sensor", start_tick=5, severity=0.5)
    # Sample before fault takes effect
    adapter._wind_speed_ms = 0  # not applicable for mock
    # The fault should be in active_faults
    assert adapter._active_faults.get("stuck_sensor") == 0.5


def test_mock_negotiation_service():
    ns = MockNegotiationService()
    q = CapabilityQuery(fidelity_class="L0")
    manifest = ns.describe_capabilities(q)
    assert manifest.simulator.simulator_id == "mock-simulator"
    ns.validate_manifest(manifest, q)
    assert ns.state == "VALIDATED"

    prop = SubscriptionProposal(
        signal_ids=["mock.asset.{id}.value"],
        per_signal_rate_hz={"mock.asset.{id}.value": 1.0},
        unit_mode="canonical",
        snapshot_interval_ticks=100,
        command_subset=[],
        buffer_ticks=10,
        backpressure_policy="latest_wins",
    )
    binding = ns.propose_subscription(prop)
    assert binding.binding_id is not None
    assert ns.state == "PROVISIONAL_TEMPLATE"

    report = CalibrationReport(
        binding_id=binding.binding_id, passed=True,
        per_signal={}, probe_scenario="test", probe_seed=42,
        snapshot_restore_equivalence=True, dry_command_round_trip=True,
    )
    bound = ns.calibrate(report)
    assert ns.state == "BOUND"
    assert ns.get_calibration_passed() is True


def test_mock_calibration_failed():
    ns = MockNegotiationService()
    ns.state = "PROVISIONAL_TEMPLATE"
    report = CalibrationReport(
        binding_id="test", passed=False,
        per_signal={}, probe_scenario="test", probe_seed=42,
        snapshot_restore_equivalence=False, dry_command_round_trip=False,
    )
    try:
        ns.calibrate(report)
        assert False, "should have raised"
    except Exception as e:
        assert "CALIBRATION_FAILED" in str(e)
    assert ns.state == "FAILED"


def test_mock_drift_mode():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = MockSimulatorAdapter(build_manifest(), ctx,
                                   params=MockSimulatorParams(
                                       base_value=100.0, drift_rate=10.0),
                                   drift_mode=True)
    adapter.set_asset_id("a01")
    adapter.initialise(seed=42)
    adapter.enable_calibration_mode()
    adapter._setpoint = 100.0
    # Step multiple times to accumulate drift
    for _ in range(10):
        adapter.step(1.0)
    # Value should have drifted from base
    assert adapter._value != 100.0


def test_mock_disturbance():
    ctx = BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )
    adapter = MockSimulatorAdapter(build_manifest(), ctx)
    adapter.set_asset_id("a01")
    adapter.initialise(seed=42)
    adapter._setpoint = 100.0
    adapter._value = 100.0
    adapter.set_disturbance(50.0)
    samples = adapter.step(1.0)
    # Value should be affected by disturbance (observed value)
    value_sample = [s for s in samples if s.signal_id.endswith(".value")][0]
    assert value_sample.value > 100.0


__all__ = []
