"""Simulation clock (SIM-12 as amended).

The per-run shim/simulator is the *sole authority* for simulation time.
Every record carries (tick:int64, sim_time_ns:int64, seq) — integer tick x dt,
never accumulated float seconds, never wall-clock. Wall-clock exists only for
lag health metrics and audit timestamps.

Speed factor is negotiated and recorded; under overload the achieved real-time
factor degrades explicitly via a CLOCK_LAG event — physics steps are never
skipped/merged and sim time never drifts from tick count (DEC-19).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

RunState = Literal[
    "CREATED", "CONFIGURED", "NEGOTIATING", "CALIBRATING", "READY",
    "RUNNING", "PAUSED", "COMPLETED", "FAILED", "ABORTED", "UNKNOWN", "RECOVERING",
]

QualityFlag = Literal[
    "GOOD", "SUSPECT", "STALE", "DROPPED_OUT", "OUT_OF_RANGE",
    "NO_DATA", "SIMULATOR_DISCONNECTED", "HELD_PAUSED",
]


@dataclass(frozen=True)
class SimClock:
    """Immutable snapshot of simulation time authority."""

    tick: int
    sim_time_ns: int
    dt_ns: int
    speed_factor: float

    @property
    def sim_time_s(self) -> float:
        return self.sim_time_ns / 1_000_000_000.0

    @property
    def tick_duration_s(self) -> float:
        return self.dt_ns / 1_000_000_000.0

    def next_tick(self) -> "SimClock":
        return SimClock(
            tick=self.tick + 1,
            sim_time_ns=self.sim_time_ns + self.dt_ns,
            dt_ns=self.dt_ns,
            speed_factor=self.speed_factor,
        )


class SimulationClock:
    """Mutable clock owned by the per-run shim. Single writer per run."""

    def __init__(self, dt_s: float, speed_factor: float = 1.0, start_tick: int = 0):
        self._dt_ns = round(dt_s * 1_000_000_000)
        self._speed_factor = speed_factor
        self._tick = start_tick
        self._sim_time_ns = start_tick * self._dt_ns
        self._paused = False

    @property
    def dt_ns(self) -> int:
        return self._dt_ns

    @property
    def speed_factor(self) -> float:
        return self._speed_factor

    @property
    def paused(self) -> bool:
        return self._paused

    def snapshot(self) -> SimClock:
        return SimClock(
            tick=self._tick,
            sim_time_ns=self._sim_time_ns,
            dt_ns=self._dt_ns,
            speed_factor=self._speed_factor,
        )

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    def set_speed_factor(self, factor: float) -> None:
        if factor <= 0:
            raise ValueError("speed_factor must be > 0")
        self._speed_factor = factor

    def advance(self, ticks: int = 1) -> SimClock:
        """Advance by N ticks. Only callable when RUNNING (not paused)."""
        if self._paused:
            raise RuntimeError("cannot advance a paused clock")
        if ticks < 1:
            raise ValueError("ticks must be >= 1")
        self._tick += ticks
        self._sim_time_ns += ticks * self._dt_ns
        return self.snapshot()

    def set_tick(self, tick: int, sim_time_ns: int) -> None:
        """Restore clock from a verified checkpoint/snapshot (tick boundary only)."""
        if tick < 0:
            raise ValueError("tick must be >= 0")
        if sim_time_ns < 0:
            raise ValueError("sim_time_ns must be >= 0")
        self._tick = tick
        self._sim_time_ns = sim_time_ns

    def tick_deadline_wall_s(self) -> float:
        """Wall-clock deadline for the next tick at the current speed factor."""
        import time

        # Target wall duration per tick = dt_ns / speed_factor, in seconds.
        return (self._dt_ns / 1_000_000_000.0) / self._speed_factor


__all__ = [
    "SimClock",
    "SimulationClock",
    "RunState",
    "QualityFlag",
]
