"""Tests for SIM-33: Simulator-to-twin synchronisation."""

from digital_twin.twin.sync import (
    SimulatorToTwinSync,
    SyncConfig,
    SyncEvent,
    SyncState,
)


def test_subscribe_and_apply():
    sync = SimulatorToTwinSync()
    config = SyncConfig(signal_id="sig1", publish_rate_hz=10.0, decimation_factor=1)
    sync.subscribe("sig1", config)

    sync.apply_sample("sig1", 42.0, tick=1, sim_time_ns=1_000_000_000, quality="GOOD")

    state = sync.get_state("sig1")
    assert state is not None
    assert state.last_value == 42.0
    assert state.last_tick == 1
    assert state.last_quality == "GOOD"


def test_decimation():
    sync = SimulatorToTwinSync()
    config = SyncConfig(signal_id="sig1", publish_rate_hz=10.0, decimation_factor=3)
    sync.subscribe("sig1", config)

    # Apply 5 samples - only every 3rd should be published
    events = []
    sync._listeners.append(lambda e: events.append(e))

    sync.apply_sample("sig1", 1.0, tick=1, sim_time_ns=1_000_000_000, quality="GOOD")  # tick 1, publish (first)
    sync.apply_sample("sig1", 2.0, tick=2, sim_time_ns=2_000_000_000, quality="GOOD")  # tick 2, drop (1 < 3)
    sync.apply_sample("sig1", 3.0, tick=3, sim_time_ns=3_000_000_000, quality="GOOD")  # tick 3, drop (1 < 3)
    sync.apply_sample("sig1", 4.0, tick=4, sim_time_ns=4_000_000_000, quality="GOOD")  # tick 4, publish (3 >= 3)

    assert len(events) == 2
    assert events[0].value == 1.0
    assert events[1].value == 4.0


def test_snapshot_and_reconcile():
    sync = SimulatorToTwinSync()
    config = SyncConfig(signal_id="sig1", publish_rate_hz=10.0, decimation_factor=1)
    sync.subscribe("sig1", config)

    sync.apply_sample("sig1", 42.0, tick=5, sim_time_ns=5_000_000_000, quality="GOOD")

    snap = sync.snapshot()
    assert snap["tick"] == 5
    assert "sig1" in snap["states"]
    assert snap["states"]["sig1"]["value"] == 42.0

    # Modify state then reconcile
    sync.apply_sample("sig1", 99.0, tick=10, sim_time_ns=10_000_000_000, quality="GOOD")
    assert sync.get_state("sig1").last_value == 99.0

    sync.reconcile(snap)
    state = sync.get_state("sig1")
    assert state.last_value == 42.0
    assert state.last_tick == 5


def test_unsubscribe():
    sync = SimulatorToTwinSync()
    config = SyncConfig(signal_id="sig1", publish_rate_hz=10.0, decimation_factor=1)
    sync.subscribe("sig1", config)
    sync.apply_sample("sig1", 1.0, tick=1, sim_time_ns=1_000_000_000, quality="GOOD")

    sync.unsubscribe("sig1")
    assert sync.get_state("sig1") is None

    # Applying after unsubscribe should be ignored
    sync.apply_sample("sig1", 2.0, tick=2, sim_time_ns=2_000_000_000, quality="GOOD")
    assert sync.get_state("sig1") is None


def test_stats():
    sync = SimulatorToTwinSync()
    config = SyncConfig(signal_id="sig1", publish_rate_hz=10.0, decimation_factor=1)
    sync.subscribe("sig1", config)

    sync.apply_sample("sig1", 1.0, tick=1, sim_time_ns=1_000_000_000, quality="GOOD")

    stats = sync.get_stats()
    assert stats["subscribed_signals"] == 1
    assert stats["total_samples"] == 1
    assert stats["total_dropped"] == 0


def test_start_stop():
    sync = SimulatorToTwinSync()
    assert not sync.is_running()
    sync.start()
    assert sync.is_running()
    sync.stop()
    assert not sync.is_running()


def test_listener_receives_events():
    sync = SimulatorToTwinSync()
    config = SyncConfig(signal_id="sig1", publish_rate_hz=10.0, decimation_factor=1)
    sync.subscribe("sig1", config)

    events = []
    sync._listeners.append(lambda e: events.append(e))

    sync.apply_sample("sig1", 42.0, tick=1, sim_time_ns=1_000_000_000, quality="GOOD")
    assert len(events) == 1
    assert events[0].signal_id == "sig1"
    assert events[0].value == 42.0
    assert events[0].quality == "GOOD"


__all__ = []
