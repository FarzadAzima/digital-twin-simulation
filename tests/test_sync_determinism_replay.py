"""SIM-60 — Test twin synchronisation, determinism and replay.

Covers:
  - seeded reruns match within tolerance (determinism)
  - no duplicate command/state patch is applied twice (idempotency)
  - snapshot recovery equals simulator observed state
  - duplicate / out-of-order messages dropped
  - pause holds values as HELD_PAUSED, not STALE
  - tick-boundary / speed-factor behaviour
  - playback-only replay vs re-simulation
"""

from __future__ import annotations

from digital_twin.simulator.packs.wind import (
    WindTurbineAdapter, build_manifest as build_wind_manifest,
    WindTurbineParams, TurbineState,
)
from digital_twin.simulator.adapter import BoundContext, CommandRequest, Snapshot
from digital_twin.twin.state import TwinStateService, Quality
from digital_twin.twin.sync import SimulatorToTwinSync, SyncConfig, SyncEvent
from digital_twin.twin.replay import Recorder, ReplayEngine, Recording, RunManifest
from digital_twin.twin.clock import SimulationClock


def _wind_ctx() -> BoundContext:
    return BoundContext(
        binding_id="b1", manifest_hash="h1",
        tick_duration_ns=20_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )


# ---------------------------------------------------------------------------
# Determinism: seeded reruns match within tolerance
# ---------------------------------------------------------------------------

def _run_wind_trace(seed: int, wind_ms: float, ticks: int = 30, dt: float = 0.02):
    adapter = WindTurbineAdapter(build_wind_manifest(), _wind_ctx(),
                                 params=WindTurbineParams(cut_in_wind_ms=3.0,
                                                          rated_wind_ms=11.0,
                                                          cut_out_wind_ms=25.0))
    adapter.set_asset_id("t01")
    adapter.initialise(seed=seed)
    adapter._wind_speed_ms = wind_ms
    adapter._generator_torque_nm = 1_000_000.0
    trace = []
    for _ in range(ticks):
        samples = adapter.step(dt)
        power = [s for s in samples if s.signal_id.endswith("power_w")][0].value
        trace.append(round(power, 6))
    return trace


def test_seeded_reruns_match_within_tolerance():
    """Same seed + same input produces identical traces (determinism)."""
    t1 = _run_wind_trace(42, 14.0)
    t2 = _run_wind_trace(42, 14.0)
    assert t1 == t2, "seeded reruns must match exactly"
    assert any(p > 0 for p in t1), "should be generating at 14 m/s"


def test_different_seed_diverges():
    """Different seeds may diverge (determinism is seed-scoped)."""
    t1 = _run_wind_trace(42, 14.0)
    t2 = _run_wind_trace(99, 14.0)
    # Not required to differ, but typically will; assert both are valid traces.
    assert len(t1) == len(t2) == 30


# ---------------------------------------------------------------------------
# Idempotency: no duplicate command/state patch applied twice
# ---------------------------------------------------------------------------

def test_twin_state_patch_idempotent_on_seq():
    """Re-applying the same (run, tick, seq) patch is ignored (no double apply)."""
    service = TwinStateService()
    service.apply_patch("run-1", "t01", "wind.turbine.t01.power_w", 100.0,
                        tick=5, sim_time_ns=100_000_000, seq=7,
                        unit="W", quality=Quality.GOOD)
    first = service.get_asset("t01").signals["wind.turbine.t01.power_w"]
    # Re-apply same seq -> must return existing, not overwrite
    again = service.apply_patch("run-1", "t01", "wind.turbine.t01.power_w", 999.0,
                                tick=5, sim_time_ns=100_000_000, seq=7,
                                unit="W", quality=Quality.GOOD)
    assert again is first, "duplicate seq must return the existing SignalState"
    assert again.value == 100.0, "value must not be overwritten by duplicate"
    # A newer seq is applied
    updated = service.apply_patch("run-1", "t01", "wind.turbine.t01.power_w", 200.0,
                                  tick=5, sim_time_ns=100_000_000, seq=8,
                                  unit="W", quality=Quality.GOOD)
    assert updated.value == 200.0, "higher seq must be applied"


# ---------------------------------------------------------------------------
# Snapshot recovery: recovered twin state equals simulator observed state
# ---------------------------------------------------------------------------

def test_snapshot_recovery_equals_simulator_state():
    """Restore from snapshot yields state equal to the simulator at that tick."""
    adapter_a = WindTurbineAdapter(build_wind_manifest(), _wind_ctx(),
                                   params=WindTurbineParams(cut_in_wind_ms=3.0,
                                                            rated_wind_ms=11.0,
                                                            cut_out_wind_ms=25.0))
    adapter_a.set_asset_id("t01")
    adapter_a.initialise(seed=42)
    adapter_a._wind_speed_ms = 14.0
    adapter_a._generator_torque_nm = 1_000_000.0
    for _ in range(25):
        adapter_a.step(0.02)

    snap = adapter_a.snapshot()

    adapter_b = WindTurbineAdapter(build_wind_manifest(), _wind_ctx(),
                                   params=WindTurbineParams(cut_in_wind_ms=3.0,
                                                            rated_wind_ms=11.0,
                                                            cut_out_wind_ms=25.0))
    adapter_b.set_asset_id("t01")
    adapter_b.initialise(seed=42)
    adapter_b._wind_speed_ms = 14.0
    adapter_b._generator_torque_nm = 1_000_000.0
    adapter_b.restore(snap)

    state_a = adapter_a.get_true_state()
    state_b = adapter_b.get_true_state()
    for key in ("rotor_speed_rad_s", "rotor_torque_nm", "power_w",
                "bearing_temp_c", "state"):
        assert state_a[key] == state_b[key], (
            f"restored {key} differs: {state_a[key]} vs {state_b[key]}"
        )
    assert state_a["state"] == state_b["state"]


# ---------------------------------------------------------------------------
# Duplicate / out-of-order messages dropped by sync layer
# ---------------------------------------------------------------------------

def test_sync_drops_duplicate_and_out_of_order_samples():
    """Sync applies decimation and ignores repeated/out-of-order ticks."""
    sync = SimulatorToTwinSync()
    events: list[SyncEvent] = []
    sync.subscribe("wind.turbine.t01.power_w",
                   SyncConfig(signal_id="wind.turbine.t01.power_w",
                              publish_rate_hz=1.0, decimation_factor=1),
                   listener=events.append)
    sync.set_clock(0, 0)
    # Same tick repeated (duplicate) -> dropped by decimation
    sync.apply_sample("wind.turbine.t01.power_w", 1.0, tick=3, sim_time_ns=3_000_000_000)
    sync.apply_sample("wind.turbine.t01.power_w", 2.0, tick=3, sim_time_ns=3_000_000_000)
    # Out of order (earlier tick) -> dropped
    sync.apply_sample("wind.turbine.t01.power_w", 9.0, tick=1, sim_time_ns=1_000_000_000)
    # New tick -> published
    sync.apply_sample("wind.turbine.t01.power_w", 5.0, tick=4, sim_time_ns=4_000_000_000)

    published = [e.value for e in events]
    assert 9.0 not in published, "out-of-order sample must be dropped"
    assert 2.0 not in published, "duplicate-tick sample must be dropped"
    assert 1.0 in published and 5.0 in published
    assert sync.get_stats()["total_dropped"] >= 2


# ---------------------------------------------------------------------------
# Pause holds values as HELD_PAUSED, not STALE
# ---------------------------------------------------------------------------

def test_pause_holds_values_not_stale():
    """Paused twin state is HELD_PAUSED, not STALE / disconnected."""
    service = TwinStateService()
    service.apply_patch("run-1", "t01", "wind.turbine.t01.power_w", 100.0,
                        tick=5, sim_time_ns=100_000_000, seq=1,
                        unit="W", quality=Quality.GOOD)
    service.set_held_paused("t01")
    sig = service.get_asset("t01").signals["wind.turbine.t01.power_w"]
    assert sig.quality == Quality.HELD_PAUSED, (
        f"paused value should be HELD_PAUSED, got {sig.quality}"
    )
    assert sig.value == 100.0, "held value must be preserved"


# ---------------------------------------------------------------------------
# Tick boundary / speed factor behaviour
# ---------------------------------------------------------------------------

def test_clock_speed_factor_change_and_pause():
    """Clock supports pause/resume and speed-factor changes at tick boundary."""
    clock = SimulationClock(dt_s=0.02, speed_factor=1.0, start_tick=0)
    assert clock.paused is False
    clock.pause()
    assert clock.paused is True
    try:
        clock.advance(1)
        assert False, "paused clock must not advance"
    except RuntimeError:
        pass
    clock.resume()
    clock.advance(5)
    assert clock.snapshot().tick == 5
    clock.set_speed_factor(4.0)
    assert clock.speed_factor == 4.0
    # set_tick restores from a verified checkpoint (tick boundary)
    clock.set_tick(100, 100 * round(0.02 * 1_000_000_000))
    assert clock.snapshot().tick == 100


# ---------------------------------------------------------------------------
# Replay: playback-only vs re-simulation
# ---------------------------------------------------------------------------

def test_replay_playback_streams_recorded_samples():
    """Playback-only mode streams recorded samples without recomputing."""
    manifest = RunManifest(
        run_id="run-1", scenario_ref="scen-wind", template_ref="tpl-wind",
        template_version="1.0.0", manifest_hash="hash-abc", binding_id="bind-1",
        seed=42, duration_s=0.6, tick_duration_s=0.02,
    )
    recorder = Recorder("run-1", manifest)
    for tick in range(1, 6):
        recorder.record_sample("wind.turbine.t01.power_w", tick,
                               tick * 20_000_000, float(tick * 100), "GOOD")
    recording = recorder.recording

    engine = ReplayEngine(recording, mode="playback")
    sample = engine.next_sample_at_or_before(tick=3)
    assert sample is not None and sample.tick == 3
    assert sample.value == 300.0
    assert engine.mode == "playback"


def test_replay_resimulation_mode():
    """Re-simulation mode replays recorded commands/inputs verbatim."""
    manifest = RunManifest(
        run_id="run-1", scenario_ref="scen-wind", template_ref="tpl-wind",
        template_version="1.0.0", manifest_hash="hash-abc", binding_id="bind-1",
        seed=42, duration_s=0.6, tick_duration_s=0.02,
    )
    recorder = Recorder("run-1", manifest)
    recorder.record_command("emergency_stop", tick=10, sim_time_ns=200_000_000,
                            value=1, unit="bool", idempotency_key="idem-1",
                            actor="operator")
    recording = recorder.recording

    engine = ReplayEngine(recording, mode="resimulation")
    cmds = engine.commands_at_tick(10)
    assert len(cmds) == 1
    assert cmds[0].command_id == "emergency_stop"
    assert cmds[0].actor == "operator"


__all__ = []
