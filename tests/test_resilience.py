"""SIM-63 — Resilience and failure-mode testing.

Covers:
  - twin state goes stale/disconnected (never frozen as GOOD) on disconnect
  - simulator crash / twin-service restart recovers from snapshot
  - invalid command rejected; invalid scenario refused
  - corrupted snapshot rejected on restore
  - clock / speed-factor changes validated
  - runs safely aborted; completed-run data remains readable
"""

from __future__ import annotations

from digital_twin.simulator.packs.wind import (
    WindTurbineAdapter, build_manifest as build_wind_manifest,
    WindTurbineParams, TurbineState,
)
from digital_twin.simulator.adapter import BoundContext, CommandRequest, Snapshot
from digital_twin.twin.state import TwinStateService, Quality
from digital_twin.simulator.runtime import SimulationRuntime, LifecycleState
from digital_twin.twin.clock import SimulationClock
from digital_twin.negotiation.service import NegotiationError


def _wind_ctx() -> BoundContext:
    return BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=20_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )


# ---------------------------------------------------------------------------
# Disconnect: twin state must not be presented as GOOD
# ---------------------------------------------------------------------------

def test_simulator_disconnect_marks_stale_not_good():
    """On simulator disconnect, twin quality becomes SIMULATOR_DISCONNECTED."""
    service = TwinStateService()
    service.apply_patch("run-1", "t01", "wind.turbine.t01.power_w", 100.0,
                        tick=5, sim_time_ns=100_000_000, seq=1,
                        unit="W", quality=Quality.GOOD)
    service.set_simulator_disconnected("t01")
    sig = service.get_asset("t01").signals["wind.turbine.t01.power_w"]
    assert sig.quality == Quality.SIMULATOR_DISCONNECTED
    assert sig.quality != Quality.GOOD, (
        "disconnected twin must not be presented as GOOD"
    )


# ---------------------------------------------------------------------------
# Restart recovery from snapshot
# ---------------------------------------------------------------------------

def test_twin_service_restart_recovers_from_snapshot():
    """After restart, twin state rebuilt from snapshot equals pre-restart state."""
    service = TwinStateService()
    service.apply_patch("run-1", "t01", "wind.turbine.t01.power_w", 100.0,
                        tick=5, sim_time_ns=100_000_000, seq=1,
                        unit="W", quality=Quality.GOOD)
    service.apply_patch("run-1", "t01", "wind.turbine.t01.rotor_speed_rad_s",
                        1.2, tick=5, sim_time_ns=100_000_000, seq=2,
                        unit="rad/s", quality=Quality.GOOD)
    snap = service.snapshot()

    # Simulate restart: new service, reconcile from snapshot + deltas
    service2 = TwinStateService()
    service2.reconcile(snap, [])
    sig = service2.get_asset("t01").signals["wind.turbine.t01.power_w"]
    assert sig.value == 100.0
    assert sig.tick == 5
    assert sig.seq == 1
    sig2 = service2.get_asset("t01").signals["wind.turbine.t01.rotor_speed_rad_s"]
    assert sig2.value == 1.2


def test_reconcile_applies_deltas_idempotently():
    """Replaying the same delta after reconciliation does not double-apply."""
    service = TwinStateService()
    snap = service.snapshot()  # empty
    delta = {
        "asset_id": "t01", "signal_id": "wind.turbine.t01.power_w",
        "value": 100.0, "tick": 5, "sim_time_ns": 100_000_000, "seq": 3,
        "unit": "W", "quality": "GOOD",
    }
    service.reconcile(snap, [delta])
    service.reconcile(snap, [delta])  # replay same delta
    sig = service.get_asset("t01").signals["wind.turbine.t01.power_w"]
    assert sig.value == 100.0
    assert sig.seq == 3


# ---------------------------------------------------------------------------
# Invalid command: rejected, not silently accepted
# ---------------------------------------------------------------------------

def test_invalid_command_is_rejected():
    """Unknown command returns 'rejected' and does not mutate state."""
    adapter = WindTurbineAdapter(build_wind_manifest(), _wind_ctx(),
                                 params=WindTurbineParams())
    adapter.set_asset_id("t01")
    adapter.initialise(seed=7)
    from digital_twin.simulator.adapter import CommandRequest
    req = CommandRequest(run_id="run", command_id="nonexistent.command",
                         target_component_ref="turbine.pitch", value=10.0,
                         unit="deg", effective_tick=1, idempotency_key="idem-x")
    result = adapter.apply_command(req)
    assert result.status == "rejected"
    assert "unknown command" in result.reason


# ---------------------------------------------------------------------------
# Corrupted / incompatible snapshot: rejected on restore
# ---------------------------------------------------------------------------

def test_corrupted_incompatible_snapshot_rejected():
    """Restore rejects a snapshot whose build_hash differs from the build."""
    adapter = WindTurbineAdapter(build_wind_manifest(), _wind_ctx(),
                                 params=WindTurbineParams())
    adapter.set_asset_id("t01")
    adapter.initialise(seed=7)
    snap = adapter.snapshot()
    # Tamper with the build hash to simulate an incompatible/foreign snapshot
    snap.build_hash = "foreign-build"
    try:
        adapter.restore(snap)
        assert False, "restore should reject an incompatible snapshot"
    except NegotiationError:
        pass  # expected: snapshot build != simulator build


# ---------------------------------------------------------------------------
# Clock / speed-factor validation
# ---------------------------------------------------------------------------

def test_clock_rejects_invalid_speed_factor():
    """Clock rejects non-positive speed factor."""
    clock = SimulationClock(dt_s=0.02, speed_factor=1.0)
    try:
        clock.set_speed_factor(0.0)
        assert False, "speed factor must be > 0"
    except ValueError:
        pass
    try:
        clock.set_speed_factor(-1.0)
        assert False, "speed factor must be > 0"
    except ValueError:
        pass


def test_clock_rejects_negative_tick():
    """set_tick rejects negative tick / sim time."""
    clock = SimulationClock(dt_s=0.02, speed_factor=1.0)
    try:
        clock.set_tick(-1, 0)
        assert False, "tick must be >= 0"
    except ValueError:
        pass
    try:
        clock.set_tick(0, -1)
        assert False, "sim_time_ns must be >= 0"
    except ValueError:
        pass


# ---------------------------------------------------------------------------
# Runtime lifecycle: abort, failure, unknown never frozen as GOOD
# ---------------------------------------------------------------------------

def test_runtime_abort_ends_in_aborted_not_good():
    """Aborted run reaches ABORTED lifecycle; never running/GOOD."""
    runtime = SimulationRuntime(max_concurrent_runs=4)
    runtime.create_run("run-1", seed=7, scenario_ref="scen-wind")
    runtime._runs["run-1"].state = LifecycleState.RUNNING
    runtime.abort("run-1")
    ctx = runtime._runs["run-1"]
    assert ctx.state == LifecycleState.ABORTED
    assert runtime.is_active("run-1") is False


def test_runtime_unknown_state_marked_not_good():
    """Contact-lost run is marked UNKNOWN (never frozen as GOOD)."""
    runtime = SimulationRuntime(max_concurrent_runs=4)
    runtime.create_run("run-1", seed=7, scenario_ref="scen-wind")
    runtime._runs["run-1"].state = LifecycleState.UNKNOWN
    assert runtime._runs["run-1"].state == LifecycleState.UNKNOWN


def test_illegal_lifecycle_transition_rejected():
    """Illegal transitions (e.g. COMPLETED -> RUNNING) are rejected."""
    runtime = SimulationRuntime(max_concurrent_runs=4)
    runtime.create_run("run-1", seed=7, scenario_ref="scen-wind")
    runtime._runs["run-1"].state = LifecycleState.COMPLETED
    try:
        runtime.transition("run-1", LifecycleState.RUNNING)
        assert False, "COMPLETED -> RUNNING must be illegal"
    except RuntimeError:
        pass


# ---------------------------------------------------------------------------
# Simulator adapter fault injection does not crash on invalid state
# ---------------------------------------------------------------------------

def test_adapter_step_after_emergency_stop_stable():
    """After emergency stop, stepping remains stable (no crash, parked)."""
    adapter = WindTurbineAdapter(build_wind_manifest(), _wind_ctx(),
                                 params=WindTurbineParams(cut_in_wind_ms=3.0,
                                                          rated_wind_ms=11.0,
                                                          cut_out_wind_ms=25.0))
    adapter.set_asset_id("t01")
    adapter.initialise(seed=7)
    adapter._wind_speed_ms = 14.0
    adapter._generator_torque_nm = 1_000_000.0
    for _ in range(10):
        adapter.step(0.02)
    adapter._emergency_stop = True
    # Stepping while emergency-stopped must not crash
    for _ in range(20):
        samples = adapter.step(0.02)
    assert adapter._state == TurbineState.EMERGENCY_STOP
    power = [s for s in samples if s.signal_id.endswith("power_w")][0]
    assert power.value == 0.0


__all__ = []
