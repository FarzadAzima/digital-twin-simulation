"""Event scheduling inside the simulation (SIM-24).

Supports scheduled parameter changes, disturbance changes, fault start/end,
maintenance actions, sensor failures, grid events, flood-wave arrival and
operator prompts. Events may trigger by absolute simulation time, elapsed run
time, threshold crossing or another event.

Events are deterministic: when multiple events occur on the same tick, they
execute in insertion order (stable sort by scheduled tick, then sequence number).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable
import heapq


@dataclass(order=True)
class ScheduledEvent:
    """A single scheduled event in the simulation timeline."""

    tick: int
    sequence: int  # tiebreaker for same-tick ordering (stable)
    event_id: str = field(compare=False)
    action: str = field(compare=False)  # set_parameter | inject_fault | remove_fault | change_disturbance | maintenance | custom
    target: str = field(compare=False)  # component or signal ID
    value: Any = field(compare=False)
    sim_time_ns: int = field(compare=False)
    trigger_type: str = field(compare=False)  # absolute | elapsed | threshold | event
    trigger_condition: str | None = field(compare=False)
    callback: Callable | None = field(compare=False, default=None)
    metadata: dict[str, Any] = field(compare=False, default_factory=dict)


class EventScheduler:
    """Deterministic event scheduler for simulation runs.

    Events are keyed by simulation tick. Multiple events on the same tick
    execute in insertion order (sequence number). Supports threshold-crossing
    and event-chaining triggers evaluated each tick.
    """

    def __init__(self):
        self._heap: list[ScheduledEvent] = []
        self._sequence = 0
        self._tick = 0
        self._sim_time_ns = 0
        self._trigger_conditions: dict[str, Callable[[dict[str, Any]], bool]] = {}

    def set_clock(self, tick: int, sim_time_ns: int) -> None:
        """Update scheduler clock (called by simulator each tick)."""
        self._tick = tick
        self._sim_time_ns = sim_time_ns

    def schedule(
        self,
        tick: int,
        event_id: str,
        action: str,
        target: str,
        value: Any = None,
        trigger_type: str = "absolute",
        trigger_condition: str | None = None,
        callback: Callable | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Schedule an event at a given tick.

        If trigger_type is 'absolute', the event fires at the given tick.
        If 'elapsed', tick is relative to current scheduler tick.
        If 'threshold' or 'event', the condition is evaluated each tick.
        """
        if trigger_type == "elapsed":
            fire_tick = self._tick + tick
        else:
            fire_tick = tick

        self._sequence += 1
        event = ScheduledEvent(
            tick=fire_tick,
            sequence=self._sequence,
            event_id=event_id,
            action=action,
            target=target,
            value=value,
            sim_time_ns=self._sim_time_ns,
            trigger_type=trigger_type,
            trigger_condition=trigger_condition,
            callback=callback,
            metadata=metadata or {},
        )
        heapq.heappush(self._heap, event)

    def register_trigger(self, condition_id: str, evaluator: Callable[[dict[str, Any]], bool]) -> None:
        """Register a trigger condition evaluator for threshold/event triggers.

        The evaluator receives current context (sim state) and returns True
        when the trigger fires.
        """
        self._trigger_conditions[condition_id] = evaluator

    def due_events(self, context: dict[str, Any] | None = None) -> list[ScheduledEvent]:
        """Return all events due at current tick, in stable order.

        Also evaluates threshold/event triggers against current context.
        """
        context = context or {}
        due: list[ScheduledEvent] = []

        # Pop all events scheduled for current tick
        while self._heap and self._heap[0].tick <= self._tick:
            event = heapq.heappop(self._heap)
            if event.trigger_type in ("threshold", "event"):
                # Evaluate trigger condition
                if not self._evaluate_trigger(event, context):
                    # Re-schedule for next tick if condition not yet met
                    event.tick = self._tick + 1
                    heapq.heappush(self._heap, event)
                    continue
            due.append(event)

        return due

    def _evaluate_trigger(self, event: ScheduledEvent, context: dict[str, Any]) -> bool:
        """Evaluate a trigger condition."""
        condition_id = event.trigger_condition
        if condition_id and condition_id in self._trigger_conditions:
            return self._trigger_conditions[condition_id](context)
        # Default: threshold triggers fire immediately if condition present
        return condition_id is not None

    def peek_next_tick(self) -> int | None:
        """Return the tick of the next scheduled event, or None."""
        if self._heap:
            return self._heap[0].tick
        return None

    def cancel(self, event_id: str) -> bool:
        """Cancel a pending event by ID. Returns True if cancelled."""
        for i, event in enumerate(self._heap):
            if event.event_id == event_id:
                last = self._heap.pop()
                if i < len(self._heap):
                    self._heap[i] = last
                    heapq._siftup(self._heap, i)
                    heapq._siftdown(self._heap, 0, i)
                return True
        return False

    def cancel_all_for_target(self, target: str) -> int:
        """Cancel all pending events for a target. Returns count cancelled."""
        original = len(self._heap)
        self._heap = [e for e in self._heap if e.target != target]
        heapq.heapify(self._heap)
        return original - len(self._heap)

    def get_pending(self) -> list[ScheduledEvent]:
        """Return all pending events in schedule order."""
        return sorted(self._heap, key=lambda e: (e.tick, e.sequence))

    def snapshot(self) -> dict[str, Any]:
        """Snapshot scheduler state for checkpoint/restore."""
        return {
            "tick": self._tick,
            "sim_time_ns": self._sim_time_ns,
            "sequence": self._sequence,
            "pending": [
                {
                    "tick": e.tick,
                    "sequence": e.sequence,
                    "event_id": e.event_id,
                    "action": e.action,
                    "target": e.target,
                    "value": e.value,
                    "sim_time_ns": e.sim_time_ns,
                    "trigger_type": e.trigger_type,
                    "trigger_condition": e.trigger_condition,
                    "metadata": e.metadata,
                }
                for e in self._heap
            ],
        }

    def restore(self, state: dict[str, Any]) -> None:
        """Restore scheduler state from checkpoint."""
        self._tick = state["tick"]
        self._sim_time_ns = state["sim_time_ns"]
        self._sequence = state["sequence"]
        self._heap = []
        for item in state.get("pending", []):
            event = ScheduledEvent(
                tick=item["tick"],
                sequence=item["sequence"],
                event_id=item["event_id"],
                action=item["action"],
                target=item["target"],
                value=item["value"],
                sim_time_ns=item["sim_time_ns"],
                trigger_type=item["trigger_type"],
                trigger_condition=item["trigger_condition"],
                metadata=item.get("metadata", {}),
            )
            heapq.heappush(self._heap, event)


class EventTimeline:
    """Records executed events for replay/audit purposes."""

    def __init__(self):
        self._events: list[dict[str, Any]] = []

    def record(
        self,
        tick: int,
        sim_time_ns: int,
        event_id: str,
        action: str,
        target: str,
        value: Any = None,
        actor: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._events.append(
            {
                "tick": tick,
                "sim_time_ns": sim_time_ns,
                "event_id": event_id,
                "action": action,
                "target": target,
                "value": value,
                "actor": actor,
                "metadata": metadata or {},
            }
        )

    def get_events_in_range(self, tick_from: int, tick_to: int) -> list[dict[str, Any]]:
        return [
            e for e in self._events if tick_from <= e["tick"] <= tick_to
        ]

    def get_events_for_target(self, target: str) -> list[dict[str, Any]]:
        return [e for e in self._events if e["target"] == target]

    def snapshot(self) -> list[dict[str, Any]]:
        return list(self._events)

    def restore(self, events: list[dict[str, Any]]) -> None:
        self._events = list(events)


__all__ = [
    "ScheduledEvent", "EventScheduler", "EventTimeline",
]
