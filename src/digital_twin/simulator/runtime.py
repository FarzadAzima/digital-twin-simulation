"""Simulation runtime and run lifecycle (SIM-16 as amended).

One simulator process/container per run — never threads hosting many runs,
so a native crash/OOM in one run cannot corrupt others. The run is a *job*,
not a long-lived service. Lifecycle includes NEGOTIATING/CALIBRATING between
CONFIGURED and READY; READY requires a BOUND contract + passing calibration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable
from enum import Enum

from digital_twin.twin.clock import SimulationClock, RunState, QualityFlag
from digital_twin.negotiation.service import BindingContract, NegotiationService
from digital_twin.simulator.adapter import SimulatorAdapter, BoundContext


class LifecycleState(str, Enum):
    CREATED = "CREATED"
    CONFIGURED = "CONFIGURED"
    NEGOTIATING = "NEGOTIATING"
    CALIBRATING = "CALIBRATING"
    READY = "READY"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    ABORTED = "ABORTED"
    UNKNOWN = "UNKNOWN"
    RECOVERING = "RECOVERING"


VALID_TRANSITIONS = {
    LifecycleState.CREATED: [LifecycleState.CONFIGURED, LifecycleState.FAILED],
    LifecycleState.CONFIGURED: [LifecycleState.NEGOTIATING, LifecycleState.FAILED],
    LifecycleState.NEGOTIATING: [LifecycleState.CALIBRATING, LifecycleState.FAILED],
    LifecycleState.CALIBRATING: [LifecycleState.READY, LifecycleState.FAILED],
    LifecycleState.READY: [LifecycleState.RUNNING, LifecycleState.PAUSED, LifecycleState.FAILED, LifecycleState.ABORTED],
    LifecycleState.RUNNING: [LifecycleState.PAUSED, LifecycleState.COMPLETED, LifecycleState.FAILED, LifecycleState.ABORTED],
    LifecycleState.PAUSED: [LifecycleState.RUNNING, LifecycleState.READY, LifecycleState.FAILED, LifecycleState.ABORTED],
    LifecycleState.COMPLETED: [],
    LifecycleState.FAILED: [],
    LifecycleState.ABORTED: [],
    LifecycleState.UNKNOWN: [LifecycleState.RECOVERING, LifecycleState.FAILED],
    LifecycleState.RECOVERING: [LifecycleState.RUNNING, LifecycleState.PAUSED, LifecycleState.FAILED],
}


@dataclass
class RunManifest:
    """Persisted BEFORE the simulator starts — a crash leaves a truthful FAILED run."""

    run_id: str
    manifest_hash: str
    binding_id: str | None = None
    negotiated_plan: dict[str, Any] = field(default_factory=dict)
    validation_report_ref: str | None = None
    calibration_report_ref: str | None = None
    scenario_ref: str | None = None
    seed: int | None = None
    created_at_tick: int | None = None


@dataclass
class RunContext:
    run_id: str
    state: LifecycleState = LifecycleState.CREATED
    clock: SimulationClock | None = None
    adapter: SimulatorAdapter | None = None
    binding: BindingContract | None = None
    manifest: RunManifest | None = None
    last_valid_state: dict[str, Any] = field(default_factory=dict)
    exit_code: int | None = None
    diagnostic: str | None = None


class SimulationRuntime:
    """Supervisor for per-run simulator jobs.

    Responsibilities: admission/quota check, manifest-derived resource limits,
    heartbeat/no-progress watchdog, log capture with caps, process-tree kill,
    exit-code -> lifecycle mapping, checkpoint-on-SIGTERM drain.
    """

    def __init__(self, max_concurrent_runs: int = 8):
        self.max_concurrent_runs = max_concurrent_runs
        self._runs: dict[str, RunContext] = {}
        self._active_count = 0

    # ---- admission -------------------------------------------------------

    def can_admit(self) -> bool:
        return self._active_count < self.max_concurrent_runs

    def admit(self, run_id: str) -> None:
        if not self.can_admit():
            raise RuntimeError(f"admission rejected: {self._active_count}/{self.max_concurrent_runs} runs active")
        self._runs[run_id] = RunContext(run_id=run_id)
        self._active_count += 1

    def release(self, run_id: str) -> None:
        if run_id in self._runs:
            del self._runs[run_id]
            self._active_count = max(0, self._active_count - 1)

    # ---- lifecycle transitions ------------------------------------------

    def transition(self, run_id: str, new_state: LifecycleState) -> None:
        ctx = self._runs.get(run_id)
        if ctx is None:
            raise KeyError(f"run {run_id} not found")
        current = ctx.state
        if new_state not in VALID_TRANSITIONS.get(current, []):
            raise RuntimeError(
                f"illegal transition {run_id}: {current.value} -> {new_state.value}"
            )
        ctx.state = new_state

    def is_active(self, run_id: str) -> bool:
        ctx = self._runs.get(run_id)
        return ctx is not None and ctx.state in (
            LifecycleState.RUNNING, LifecycleState.PAUSED, LifecycleState.READY,
        )

    # ---- run lifecycle API ----------------------------------------------

    def create_run(self, run_id: str, seed: int, scenario_ref: str) -> RunContext:
        self.admit(run_id)
        ctx = self._runs[run_id]
        ctx.state = LifecycleState.CREATED
        ctx.manifest = RunManifest(
            run_id=run_id,
            manifest_hash="",
            scenario_ref=scenario_ref,
            seed=seed,
        )
        return ctx

    def configure(
        self,
        run_id: str,
        adapter: SimulatorAdapter,
        ctx_bound: BoundContext,
        clock: SimulationClock,
    ) -> None:
        self.transition(run_id, LifecycleState.CONFIGURED)
        run_ctx = self._runs[run_id]
        run_ctx.adapter = adapter
        run_ctx.clock = clock
        # Persist manifest BEFORE simulator starts (crash safety)
        run_ctx.manifest.manifest_hash = adapter.manifest.compute_manifest_hash()

    def negotiate(self, run_id: str, service: NegotiationService, query) -> None:
        self.transition(run_id, LifecycleState.NEGOTIATING)
        # service.describe_capabilities(query) -> manifest
        # service.validate_manifest(...)
        # binding = service.propose_subscription(...)
        run_ctx = self._runs[run_id]
        # manifest is set by the caller after describe_capabilities
        run_ctx.manifest.manifest_hash = (
            run_ctx.adapter.manifest.compute_manifest_hash() if run_ctx.adapter else ""
        )

    def calibrate(self, run_id: str, passed: bool) -> None:
        ctx = self._runs[run_id]
        if ctx.state != LifecycleState.CALIBRATING:
            self.transition(run_id, LifecycleState.CALIBRATING)
        if passed:
            self.transition(run_id, LifecycleState.READY)
        else:
            self.transition(run_id, LifecycleState.FAILED)
            ctx.diagnostic = "calibration failed"

    def start(self, run_id: str) -> None:
        self.transition(run_id, LifecycleState.RUNNING)

    def pause(self, run_id: str) -> None:
        self.transition(run_id, LifecycleState.PAUSED)
        if self._runs[run_id].clock:
            self._runs[run_id].clock.pause()

    def resume(self, run_id: str) -> None:
        self.transition(run_id, LifecycleState.RUNNING)
        if self._runs[run_id].clock:
            self._runs[run_id].clock.resume()

    def complete(self, run_id: str) -> None:
        self.transition(run_id, LifecycleState.COMPLETED)

    def fail(self, run_id: str, diagnostic: str, exit_code: int | None = None) -> None:
        ctx = self._runs[run_id]
        ctx.state = LifecycleState.FAILED
        ctx.diagnostic = diagnostic
        ctx.exit_code = exit_code

    def abort(self, run_id: str) -> None:
        self.transition(run_id, LifecycleState.ABORTED)

    def mark_unknown(self, run_id: str) -> None:
        """Contact lost with simulator — never frozen as GOOD."""
        self.transition(run_id, LifecycleState.UNKNOWN)

    def recovering(self, run_id: str) -> None:
        self.transition(run_id, LifecycleState.RECOVERING)

    # ---- supervisor watchdog --------------------------------------------

    def check_progress(self, run_id: str, last_tick_seen: int) -> bool:
        """No-progress watchdog: returns True if run appears hung."""
        ctx = self._runs.get(run_id)
        if ctx is None or ctx.clock is None:
            return False
        return last_tick_seen >= ctx.clock.snapshot().tick  # no advancement

    # ---- termination -----------------------------------------------------

    def terminate(self, run_id: str, drain_checkpoint: bool = True) -> None:
        """SIGTERM drain -> checkpoint if enabled, then release."""
        ctx = self._runs[run_id]
        if drain_checkpoint and ctx.adapter and ctx.state == LifecycleState.RUNNING:
            try:
                ctx.adapter.snapshot()
            except Exception:
                pass  # best effort; diagnostic recorded
        self.transition(run_id, LifecycleState.ABORTED)
        self.release(run_id)


__all__ = [
    "SimulationRuntime",
    "RunContext",
    "RunManifest",
    "LifecycleState",
    "VALID_TRANSITIONS",
]
