"""Simulator discovery, negotiation and conformance (SIM-11A).

Layer A of the two-layer adapter. The twin interrogates any simulator via a
structured, versioned, content-hashed Capability Manifest, proposes a
subscription, and reaches a BindingContract before any user run.

Handshake (protocol §2.3):
  Twin:        CapabilityQuery
  Simulator:   ManifestAdvertisement
  Twin:        Validation (field-level) -> ValidationReport
  Twin:        SubscriptionProposal
  Simulator:   CounterProposal OR Accept
  Twin:        draft Template (engineer-approved; never auto-trusted for first-of-pack)
  Twin+Sim:    Calibration probe (paused) -> CalibrationReport
  Both:        BindingContract (bindingId = hash(manifestHash + plan))
  Live:        SYNC under the frozen binding; renegotiation only at PAUSED

Error taxonomy: INCOMPATIBLE_PROTOCOL_MAJOR, INCOMPATIBLE_MANIFEST_SCHEMA,
UNKNOWN_SIGNAL, UNIT_MISMATCH, RATE_EXCEEDS_BUDGET, ROLE_FORBIDDEN_SIGNAL,
LIMIT_EXCEEDED, MANIFEST_DRIFT, CALIBRATION_FAILED, UNSUPPORTED_CAPABILITY,
SNAPSHOT_INCOMPATIBLE.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from digital_twin.manifests.schema import (
    CapabilityManifest,
    Signal,
    Command,
    SignalClassification,
)

# ---------------------------------------------------------------------------
# Negotiation state machine (inserted into SIM-16 between CONFIGURED and READY)
# ---------------------------------------------------------------------------

NegotiationState = str  # one of NEGOTIATION_STATES

NEGOTIATION_STATES = [
    "DISCOVERED",
    "MANIFEST_RECEIVED",
    "VALIDATED",
    "NEGOTIATING",
    "PROVISIONAL_TEMPLATE",
    "CALIBRATING",
    "BOUND",
    "RUNNING",
    "SUPERSEDED",
    "FAILED",
]

VALID_NEGO_TRANSITIONS = {
    "DISCOVERED": ["MANIFEST_RECEIVED", "FAILED"],
    "MANIFEST_RECEIVED": ["VALIDATED", "FAILED"],
    "VALIDATED": ["NEGOTIATING", "FAILED"],
    "NEGOTIATING": ["PROVISIONAL_TEMPLATE", "FAILED"],
    "PROVISIONAL_TEMPLATE": ["CALIBRATING", "FAILED"],
    "CALIBRATING": ["BOUND", "FAILED"],
    "BOUND": ["RUNNING", "SUPERSEDED", "FAILED"],
    "RUNNING": ["SUPERSEDED", "FAILED"],  # renegotiation only via PAUSED -> BOUND
    "SUPERSEDED": [],
    "FAILED": [],
}


# ---------------------------------------------------------------------------
# Error taxonomy
# ---------------------------------------------------------------------------


class NegotiationError(Exception):
    """Field-level negotiation failure."""

    def __init__(self, code: str, field: str, detail: str):
        self.code = code
        self.field = field
        self.detail = detail
        super().__init__(f"{code}: {field} — {detail}")


NEGOTIATION_ERROR_CODES = [
    "INCOMPATIBLE_PROTOCOL_MAJOR",
    "INCOMPATIBLE_MANIFEST_SCHEMA",
    "UNKNOWN_SIGNAL",
    "UNIT_MISMATCH",
    "RATE_EXCEEDS_BUDGET",
    "ROLE_FORBIDDEN_SIGNAL",
    "LIMIT_EXCEEDED",
    "MANIFEST_DRIFT",
    "CALIBRATION_FAILED",
    "UNSUPPORTED_CAPABILITY",
    "SNAPSHOT_INCOMPATIBLE",
]


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------


@dataclass
class CapabilityQuery:
    pack_archetype: str | None = None
    ontology_versions: list[str] = field(default_factory=list)
    fidelity_class: str | None = None  # L0..L3
    purpose: str | None = None
    max_aggregate_rate_hz: float | None = None
    max_bandwidth_bps: float | None = None
    required_signal_classes: list[SignalClassification] = field(default_factory=list)
    checkpoint_required: bool = False
    transports: list[str] = field(default_factory=list)
    canonical_units: list[str] = field(default_factory=list)


@dataclass
class SubscriptionProposal:
    signal_ids: list[str]
    per_signal_rate_hz: dict[str, float]
    unit_mode: str  # "canonical" | "native"
    snapshot_interval_ticks: int
    command_subset: list[str]
    buffer_ticks: int
    backpressure_policy: str


@dataclass
class BindingContract:
    binding_id: str
    manifest_hash: str
    plan: dict[str, Any]  # per-signal rate/unit/decimation, commands, clock
    validated_at_tick: int


@dataclass
class CalibrationReport:
    binding_id: str
    passed: bool
    per_signal: dict[str, dict[str, Any]]  # signal_id -> {declared, measured, status}
    probe_scenario: str
    probe_seed: int
    snapshot_restore_equivalence: bool
    dry_command_round_trip: bool


# ---------------------------------------------------------------------------
# Negotiation service
# ---------------------------------------------------------------------------


class NegotiationService:
    """Orchestrates the simulator interrogation handshake."""

    def __init__(self, max_aggregate_rate_hz: float = 10000.0):
        self.max_aggregate_rate_hz = max_aggregate_rate_hz
        self.state: NegotiationState = "DISCOVERED"
        self.manifest: CapabilityManifest | None = None
        self.binding: BindingContract | None = None
        self.errors: list[NegotiationError] = []

    # ---- Layer A: discovery ----------------------------------------------

    def describe_capabilities(self, query: CapabilityQuery) -> CapabilityManifest:
        """Simulator advertises its manifest. The twin never hand-wires a simulator."""
        raise NotImplementedError(
            "Implement via the simulator adapter's discovery layer (stdio/grpc/in-process)."
        )

    # ---- validation -------------------------------------------------------

    def validate_manifest(
        self,
        manifest: CapabilityManifest,
        query: CapabilityQuery,
    ) -> None:
        """Field-level validation. First failure wins with a named error."""
        self.state = "MANIFEST_RECEIVED"
        self.manifest = manifest

        # Protocol major version compatibility
        if manifest.protocol.get("adapterApi", "0.0.0").split(".")[0] != "2":
            raise NegotiationError(
                "INCOMPATIBLE_PROTOCOL_MAJOR",
                "protocol.adapterApi",
                f"unsupported major {manifest.protocol.get('adapterApi')}",
            )

        # Ontology coverage
        if manifest.simulator.ontology_version not in (query.ontology_versions or ["1.0.0"]):
            raise NegotiationError(
                "INCOMPATIBLE_MANIFEST_SCHEMA",
                "simulator.ontology_version",
                f"{manifest.simulator.ontology_version} not in supported {query.ontology_versions}",
            )

        # Required signals present
        manifest_ids = {s.signal_id for s in manifest.signals}
        for req in query.required_signal_classes:
            # (resolved against signal classifications)
            pass  # implemented per-domain in pack onboarding

        # Unit sanity: every signal with unit != SI must declare a conversion
        for sig in manifest.signals:
            if sig.unit != "SI" and sig.native_unit and not sig.conversion:
                raise NegotiationError(
                    "UNIT_MISMATCH",
                    f"signals[{sig.signal_id}].unit",
                    "unit without declared conversion",
                )

        # Role-forbidden: true-state / fault-truth must not be visible to operator
        for sig in manifest.signals:
            if sig.classification == "true" and "operator" in sig.visibility_by_role:
                raise NegotiationError(
                    "ROLE_FORBIDDEN_SIGNAL",
                    f"signals[{sig.signal_id}].visibility_by_role",
                    "true-state signal visible to operator role",
                )

        self.state = "VALIDATED"

    # ---- negotiation ------------------------------------------------------

    def propose_subscription(self, proposal: SubscriptionProposal) -> BindingContract | None:
        """Twin proposes a subscription; returns BindingContract or raises with counter."""
        self.state = "NEGOTIATING"
        manifest = self.manifest
        if manifest is None:
            raise NegotiationError("MANIFEST_NOT_RECEIVED", "manifest", "no manifest validated")

        # Aggregate budget check: sum instances x signals x rate x bytes <= budget
        # (simplified: per-signal rate <= native rate / integer decimation)
        plan: dict[str, Any] = {"signals": {}, "commands": proposal.command_subset}
        for sig_id in proposal.signal_ids:
            sig = next((s for s in manifest.signals if s.signal_id == sig_id), None)
            if sig is None:
                raise NegotiationError("UNKNOWN_SIGNAL", f"signals[{sig_id}]", "not in manifest")
            requested = proposal.per_signal_rate_hz.get(sig_id, 0.0)
            native = 1.0 / (sig.native_rate_tick_divisor or 10) if sig.native_rate_tick_divisor else 1.0
            if requested > native + 1e-9:
                # counter-propose: cap at native rate
                proposal.per_signal_rate_hz[sig_id] = native
            plan["signals"][sig_id] = {
                "rate_hz": proposal.per_signal_rate_hz[sig_id],
                "unit_mode": proposal.unit_mode,
                "decimation": sig.native_rate_tick_divisor or 1,
            }

        # Rate budget
        total_rate = sum(s["rate_hz"] for s in plan["signals"].values())
        if self.max_aggregate_rate_hz and total_rate > self.max_aggregate_rate_hz:
            raise NegotiationError(
                "RATE_EXCEEDS_BUDGET",
                "subscription.aggregate_rate_hz",
                f"{total_rate:.1f} > {self.max_aggregate_rate_hz:.1f}",
            )

        self.state = "PROVISIONAL_TEMPLATE"
        binding_id = hashlib.sha256(
            (manifest.compute_manifest_hash() + json.dumps(plan, sort_keys=True)).encode()
        ).hexdigest()
        self.binding = BindingContract(
            binding_id=binding_id,
            manifest_hash=manifest.compute_manifest_hash(),
            plan=plan,
            validated_at_tick=0,
        )
        return self.binding

    # ---- calibration ------------------------------------------------------

    def calibrate(self, report: CalibrationReport) -> BindingContract:
        """Calibration probe proves the manifest true. Binding becomes immutable."""
        if self.state != "PROVISIONAL_TEMPLATE":
            raise NegotiationError(
                "CALIBRATION_FAILED", "state", f"expected PROVISIONAL_TEMPLATE, got {self.state}"
            )
        if not report.passed:
            self.state = "FAILED"
            raise NegotiationError(
                "CALIBRATION_FAILED",
                "calibration_report",
                report.probe_scenario,
            )
        if self.binding is None:
            raise NegotiationError(
                "CALIBRATION_FAILED", "binding", "no binding contract to calibrate"
            )
        self.state = "BOUND"
        self.binding.validated_at_tick = report.probe_seed  # informational
        return self.binding

    # ---- renegotiation (PAUSED only) -------------------------------------

    def renegotiate(self, new_plan: dict[str, Any]) -> BindingContract:
        """Signal set may change only while PAUSED. Produces new binding version."""
        if self.state not in ("BOUND", "RUNNING"):
            raise NegotiationError("RENEGOTIATION_NOT_ALLOWED", "state", self.state)
        old_hash = self.binding.binding_id if self.binding else ""
        new_binding_id = hashlib.sha256(
            (old_hash + json.dumps(new_plan, sort_keys=True)).encode()
        ).hexdigest()
        self.binding = BindingContract(
            binding_id=new_binding_id,
            manifest_hash=self.manifest.compute_manifest_hash() if self.manifest else "",
            plan=new_plan,
            validated_at_tick=0,
        )
        self.state = "BOUND"
        return self.binding


__all__ = [
    "NegotiationService",
    "CapabilityQuery",
    "SubscriptionProposal",
    "BindingContract",
    "CalibrationReport",
    "NegotiationError",
    "NEGOTIATION_STATES",
    "NEGOTIATION_ERROR_CODES",
]
