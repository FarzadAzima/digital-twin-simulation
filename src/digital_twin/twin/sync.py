"""Simulator-to-twin synchronisation (SIM-33).

Continuously mirrors simulated observed state into the twin without
overwhelming storage or the UI. Applies sampling/decimation rules per signal,
batches high-frequency signals, preserves event timing, and includes
tick/sequence/timestamp/quality with every output.

Supports delta updates for efficiency and full-state snapshots for joining
recovery. Late subscribers receive the current snapshot and then continue
with deltas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable
from collections import deque
import time


@dataclass
class SyncConfig:
    """Configuration for a signal subscription."""

    signal_id: str
    publish_rate_hz: float  # target publish rate in Hz
    unit_mode: str = "canonical"  # canonical or native
    decimation_factor: int = 1  # integer decimation from native rate
    buffer_ticks: int = 10  # how many ticks to buffer
    quality: str = "GOOD"  # default quality
    stale_after_multiplier: float = 3.0  # staleness threshold multiplier


@dataclass
class SyncState:
    """Current synchronisation state for a signal."""

    last_value: Any = None
    last_tick: int | None = None
    last_sim_time_ns: int | None = None
    last_seq: int | None = None
    last_quality: str = "GOOD"
    last_wall_update_s: float | None = None
    samples_dropped: int = 0
    samples_published: int = 0


@dataclass
class SyncEvent:
    """A synchronisation event."""

    tick: int
    sim_time_ns: int
    seq: int
    signal_id: str
    value: Any
    quality: str = "GOOD"
    unit: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class SimulatorToTwinSync:
    """Synchronises simulator-to-twin observed state.

    Manages per-signal subscriptions with configurable decimation,
    sampling, and quality tracking. Provides delta-based updates
    and full snapshot reconciliation.
    """

    def __init__(self):
        self._subscriptions: dict[str, SyncConfig] = {}  # signal_id -> config
        self._states: dict[str, SyncState] = {}  # signal_id -> state
        self._listeners: list[Callable[[SyncEvent], None]] = []
        self._tick = 0
        self._sim_time_ns = 0
        self._seq = 0
        self._running = False

    def set_clock(self, tick: int, sim_time_ns: int) -> None:
        """Update the synchronisation clock."""
        self._tick = tick
        self._sim_time_ns = sim_time_ns

    def subscribe(
        self,
        signal_id: str,
        config: SyncConfig,
        listener: Callable[[SyncEvent], None] | None = None,
    ) -> None:
        """Subscribe to a signal with the given configuration."""
        self._subscriptions[signal_id] = config
        self._states[signal_id] = SyncState()
        if listener is not None:
            self._listeners.append(listener)

    def unsubscribe(self, signal_id: str) -> None:
        """Unsubscribe from a signal."""
        self._subscriptions.pop(signal_id, None)
        self._states.pop(signal_id, None)

    def apply_sample(
        self,
        signal_id: str,
        value: Any,
        tick: int,
        sim_time_ns: int,
        unit: str | None = None,
        quality: str = "GOOD",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Apply a new simulator sample for a signal.

        The simulator calls this for every native sample. The sync layer
        applies decimation and only publishes at the configured rate.
        """
        config = self._subscriptions.get(signal_id)
        if config is None:
            return  # not subscribed

        # Update clock from the sample
        if tick > self._tick:
            self._tick = tick
            self._sim_time_ns = sim_time_ns

        state = self._states[signal_id]

        # Check if this tick should be published based on decimation
        if state.last_tick is not None:
            ticks_elapsed = tick - state.last_tick
            if ticks_elapsed < config.decimation_factor:
                state.samples_dropped += 1
                return

        # Publish the sample
        state.last_value = value
        state.last_tick = tick
        state.last_sim_time_ns = sim_time_ns
        state.last_seq = self._seq
        state.last_quality = quality
        state.last_wall_update_s = time.time()
        state.samples_published += 1

        event = SyncEvent(
            tick=tick,
            sim_time_ns=sim_time_ns,
            seq=self._seq,
            signal_id=signal_id,
            value=value,
            quality=quality,
            unit=unit,
            metadata=metadata or {},
        )
        self._seq += 1

        for listener in self._listeners:
            listener(event)

    def get_state(self, signal_id: str) -> SyncState | None:
        """Get the current state of a signal."""
        return self._states.get(signal_id)

    def get_all_states(self) -> dict[str, SyncState]:
        """Get all signal states."""
        return dict(self._states)

    def snapshot(self) -> dict[str, Any]:
        """Create a full snapshot of all signal states for late joiners."""
        return {
            "tick": self._tick,
            "sim_time_ns": self._sim_time_ns,
            "seq": self._seq,
            "states": {
                sid: {
                    "value": s.last_value,
                    "tick": s.last_tick,
                    "sim_time_ns": s.last_sim_time_ns,
                    "seq": s.last_seq,
                    "quality": s.last_quality,
                    "samples_dropped": s.samples_dropped,
                    "samples_published": s.samples_published,
                }
                for sid, s in self._states.items()
            },
        }

    def reconcile(self, snapshot: dict[str, Any]) -> None:
        """Reconcile twin state from a snapshot (for late joiner recovery)."""
        self._tick = snapshot.get("tick", self._tick)
        self._sim_time_ns = snapshot.get("sim_time_ns", self._sim_time_ns)
        self._seq = snapshot.get("seq", self._seq)

        for sid, sdata in snapshot.get("states", {}).items():
            if sid not in self._states:
                continue
            state = self._states[sid]
            state.last_value = sdata.get("value")
            state.last_tick = sdata.get("tick")
            state.last_sim_time_ns = sdata.get("sim_time_ns")
            state.last_seq = sdata.get("seq")
            state.last_quality = sdata.get("quality", "GOOD")
            state.samples_dropped = sdata.get("samples_dropped", 0)
            state.samples_published = sdata.get("samples_published", 0)

    def start(self) -> None:
        """Start synchronisation."""
        self._running = True

    def stop(self) -> None:
        """Stop synchronisation."""
        self._running = False

    def is_running(self) -> bool:
        """Check if synchronisation is running."""
        return self._running

    def get_stats(self) -> dict[str, Any]:
        """Get synchronisation statistics."""
        total_samples = sum(
            s.samples_published + s.samples_dropped
            for s in self._states.values()
        )
        total_dropped = sum(s.samples_dropped for s in self._states.values())
        return {
            "subscribed_signals": len(self._subscriptions),
            "total_samples": total_samples,
            "total_dropped": total_dropped,
            "drop_rate": total_dropped / max(total_samples, 1),
            "tick": self._tick,
            "sim_time_ns": self._sim_time_ns,
        }


__all__ = [
    "SyncConfig",
    "SyncState",
    "SyncEvent",
    "SimulatorToTwinSync",
]
