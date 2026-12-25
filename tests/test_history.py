"""Tests for SIM-36: Historical twin and time-travel queries."""

from digital_twin.twin.history import TwinHistory, HistorySample, HistoryEvent


def test_history_sample_storage_and_retrieval():
    history = TwinHistory()
    history.add_sample("sig1", tick=1, sim_time_ns=1_000_000_000, seq=1, value=10.0, quality="GOOD")
    history.add_sample("sig1", tick=5, sim_time_ns=5_000_000_000, seq=2, value=20.0, quality="GOOD")
    history.add_sample("sig1", tick=10, sim_time_ns=10_000_000_000, seq=3, value=30.0, quality="GOOD")

    # value_at: last sample at or before tick
    sample = history.value_at("sig1", tick=1)
    assert sample is not None
    assert sample.value == 10.0

    sample = history.value_at("sig1", tick=5)
    assert sample is not None
    assert sample.value == 20.0

    sample = history.value_at("sig1", tick=7)
    assert sample is not None
    assert sample.value == 20.0  # last sample at or before tick 7

    sample = history.value_at("sig1", tick=10)
    assert sample is not None
    assert sample.value == 30.0

    # No sample before tick 1
    sample = history.value_at("sig1", tick=0)
    assert sample is None

    # Unknown signal
    sample = history.value_at("sig2", tick=5)
    assert sample is None


def test_history_value_in_range():
    history = TwinHistory()
    history.add_sample("sig1", tick=1, sim_time_ns=1_000_000_000, seq=1, value=10.0)
    history.add_sample("sig1", tick=5, sim_time_ns=5_000_000_000, seq=2, value=20.0)
    history.add_sample("sig1", tick=10, sim_time_ns=10_000_000_000, seq=3, value=30.0)

    samples = history.value_in_range("sig1", tick_from=3, tick_to=7)
    assert len(samples) == 1
    assert samples[0].value == 20.0

    samples = history.value_in_range("sig1", tick_from=1, tick_to=10)
    assert len(samples) == 3


def test_history_events():
    history = TwinHistory()
    history.add_event(tick=1, sim_time_ns=1_000_000_000, event_type="alarm", payload={"id": "a1"})
    history.add_event(tick=5, sim_time_ns=5_000_000_000, event_type="fault", payload={"id": "f1"})
    history.add_event(tick=10, sim_time_ns=10_000_000_000, event_type="alarm", payload={"id": "a2"})

    events = history.events_in_range(tick_from=1, tick_to=5)
    assert len(events) == 2

    alarms = history.events_by_type("alarm")
    assert len(alarms) == 2

    faults = history.events_by_type("fault")
    assert len(faults) == 1
    assert faults[0].payload["id"] == "f1"


def test_history_snapshot():
    history = TwinHistory()
    history.add_snapshot(tick=10, data={"level": 400.0, "power": 500000.0})
    history.add_snapshot(tick=20, data={"level": 405.0, "power": 600000.0})

    snap = history.snapshot_at(tick=10)
    assert snap is not None
    assert snap["level"] == 400.0

    snap = history.snapshot_at(tick=15)
    assert snap is not None
    assert snap["level"] == 400.0  # last snapshot before tick 15

    snap = history.snapshot_at(tick=20)
    assert snap is not None
    assert snap["level"] == 405.0

    # No snapshot before tick 5
    snap = history.snapshot_at(tick=5)
    assert snap is None


def test_history_signal_counts():
    history = TwinHistory()
    history.add_sample("sig1", tick=1, sim_time_ns=1_000_000_000, seq=1, value=1.0)
    history.add_sample("sig1", tick=2, sim_time_ns=2_000_000_000, seq=2, value=2.0)
    history.add_sample("sig2", tick=1, sim_time_ns=1_000_000_000, seq=1, value=3.0)

    assert history.sample_count("sig1") == 2
    assert history.sample_count("sig2") == 1
    assert history.sample_count("sig3") == 0
    assert history.event_count() == 0
    assert history.snapshot_count() == 0


def test_history_signal_ids():
    history = TwinHistory()
    history.add_sample("sig_a", tick=1, sim_time_ns=1_000_000_000, seq=1, value=1.0)
    history.add_sample("sig_b", tick=1, sim_time_ns=1_000_000_000, seq=1, value=2.0)

    ids = history.signal_ids()
    assert "sig_a" in ids
    assert "sig_b" in ids
    assert len(ids) == 2


__all__ = []
