"""Tests for the REF-3 simulator pack + spatial scenes (extension).

Screening expectations mirror the Light project's executed trip-logic demo
cases (nominal/runaway/drift/stuck/bias). These validate the twin behaves
as designed; they do not validate reactor safety.
"""
import math

from digital_twin.simulator.adapter import BoundContext, CommandRequest
from digital_twin.simulator.packs.ref3 import (
    Ref3SimulatorAdapter, Ref3NegotiationService, build_manifest,
    drum_worth_pcm,
)
from digital_twin.negotiation.service import (
    CapabilityQuery, SubscriptionProposal, CalibrationReport,
)
from digital_twin.app.ref3_spatial import build_ref3_engine
from digital_twin.app.spatial import SchematicRenderer, Spatial3D


def _adapter():
    ctx = BoundContext(binding_id="b", manifest_hash="h",
                       tick_duration_ns=1_000_000_000, speed_factor=1.0,
                       decimation={}, unit_mode="canonical",
                       buffer_ticks=10, snapshot_interval_ticks=None)
    a = Ref3SimulatorAdapter(build_manifest(), ctx)
    a.initialise(seed=1)
    return a


def _vals(samples):
    return {s.signal_id: s.value for s in samples}


def _cmd(a, cid, value, tick=1):
    return a.apply_command(CommandRequest(
        run_id="run", command_id=cid, target_component_ref="ref3",
        value=value, unit="", effective_tick=tick, idempotency_key=None))


class _Store:
    def __init__(self, rows):
        self.rows = rows

    def value_at(self, signal_id, tick):
        v = None
        for r in self.rows:
            if r["tick"] <= tick:
                v = r.get(signal_id)
        return v


class _Cursor:
    tick = 0
    sim_time_ns = 0
    view = "schematic"


def test_ref3_manifest_publishes():
    m = build_manifest()
    assert m.simulator.simulator_id == "ref3-microreactor"
    assert m.capabilities.supports_step is True
    assert m.capabilities.supports_true_state_debug is True
    ids = {s.signal_id for s in m.signals}
    for req in ("ref3.power_fraction", "ref3.theta_deg", "ref3.Tmod_K",
                "ref3.inventory_fraction", "ref3.trip_active"):
        assert req in ids
    true_ids = [s for s in m.signals if s.classification == "true"]
    assert true_ids and all("operator" not in s.visibility_by_role
                             for s in true_ids)
    assert drum_worth_pcm(110.0) == 0.0
    assert drum_worth_pcm(180.0) == 1007.0


def test_ref3_equilibrium_no_trip():
    a = _adapter()
    for _ in range(120):
        v = _vals(a.step(1.0))
    assert v["ref3.trip_active"] == 0.0
    assert abs(v["ref3.power_fraction"] - 1.0) < 0.02
    assert abs(v["ref3.Tmod_K"] - 420.0) < 2.0


def test_ref3_runaway_trips_and_drains():
    a = _adapter()
    a.set_disturbance(500.0)
    peak, trip_tick = 0.0, None
    for t in range(1, 901):
        v = _vals(a.step(1.0))
        peak = max(peak, v["ref3.power_fraction"])
        if v["ref3.trip_active"] and trip_tick is None:
            trip_tick = t
    assert trip_tick is not None and trip_tick < 200
    assert peak < 20.0
    assert v["ref3.inventory_fraction"] < 0.75
    assert v["ref3.power_fraction"] < 0.05


def test_ref3_tc_drift_voted_out():
    a = _adapter()
    a.schedule_fault("tc_drift_a", 1, 20.0)
    for _ in range(120):
        v = _vals(a.step(1.0))
    assert v["ref3.Tmod_a"] - v["ref3.Tmod_K"] > 15.0
    assert v["ref3.trip_active"] == 0.0
    assert abs(v["ref3.Tmod_K"] - 420.0) < 2.0


def test_ref3_flux_bias_voted_out():
    a = _adapter()
    a.schedule_fault("flux_bias_a", 1, 0.3)
    for _ in range(60):
        v = _vals(a.step(1.0))
    assert v["ref3.flux_a"] > 1.25
    assert abs(v["ref3.power_fraction"] - 1.0) < 0.02
    assert v["ref3.trip_active"] == 0.0


def test_ref3_stuck_drum_freezes_theta():
    a = _adapter()
    a.schedule_fault("stuck_drum", 1, 1.0)
    _cmd(a, "drums.set_theta", 160.0)
    for _ in range(120):
        v = _vals(a.step(1.0))
    assert v["ref3.theta_deg"] == 110.0
    assert v["ref3.theta_cmd_deg"] == 160.0


def test_ref3_drum_servo_rate_limit():
    a = _adapter()
    _cmd(a, "drums.set_theta", 180.0)
    for _ in range(60):
        v = _vals(a.step(1.0))
    # 1.9 deg/min -> ~1.9 deg in 60 s (not instant)
    assert 110.0 < v["ref3.theta_deg"] < 113.0


def test_ref3_snapshot_restore_branch():
    a = _adapter()
    for _ in range(50):
        a.step(1.0)
    snap = a.snapshot()
    for _ in range(50):
        a.step(1.0)
    v_run = _vals(a.step(1.0))["ref3.power_fraction"]
    a.restore(snap)
    for _ in range(50):
        a.step(1.0)
    v_rest = _vals(a.step(1.0))["ref3.power_fraction"]
    assert math.isclose(v_run, v_rest, rel_tol=0, abs_tol=1e-12)


def test_ref3_negotiation_flow():
    svc = Ref3NegotiationService()
    q = CapabilityQuery(required_signal_classes=["observed"])
    m = svc.describe_capabilities(q)
    svc.validate_manifest(m, q)
    prop = SubscriptionProposal(
        signal_ids=["ref3.power_fraction"],
        per_signal_rate_hz={"ref3.power_fraction": 1.0},
        unit_mode="canonical", snapshot_interval_ticks=0,
        command_subset=["drums.set_theta"], buffer_ticks=10,
        backpressure_policy="drop_oldest")
    binding = svc.propose_subscription(prop)
    assert binding is not None and binding.binding_id
    svc.binding = binding
    out = svc.calibrate(CalibrationReport(
        binding_id=binding.binding_id, passed=True, per_signal={},
        probe_scenario="ref3-static", probe_seed=1,
        snapshot_restore_equivalence=True, dry_command_round_trip=True))
    assert out is not None and svc.get_calibration_passed()


def test_ref3_spatial_2d_and_3d():
    a = _adapter()
    rows = []
    for t in range(1, 121):
        v = _vals(a.step(1.0))
        v["tick"] = t
        rows.append(v)
    cursor = _Cursor()
    cursor.tick = 60
    cursor.sim_time_ns = 60 * 1_000_000_000
    engine = build_ref3_engine(cursor, store=_Store(rows))
    svg = SchematicRenderer(engine).render()
    assert svg.startswith("<svg") and "core 100%FP" in svg
    assert 'data-component-id="drum0"' in svg
    scene = Spatial3D(engine, enabled=True).render_scene()
    assert scene["available"] is True and "fallback" not in scene
    kinds = {g["kind"] for g in scene["instanced_meshes"]}
    assert {"core", "drum", "sensor", "duct", "shield"} <= kinds
    state = engine.state_at_cursor()
    core = next(c for c in state["components"] if c["component_id"] == "core")
    assert core["transform"]["colour"]  # power-driven colour resolved
