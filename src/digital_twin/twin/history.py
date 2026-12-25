"""Historical twin and time-travel queries (SIM-36).

Store time-series samples and event records keyed by run and simulation time.
Support queries for the latest value, value at time T, interval series, state
snapshot at T, events in interval and KPI at T.

Timeline cursor semantics: selecting T returns the last known value at or before
T plus its quality and age.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from bisect import bisect_right


@dataclass
class HistorySample:
    """A single historical sample."""

    tick: int
    sim_time_ns: int
    seq: int
    signal_id: str
    value: Any
    quality: str


@dataclass
class HistoryEvent:
    """A historical event."""

    tick: int
    sim_time_ns: int
    event_type: str
    payload: dict[str, Any]


class TwinHistory:
    """Historical twin storage and time-travel queries.

    Stores time-series samples and event records keyed by run and simulation
    time. Supports time-travel queries: value_at(time) returns the last known
    value at or before the given simulation time.
    """

    def __init__(self):
        self._samples: dict[str, list[HistorySample]] = {}  # signal_id -> samples sorted by tick
        self._events: list[HistoryEvent] = []
        self._snapshots: dict[int, dict[str, Any]] = {}  # tick -> snapshot data

    def add_sample(
        self,
        signal_id: str,
        tick: int,
        sim_time_ns: int,
        seq: int,
        value: Any,
        quality: str = "GOOD",
    ) -> None:
        """Add a time-series sample."""
        sample = HistorySample(
            tick=tick,
            sim_time_ns=sim_time_ns,
            seq=seq,
            signal_id=signal_id,
            value=value,
            quality=quality,
        )

        samples = self._samples.setdefault(signal_id, [])
        # Insert in tick order
        insert_pos = bisect_right([s.tick for s in samples], tick)
        samples.insert(insert_pos, sample)

    def add_event(
        self,
        tick: int,
        sim_time_ns: int,
        event_type: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        """Add an event record."""
        event = HistoryEvent(
            tick=tick,
            sim_time_ns=sim_time_ns,
            event_type=event_type,
            payload=payload or {},
        )
        self._events.append(event)

    def add_snapshot(self, tick: int, data: dict[str, Any]) -> None:
        """Store a full state snapshot at a tick."""
        self._snapshots[tick] = data

    def value_at(
        self,
        signal_id: str,
        tick: int,
    ) -> HistorySample | None:
        """Get the value of a signal at or before the given tick.

        Time-travel semantics: returns the last sample at or before T.
        Returns None if no sample exists before T.
        """
        samples = self._samples.get(signal_id, [])
        if not samples:
            return None

        ticks = [s.tick for s in samples]
        pos = bisect_right(ticks, tick)
        if pos == 0:
            return None  # No sample before this time
        return samples[pos - 1]

    def value_in_range(
        self,
        signal_id: str,
        tick_from: int,
        tick_to: int,
    ) -> list[HistorySample]:
        """Get all samples for a signal within a tick range."""
        samples = self._samples.get(signal_id, [])
        if not samples:
            return []

        ticks = [s.tick for s in samples]
        start = bisect_right(ticks, tick_from - 1)
        end = bisect_right(ticks, tick_to)
        return samples[start:end]

    def latest_before(
        self,
        signal_id: str,
        tick: int,
    ) -> HistorySample | None:
        """Alias for value_at - latest sample at or before tick."""
        return self.value_at(signal_id, tick)

    def events_in_range(
        self,
        tick_from: int,
        tick_to: int,
    ) -> list[HistoryEvent]:
        """Get all events within a tick range."""
        return [
            e for e in self._events
            if tick_from <= e.tick <= tick_to
        ]

    def events_by_type(
        self,
        event_type: str,
        tick_from: int | None = None,
        tick_to: int | None = None,
    ) -> list[HistoryEvent]:
        """Get events of a specific type within an optional tick range."""
        events = [e for e in self._events if e.event_type == event_type]
        if tick_from is not None:
            events = [e for e in events if e.tick >= tick_from]
        if tick_to is not None:
            events = [e for e in events if e.tick <= tick_to]
        return events

    def snapshot_at(self, tick: int) -> dict[str, Any] | None:
        """Get the full state snapshot at or before a tick."""
        if tick in self._snapshots:
            return self._snapshots[tick]

        # Find the closest snapshot before this tick
        ticks = sorted(self._snapshots.keys())
        pos = bisect_right(ticks, tick)
        if pos == 0:
            return None
        return self._snapshots[ticks[pos - 1]]

    def signal_ids(self) -> list[str]:
        """Return all signal IDs that have history."""
        return list(self._samples.keys())

    def sample_count(self, signal_id: str) -> int:
        """Return the number of samples for a signal."""
        return len(self._samples.get(signal_id, []))

    def event_count(self) -> int:
        """Return the total number of events."""
        return len(self._events)

    def snapshot_count(self) -> int:
        """Return the number of snapshots."""
        return len(self._snapshots)


__all__ = [
    "HistorySample",
    "HistoryEvent",
    "TwinHistory",
]
