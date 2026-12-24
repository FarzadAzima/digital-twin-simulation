"""Tests for SIM-24: Event scheduling inside the simulation."""

from digital_twin.simulator.events import EventScheduler, ScheduledEvent, EventTimeline


def test_schedule_and_due_events():
    sched = EventScheduler()
    sched.set_clock(tick=0, sim_time_ns=0)
    sched.schedule(tick=5, event_id="e1", action="set_parameter", target="p1", value=10.0)
    sched.schedule(tick=3, event_id="e2", action="inject_fault", target="f1", value=1.0)

    # At tick 0-2, nothing due
    assert sched.due_events() == []
    assert sched.due_events(context={}) == []

    # Advance to tick 3
    sched.set_clock(tick=3, sim_time_ns=3_000_000_000)
    due = sched.due_events()
    assert len(due) == 1
    assert due[0].event_id == "e2"
    assert due[0].action == "inject_fault"

    # Advance to tick 5
    sched.set_clock(tick=5, sim_time_ns=5_000_000_000)
    due = sched.due_events()
    assert len(due) == 1
    assert due[0].event_id == "e1"


def test_same_tick_ordering_by_sequence():
    sched = EventScheduler()
    sched.set_clock(tick=0, sim_time_ns=0)
    # Schedule multiple events at same tick - should execute in insertion order
    sched.schedule(tick=10, event_id="first", action="a", target="t1", value=1)
    sched.schedule(tick=10, event_id="second", action="a", target="t2", value=2)
    sched.schedule(tick=10, event_id="third", action="a", target="t3", value=3)

    sched.set_clock(tick=10, sim_time_ns=10_000_000_000)
    due = sched.due_events()
    assert len(due) == 3
    assert [e.event_id for e in due] == ["first", "second", "third"]


def test_elapsed_trigger():
    sched = EventScheduler()
    sched.set_clock(tick=100, sim_time_ns=100_000_000_000)
    sched.schedule(tick=5, event_id="e1", action="set_parameter", target="t1", value=99.0, trigger_type="elapsed")

    # At tick 100, not yet due (fire at 105)
    assert sched.due_events() == []

    sched.set_clock(tick=105, sim_time_ns=105_000_000_000)
    due = sched.due_events()
    assert len(due) == 1
    assert due[0].event_id == "e1"


def test_cancel_event():
    sched = EventScheduler()
    sched.set_clock(tick=0, sim_time_ns=0)
    sched.schedule(tick=10, event_id="cancel_me", action="a", target="t1", value=1)
    assert sched.cancel("cancel_me") is True
    assert sched.cancel("nonexistent") is False
    assert sched.peek_next_tick() is None


def test_cancel_all_for_target():
    sched = EventScheduler()
    sched.set_clock(tick=0, sim_time_ns=0)
    sched.schedule(tick=5, event_id="e1", action="a", target="target_x", value=1)
    sched.schedule(tick=6, event_id="e2", action="a", target="target_x", value=2)
    sched.schedule(tick=7, event_id="e3", action="a", target="target_y", value=3)

    cancelled = sched.cancel_all_for_target("target_x")
    assert cancelled == 2

    sched.set_clock(tick=7, sim_time_ns=7_000_000_000)
    due = sched.due_events()
    assert len(due) == 1
    assert due[0].target == "target_y"
    assert due[0].event_id == "e3"


def test_peek_next_tick():
    sched = EventScheduler()
    assert sched.peek_next_tick() is None

    sched.schedule(tick=100, event_id="e1", action="a", target="t1")
    assert sched.peek_next_tick() == 100

    sched.schedule(tick=50, event_id="e2", action="a", target="t2")
    assert sched.peek_next_tick() == 50


def test_event_timeline_record_and_query():
    timeline = EventTimeline()
    timeline.record(tick=1, sim_time_ns=1_000_000_000, event_id="e1", action="inject_fault", target="f1", value=0.5)
    timeline.record(tick=2, sim_time_ns=2_000_000_000, event_id="e2", action="set_parameter", target="p1", value=10.0)
    timeline.record(tick=3, sim_time_ns=3_000_000_000, event_id="e3", action="inject_fault", target="f1", value=0.8)

    # Query by range
    events = timeline.get_events_in_range(tick_from=1, tick_to=2)
    assert len(events) == 2
    assert events[0]["event_id"] == "e1"
    assert events[1]["event_id"] == "e2"

    # Query by target
    f1_events = timeline.get_events_for_target("f1")
    assert len(f1_events) == 2
    assert all(e["target"] == "f1" for e in f1_events)

    # Snapshot/restore
    snap = timeline.snapshot()
    assert len(snap) == 3

    timeline2 = EventTimeline()
    timeline2.restore(snap)
    restored = timeline2.get_events_in_range(tick_from=1, tick_to=3)
    assert len(restored) == 3


def test_scheduler_snapshot_restore():
    sched = EventScheduler()
    sched.set_clock(tick=50, sim_time_ns=50_000_000_000)
    sched.schedule(tick=100, event_id="e1", action="set_parameter", target="t1", value=42.0)
    sched.schedule(tick=75, event_id="e2", action="inject_fault", target="f1", value=0.3)

    snap = sched.snapshot()
    assert snap["tick"] == 50
    assert len(snap["pending"]) == 2

    # Advance and modify
    sched.set_clock(tick=60, sim_time_ns=60_000_000_000)
    sched.cancel("e1")

    # Restore
    sched.restore(snap)
    assert sched._tick == 50
    pending = sched.get_pending()
    assert len(pending) == 2
    event_ids = {e.event_id for e in pending}
    assert event_ids == {"e1", "e2"}


def test_scheduler_empty():
    sched = EventScheduler()
    assert sched.peek_next_tick() is None
    assert sched.due_events() == []
    assert sched.get_pending() == []


__all__ = []
