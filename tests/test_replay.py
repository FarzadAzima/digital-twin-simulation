"""Tests for SIM-41: Recording and faithful replay."""

from digital_twin.twin.replay import (
    Recorder, ReplayEngine, RunManifest, Recording, ReplayMode,
)


def test_recorder_captures_sample_command_event():
    manifest = RunManifest(
        run_id="run-1", scenario_ref="scen-1", template_ref="wind-turbine",
        template_version="1.0.0", manifest_hash="abc123", binding_id="bind-1",
        seed=42, duration_s=3600.0, tick_duration_s=0.01,
    )
    rec = Recorder("run-1", manifest)
    rec.record_sample("rotor.speed", tick=10, sim_time_ns=100_000_000,
                      value=120.5, quality="GOOD")
    rec.record_command("cmd-1", tick=10, sim_time_ns=100_000_000,
                       value=15.0, unit="deg", idempotency_key="idem-1",
                       actor="op1")
    rec.record_event(tick=10, sim_time_ns=100_000_000,
                     event_type="alarm", payload={"alarm_id": "temp.high"})
    rec.set_final_kpis({"energy": 5000.0})

    d = rec.to_dict()
    assert d["manifest"]["run_id"] == "run-1"
    assert d["manifest"]["binding_id"] == "bind-1"
    assert len(d["samples"]) == 1
    assert d["samples"][0]["signal_id"] == "rotor.speed"
    assert d["samples"][0]["value"] == 120.5
    assert len(d["commands"]) == 1
    assert d["commands"][0]["idempotency_key"] == "idem-1"
    assert len(d["events"]) == 1
    assert d["final_kpis"]["energy"] == 5000.0


def test_replay_time_travel_last_sample_at_or_before():
    manifest = RunManifest(
        run_id="run-1", scenario_ref="scen-1", template_ref="wind-turbine",
        template_version="1.0.0", manifest_hash="abc123", binding_id="bind-1",
        seed=42, duration_s=3600.0, tick_duration_s=0.01,
    )
    rec = Recorder("run-1", manifest)
    rec.record_sample("sig1", tick=5, sim_time_ns=50_000_000, value=10.0, quality="GOOD")
    rec.record_sample("sig1", tick=10, sim_time_ns=100_000_000, value=20.0, quality="GOOD")
    rec.record_sample("sig1", tick=15, sim_time_ns=150_000_000, value=30.0, quality="GOOD")

    engine = ReplayEngine(recording=rec.recording, mode="playback")
    # At tick 7 → last sample at or before is tick 5
    s = engine.next_sample_at_or_before(7)
    assert s is not None and s.tick == 5 and s.value == 10.0
    # At tick 10 → tick 10
    s = engine.next_sample_at_or_before(10)
    assert s.tick == 10 and s.value == 20.0
    # Before any sample → None
    s = engine.next_sample_at_or_before(1)
    assert s is None


def test_replay_samples_in_range():
    manifest = RunManifest(
        run_id="run-1", scenario_ref="scen-1", template_ref="wind-turbine",
        template_version="1.0.0", manifest_hash="abc123", binding_id="bind-1",
        seed=42, duration_s=3600.0, tick_duration_s=0.01,
    )
    rec = Recorder("run-1", manifest)
    for t in [5, 10, 15, 20, 25]:
        rec.record_sample("sig1", tick=t, sim_time_ns=t * 10_000_000,
                          value=float(t), quality="GOOD")

    engine = ReplayEngine(recording=rec.recording, mode="playback")
    rng = engine.samples_in_range(tick_from=10, tick_to=20)
    assert len(rng) == 3  # ticks 10, 15, 20
    assert [s.tick for s in rng] == [10, 15, 20]


def test_replay_commands_at_tick():
    manifest = RunManifest(
        run_id="run-1", scenario_ref="scen-1", template_ref="wind-turbine",
        template_version="1.0.0", manifest_hash="abc123", binding_id="bind-1",
        seed=42, duration_s=3600.0, tick_duration_s=0.01,
    )
    rec = Recorder("run-1", manifest)
    rec.record_command("cmd-1", tick=10, sim_time_ns=100_000_000,
                       value=15.0, unit="deg", idempotency_key="idem-1")
    rec.record_command("cmd-2", tick=10, sim_time_ns=100_000_000,
                       value=5.0, unit="deg", idempotency_key="idem-2")
    rec.record_command("cmd-3", tick=20, sim_time_ns=200_000_000,
                       value=10.0, unit="deg", idempotency_key="idem-3")

    engine = ReplayEngine(recording=rec.recording, mode="playback")
    cmds = engine.commands_at_tick(10)
    assert len(cmds) == 2
    cmds20 = engine.commands_at_tick(20)
    assert len(cmds20) == 1
