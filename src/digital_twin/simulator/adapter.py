"""Simulator-to-twin adapter contract (SIM-11, Layer B).

Two layers exist:

Layer A (discovery, pre-run) — implemented in `digital_twin.negotiation`:
    describe_capabilities() -> Manifest
    negotiate(plan) -> Binding | CounterProposal

Layer B (bound run) — defined here. A simulator adapter is callable only
under a BindingContract; each operation is gated by manifest capability flags.
Unsupported operations are declared, never surprise exceptions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from digital_twin.manifests.schema import CapabilityManifest

# Run lifecycle states (SIM-16 as amended).
# NEGOTIATING / CALIBRATING inserted between CONFIGURED and READY;
# READY requires a BOUND contract + passing calibration.
RUN_LIFECYCLE = [
    "CREATED",
    "CONFIGURED",
    "NEGOTIATING",
    "CALIBRATING",
    "READY",
    "RUNNING",
    "PAUSED",
    "COMPLETED",
    "FAILED",
    "ABORTED",
    "UNKNOWN",       # contact lost with simulator
    "RECOVERING",    # resuming from checkpoint
]

VALID_TRANSITIONS = {
    "CREATED": ["CONFIGURED"],
    "CONFIGURED": ["NEGOTIATING", "FAILED"],
    "NEGOTIATING": ["CALIBRATING", "FAILED"],
    "CALIBRATING": ["READY", "FAILED"],
    "READY": ["RUNNING", "PAUSED", "FAILED", "ABORTED"],
    "RUNNING": ["PAUSED", "COMPLETED", "FAILED", "ABORTED"],
    "PAUSED": ["RUNNING", "READY", "FAILED", "ABORTED"],
    "COMPLETED": [],
    "FAILED": [],
    "ABORTED": [],
    "UNKNOWN": ["RECOVERING", "FAILED"],
    "RECOVERING": ["RUNNING", "PAUSED", "FAILED"],
}


class UnsupportedCapability(RuntimeError):
    """Raised when an adapter lacks a declared capability."""


@dataclass
class BoundContext:
    """Per-run execution context produced at calibration pass."""

    binding_id: str
    manifest_hash: str
    tick_duration_ns: int
    speed_factor: float
    decimation: dict[str, int]  # signal_id -> integer decimation factor
    unit_mode: str  # "canonical" | "native"
    buffer_ticks: int
    snapshot_interval_ticks: int | None


@dataclass
class SignalSample:
    run_id: str
    tick: int
    sim_time_ns: int
    seq: int
    signal_id: str
    value: Any
    quality: str  # GOOD | SUSPECT | STALE | DROPPED_OUT | OUT_OF_RANGE | ...


@dataclass
class CommandRequest:
    run_id: str
    command_id: str
    target_component_ref: str
    value: Any
    unit: str
    effective_tick: int  # first tick >= receipt (tick-boundary rule)
    idempotency_key: str | None = None


@dataclass
class CommandResult:
    command_id: str
    status: Literal["accepted", "rejected", "applied", "completed"]
    reason: str | None = None
    applied_tick: int | None = None
    applied_value: Any | None = None  # actual-applied (not requested)


@dataclass
class Snapshot:
    run_id: str
    tick: int
    sim_time_ns: int
    manifest_hash: str
    snapshot_format_version: str
    build_hash: str
    payload: dict[str, Any]
    sha256: str


class SimulatorAdapter:
    """Layer-B adapter interface every simulator pack implements.

    The twin never touches a simulator directly; it talks to this adapter.
    One adapter instance per run; one process/container per run (v1 rule).
    """

    def __init__(self, manifest: CapabilityManifest, ctx: BoundContext):
        self.manifest = manifest
        self.ctx = ctx
        self._capabilities = manifest.capabilities

    # ---- capability gating ------------------------------------------------

    def _require(self, flag: str, operation: str) -> None:
        if not getattr(self._capabilities, flag, False):
            raise UnsupportedCapability(
                f"Simulator {self.manifest.simulator.simulator_id} does not declare "
                f"capability '{flag}' required for {operation}."
            )

    # ---- lifecycle --------------------------------------------------------

    def initialise(self, seed: int) -> None:
        """Initialise simulator with scenario seed (Layer B entry point)."""
        self._require("supports_step", "initialise")
        raise NotImplementedError

    def step(self, dt_s: float) -> list[SignalSample]:
        """Advance one tick; return observed signal samples for this tick."""
        self._require("supports_step", "step")
        raise NotImplementedError

    def set_parameters(self, parameters: dict[str, Any]) -> None:
        """Set mutable parameters (respecting manifest mutability rules)."""
        raise NotImplementedError

    def apply_command(self, request: CommandRequest) -> CommandResult:
        """Queue a command for application at effective_tick."""
        self._require("supports_dry_run_commands", "apply_command")
        raise NotImplementedError

    def get_observed_signals(self, signal_ids: list[str]) -> dict[str, Any]:
        """Latest observed values for the given signals."""
        raise NotImplementedError

    def get_true_state(self, debug: bool = False) -> dict[str, Any]:
        """Hidden simulator truth; only if supports_true_state_debug + role allowed."""
        self._require("supports_true_state_debug", "get_true_state")
        raise NotImplementedError

    def snapshot(self) -> Snapshot:
        """Content-addressed snapshot at current tick."""
        self._require("snapshot", "snapshot")
        raise NotImplementedError

    def restore(self, snapshot: Snapshot) -> None:
        """Restore simulator state from a verified snapshot."""
        self._require("restore", "restore")
        raise NotImplementedError

    def schedule_fault(self, fault_id: str, start_tick: int, severity: float) -> None:
        """Inject a scheduled fault."""
        self._require("fault_schedule_injection", "schedule_fault")
        raise NotImplementedError

    def reset(self, seed: int) -> None:
        """Reset simulator to initial state with a new seed."""
        raise NotImplementedError

    # ---- helpers ----------------------------------------------------------

    def decimate(self, signal_id: str, value: Any, tick: int) -> Any:
        """Apply the negotiated integer decimation for a signal (no-op by default)."""
        return value

    def to_canonical_unit(self, signal_id: str, value: Any) -> Any:
        """Convert native unit to canonical SI per manifest conversion."""
        return value


__all__ = [
    "SimulatorAdapter",
    "BoundContext",
    "SignalSample",
    "CommandRequest",
    "CommandResult",
    "Snapshot",
    "RUN_LIFECYCLE",
    "VALID_TRANSITIONS",
    "UnsupportedCapability",
]
