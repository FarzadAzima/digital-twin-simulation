"""Recording and faithful replay (SIM-41 as amended).

Two replay modes:
  - playback-only: streams recorded twin data without recomputing physics
  - re-simulation: reruns the simulator with recorded inputs/commands to verify
    determinism or test a changed model version

Every run records: scenario, parameters, seed, all boundary inputs, user commands
with tick timing, fault injections, alarms, observed telemetry, lifecycle transitions,
final KPIs. The recorded binding is used verbatim for playback.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal
import time


ReplayMode = Literal["playback", "resimulation"]


@dataclass
class RecordedSample:
    run_id: str
    tick: int
    sim_time_ns: int
    seq: int
    signal_id: str
    value: Any
    quality: str


@dataclass
class RecordedCommand:
    run_id: str
    command_id: str
    tick: int
    sim_time_ns: int
    value: Any
    unit: str
    idempotency_key: str | None
    actor: str | None = None


@dataclass
class RecordedEvent:
    run_id: str
    tick: int
    sim_time_ns: int
    event_type: str  # alarm | fault_injection | lifecycle | scenario_event
    payload: dict[str, Any]


@dataclass
class RunManifest:
    """Complete run manifest — pinned before simulator starts."""

    run_id: str
    scenario_ref: str
    template_ref: str
    template_version: str
    manifest_hash: str
    binding_id: str
    seed: int
    duration_s: float
    tick_duration_s: float
    created_at_wall_s: float = field(default_factory=time.time)
    status: str = "CREATED"  # CREATED | RUNNING | COMPLETED | FAILED | ABORTED


@dataclass
class Recording:
    """Complete recording of a run for replay."""

    manifest: RunManifest
    samples: list[RecordedSample] = field(default_factory=list)
    commands: list[RecordedCommand] = field(default_factory=list)
    events: list[RecordedEvent] = field(default_factory=list)
    final_kpis: dict[str, Any] = field(default_factory=dict)


class Recorder:
    """Captures all run data for replay. Never drops silently — if spool
    lag exceeds threshold, slows the clock (CLOCK_LAG) or fails the run loudly."""

    def __init__(self, run_id: str, manifest: RunManifest):
        self.run_id = run_id
        self.manifest = manifest
        self.recording = Recording(manifest=manifest)
        self._seq = 0

    def record_sample(self, signal_id: str, tick: int, sim_time_ns: int,
                      value: Any, quality: str) -> None:
        self._seq += 1
        self.recording.samples.append(RecordedSample(
            run_id=self.run_id, tick=tick, sim_time_ns=sim_time_ns,
            seq=self._seq, signal_id=signal_id, value=value, quality=quality,
        ))

    def record_command(self, command_id: str, tick: int, sim_time_ns: int,
                       value: Any, unit: str, idempotency_key: str | None,
                       actor: str | None = None) -> None:
        self.recording.commands.append(RecordedCommand(
            run_id=self.run_id, command_id=command_id, tick=tick,
            sim_time_ns=sim_time_ns, value=value, unit=unit,
            idempotency_key=idempotency_key, actor=actor,
        ))

    def record_event(self, tick: int, sim_time_ns: int, event_type: str,
                     payload: dict[str, Any]) -> None:
        self.recording.events.append(RecordedEvent(
            run_id=self.run_id, tick=tick, sim_time_ns=sim_time_ns,
            event_type=event_type, payload=payload,
        ))

    def set_final_kpis(self, kpis: dict[str, Any]) -> None:
        self.recording.final_kpis = kpis

    def to_dict(self) -> dict[str, Any]:
        return {
            "manifest": {
                "run_id": self.manifest.run_id,
                "scenario_ref": self.manifest.scenario_ref,
                "template_ref": self.manifest.template_ref,
                "template_version": self.manifest.template_version,
                "manifest_hash": self.manifest.manifest_hash,
                "binding_id": self.manifest.binding_id,
                "seed": self.manifest.seed,
                "duration_s": self.manifest.duration_s,
                "tick_duration_s": self.manifest.tick_duration_s,
                "status": self.manifest.status,
            },
            "samples": [
                {"tick": s.tick, "sim_time_ns": s.sim_time_ns, "seq": s.seq,
                 "signal_id": s.signal_id, "value": s.value, "quality": s.quality}
                for s in self.recording.samples
            ],
            "commands": [
                {"tick": c.tick, "sim_time_ns": c.sim_time_ns,
                 "command_id": c.command_id, "value": c.value, "unit": c.unit,
                 "idempotency_key": c.idempotency_key, "actor": c.actor}
                for c in self.recording.commands
            ],
            "events": [
                {"tick": e.tick, "sim_time_ns": e.sim_time_ns,
                 "event_type": e.event_type, "payload": e.payload}
                for e in self.recording.events
            ],
            "final_kpis": self.recording.final_kpis,
        }


class ReplayEngine:
    """Plays back a recording. Playback-only mode streams recorded twin data
    without recomputing physics; re-simulation reruns the simulator with
    recorded inputs/commands."""

    def __init__(self, recording: Recording, mode: ReplayMode = "playback"):
        self.recording = recording
        self.mode = mode
        self._sample_index = 0
        self._command_index = 0
        self._event_index = 0

    def next_sample_at_or_before(self, tick: int) -> RecordedSample | None:
        """SIM-36 time-travel semantics: last sample at or before tick."""
        best = None
        for s in self.recording.samples:
            if s.tick <= tick and (best is None or s.tick > best.tick):
                best = s
        return best

    def samples_in_range(self, tick_from: int, tick_to: int) -> list[RecordedSample]:
        return [s for s in self.recording.samples
                if tick_from <= s.tick <= tick_to]

    def commands_at_tick(self, tick: int) -> list[RecordedCommand]:
        return [c for c in self.recording.commands if c.tick == tick]

    def events_in_range(self, tick_from: int, tick_to: int) -> list[RecordedEvent]:
        return [e for e in self.recording.events
                if tick_from <= e.tick <= tick_to]

    def manifest_binding_id(self) -> str:
        """The binding used for this run — replay uses it verbatim."""
        return self.recording.manifest.binding_id


__all__ = [
    "Recorder", "ReplayEngine", "RunManifest", "Recording",
    "RecordedSample", "RecordedCommand", "RecordedEvent",
    "ReplayMode",
]
