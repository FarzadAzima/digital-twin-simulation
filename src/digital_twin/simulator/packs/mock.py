"""Mock/simulated simulator pack (SIM-25).

Reference implementation of the simulator adapter interface. Provides a
scripted physics model that follows scenario profiles and simple
relationships, implementing the full adapter contract including:

- Capability manifest generation
- Discovery/negotiation (Layer A) with conformance testing
- Calibration probe support
- Full Layer-B adapter operations (step, commands, snapshot/restore, faults)
- Drift-injection test mode for validating the conformance kit

This pack supports early twin/UI development, demonstrations, and regression
tests without waiting for full physics models.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import hashlib
import json
import math

from digital_twin.manifests.schema import (
    CapabilityManifest, SimulatorIdentity, Signal, Command, Fault,
    Parameter, EnvironmentInput, Checkpoint, Numerics, TimeModel,
    Determinism, Topology, Limits, Capabilities,
)
from digital_twin.simulator.adapter import (
    SimulatorAdapter, BoundContext, SignalSample, CommandResult,
    CommandRequest, Snapshot,
)
from digital_twin.negotiation.service import (
    NegotiationService, CapabilityQuery, SubscriptionProposal,
    BindingContract, CalibrationReport,
)


@dataclass
class MockSimulatorParams:
    """Parameters for the mock simulator."""
    base_value: float = 100.0
    growth_rate: float = 0.01  # per second
    noise_level: float = 0.0
    drift_rate: float = 0.0
    response_time_s: float = 5.0
    max_value: float = 1000.0
    min_value: float = 0.0


# ---------------------------------------------------------------------------
# Mock simulator manifest
# ---------------------------------------------------------------------------


def build_manifest() -> CapabilityManifest:
    """Publish the mock simulator capability manifest."""
    return CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="mock-simulator",
            pack_id="mock-simulator",
            simulator_version="1.0.0",
            build_hash="mock-v1.0.0",
            ontology_version="1.0.0",
            fidelity_levels={
                "physics": "L0",
                "sensors": "L0",
                "actuators": "L0",
            },
        ),
        numerics=Numerics(
            integrator="explicit-euler",
            fixed_step=True,
            dt_stability_s=1.0,
            dt_accuracy_s=0.1,
        ),
        time_model=TimeModel(
            tick_duration_ns=1_000_000_000,  # 1 second tick
            speed_factors=[0.1, 0.25, 1.0, 4.0, 10.0, 60.0],
        ),
        determinism=Determinism(
            rng_algorithm="pcg64",
            reproducibility_class="bit-identical-same-arch",
        ),
        topology=Topology(
            nodes=[
                {"node_type": "mock.asset", "cardinality_pattern": "x N", "max_instances": 10},
                {"node_type": "mock.sensor", "cardinality_pattern": "x N"},
                {"node_type": "mock.actuator", "cardinality_pattern": "x N"},
            ],
            edges=[
                {"source": "mock.actuator", "target": "mock.asset",
                 "relation": "drives", "carrier": "control_signal"},
                {"source": "mock.asset", "target": "mock.sensor",
                 "relation": "measures", "carrier": "observation"},
            ],
            sync_domain="single",
        ),
        signals=[
            Signal(signal_id="mock.asset.{id}.value",
                   component_ref="mock.asset", unit="unit",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0.0, range_max=1000.0, native_rate_tick_divisor=1),
            Signal(signal_id="mock.asset.{id}.setpoint",
                   component_ref="mock.asset", unit="unit",
                   classification="commanded", visibility_by_role=["operator", "engineer"],
                   range_min=0.0, range_max=1000.0, native_rate_tick_divisor=1),
            Signal(signal_id="mock.asset.{id}.feedback",
                   component_ref="mock.asset", unit="unit",
                   classification="feedback", visibility_by_role=["operator", "engineer"],
                   range_min=0.0, range_max=1000.0, native_rate_tick_divisor=1),
            Signal(signal_id="mock.asset.{id}.true_value",
                   component_ref="mock.asset", unit="unit",
                   classification="true", visibility_by_role=["engineer", "instructor"],
                   range_min=0.0, range_max=1000.0, native_rate_tick_divisor=1),
        ],
        commands=[
            Command(command_id="setpoint.set", target_component_ref="mock.asset.actuator",
                    unit="unit", range_min=0.0, range_max=1000.0,
                    feedback_signal_id="mock.asset.{id}.feedback",
                    rate_limit=100.0, travel_time_s=1.0,
                    interlocks=[], permitted_roles=["operator", "engineer"]),
            Command(command_id="reset", target_component_ref="mock.asset",
                    unit="bool", range_min=0.0, range_max=1.0,
                    interlocks=[], permitted_roles=["operator", "engineer"]),
        ],
        parameters=[
            Parameter(parameter_id="base_value", unit="unit", default=100.0,
                      mutability="preRunOnly", group="geometry"),
            Parameter(parameter_id="growth_rate", unit="1/s", default=0.01,
                      mutability="livePaused", group="scenario"),
        ],
        environment_inputs=[
            EnvironmentInput(input_id="disturbance", source="scenarioDriven",
                             unit="unit", range_min=-100.0, range_max=100.0,
                             rate_hz=1.0),
        ],
        faults=[
            Fault(fault_id="stuck_sensor", fault_class="sensor",
                  target_patterns=["mock.asset.*.value"],
                  physical_parameter_modified="sensor_bias",
                  severity_min=0.0, severity_max=100.0,
                  onset_profile="step", signature_signal_ids=["value"],
                  min_detectable_severity=1.0,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="actuator_drift", fault_class="actuator",
                  target_patterns=["mock.asset.*.actuator"],
                  physical_parameter_modified="actuator_gain",
                  severity_min=0.0, severity_max=2.0,
                  onset_profile="ramp", onset_time_constant_s=60.0,
                  signature_signal_ids=["feedback", "value"],
                  min_detectable_severity=0.1,
                  ground_truth_visibility=["engineer", "instructor"]),
        ],
        checkpoint=Checkpoint(
            snapshot_support="full",
            includes_rng_stream_positions=True,
            includes_controller_integrators=True,
            includes_pending_commands=True,
        ),
        limits=Limits(max_instances=10, max_aggregate_rate_hz=1000.0),
        capabilities=Capabilities(
            supports_step=True, supports_speed_factors=True,
            supports_dynamic_decimation=False, supports_dry_run_commands=True,
            supports_true_state_debug=True, supports_branching=True,
            snapshot=True, restore=True, fault_schedule_injection=True,
        ),
    )


# ---------------------------------------------------------------------------
# Mock simulator adapter
# ---------------------------------------------------------------------------


class MockSimulatorAdapter(SimulatorAdapter):
    """Layer-B adapter for the mock simulator.

    Implements a simple first-order system:
        dy/dt = (setpoint - y) / response_time + disturbance + noise

    Supports drift injection mode for conformance testing.
    """

    def __init__(self, manifest: CapabilityManifest, ctx: BoundContext,
                 params: MockSimulatorParams | None = None,
                 drift_mode: bool = False):
        super().__init__(manifest, ctx)
        self.params = params or MockSimulatorParams()
        self.drift_mode = drift_mode
        self._drift_amount = 0.0

        # State
        self._value = self.params.base_value
        self._setpoint = self.params.base_value
        self._feedback = self.params.base_value
        self._true_value = self.params.base_value
        self._tick = 0
        self._seq = 0
        self._active_faults: dict[str, float] = {}
        self._disturbance = 0.0

        # Calibration mode
        self._calibration_mode = False
        self._calibration_results: dict[str, Any] = {}

    # ---- initialise / step ----------------------------------------------

    def initialise(self, seed: int) -> None:
        self._value = self.params.base_value
        self._setpoint = self.params.base_value
        self._feedback = self.params.base_value
        self._true_value = self.params.base_value
        self._tick = 0
        self._seq = 0
        self._active_faults = {}
        self._disturbance = 0.0
        self._drift_amount = 0.0

    def step(self, dt_s: float) -> list[SignalSample]:
        self._tick += 1
        self._seq += 1
        tick = self._tick
        sim_time_ns = tick * self.ctx.tick_duration_ns

        # Apply disturbance
        disturbance = self._disturbance

        # Apply fault effects
        stuck_severity = self._active_faults.get("stuck_sensor", 0.0)
        actuator_drift = self._active_faults.get("actuator_drift", 0.0)

        # First-order response toward setpoint
        target = self._setpoint
        if actuator_drift > 0:
            target *= (1.0 + actuator_drift * 0.1)

        response_factor = 1.0 - math.exp(-dt_s / max(self.params.response_time_s, 0.001))
        self._value += (target - self._value) * response_factor

        # Add drift (calibration mode) - applied directly to value
        if self.drift_mode:
            self._drift_amount += self.params.drift_rate * dt_s
            self._value += self._drift_amount * dt_s

        # Add sensor bias from stuck_sensor fault
        observed_value = self._value
        if stuck_severity > 0:
            observed_value += stuck_severity * 10.0

        # Add disturbance - applied directly to observed value
        observed_value += disturbance

        # Clamp
        self._value = max(self.params.min_value, min(self.params.max_value, self._value))
        observed_value = max(self.params.min_value, min(self.params.max_value, observed_value))

        # True state (unaffected by sensor bias)
        self._true_value = self._value

        # Feedback follows value with slight lag
        feedback_factor = 1.0 - math.exp(-dt_s / max(self.params.response_time_s * 0.5, 0.001))
        self._feedback += (observed_value - self._feedback) * feedback_factor

        samples = [
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"mock.asset.{self._asset_id}.value",
                         value=observed_value, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"mock.asset.{self._asset_id}.setpoint",
                         value=self._setpoint, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"mock.asset.{self._asset_id}.feedback",
                         value=self._feedback, quality="GOOD"),
        ]

        # True state signal (only if true_state_debug capability)
        if self.manifest.capabilities.supports_true_state_debug:
            samples.append(
                SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                             seq=self._seq,
                             signal_id=f"mock.asset.{self._asset_id}.true_value",
                             value=self._true_value, quality="GOOD"),
            )

        return samples

    # ---- commands -------------------------------------------------------

    def apply_command(self, request: CommandRequest) -> CommandResult:
        if request.command_id == "setpoint.set":
            target = float(request.value)
            target = max(self.params.min_value, min(self.params.max_value, target))
            self._setpoint = target
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=self._setpoint)
        if request.command_id == "reset":
            self._value = self.params.base_value
            self._setpoint = self.params.base_value
            self._feedback = self.params.base_value
            self._true_value = self.params.base_value
            self._active_faults = {}
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=0.0)
        return CommandResult(command_id=request.command_id, status="rejected",
                             reason=f"unknown command {request.command_id}")

    # ---- state access ---------------------------------------------------

    def get_observed_signals(self, signal_ids: list[str]) -> dict[str, Any]:
        return {sid: self._value for sid in signal_ids}

    def get_true_state(self, debug: bool = False) -> dict[str, Any]:
        if not self.manifest.capabilities.supports_true_state_debug:
            raise RuntimeError("true_state_debug not supported")
        return {
            "value": self._value,
            "true_value": self._true_value,
            "setpoint": self._setpoint,
            "feedback": self._feedback,
        }

    def snapshot(self) -> Snapshot:
        payload = {
            "value": self._value,
            "setpoint": self._setpoint,
            "feedback": self._feedback,
            "true_value": self._true_value,
            "active_faults": self._active_faults,
            "disturbance": self._disturbance,
            "drift_amount": self._drift_amount,
            "tick": self._tick,
        }
        payload_bytes = json.dumps(payload, sort_keys=True).encode()
        return Snapshot(
            run_id="run", tick=self._tick,
            sim_time_ns=self._tick * self.ctx.tick_duration_ns,
            manifest_hash=self.manifest.compute_manifest_hash(),
            snapshot_format_version="1.0.0",
            build_hash=self.manifest.simulator.build_hash,
            payload=payload,
            sha256=hashlib.sha256(payload_bytes).hexdigest(),
        )

    def restore(self, snapshot: Snapshot) -> None:
        from digital_twin.negotiation.service import NegotiationError
        if snapshot.build_hash != self.manifest.simulator.build_hash:
            raise NegotiationError("SNAPSHOT_INCOMPATIBLE", "build_hash",
                                   "snapshot build != simulator build")
        p = snapshot.payload
        self._value = p["value"]
        self._setpoint = p["setpoint"]
        self._feedback = p["feedback"]
        self._true_value = p["true_value"]
        self._active_faults = p.get("active_faults", {})
        self._disturbance = p.get("disturbance", 0.0)
        self._drift_amount = p.get("drift_amount", 0.0)
        self._tick = p["tick"]

    def schedule_fault(self, fault_id: str, start_tick: int, severity: float) -> None:
        self._active_faults[fault_id] = severity

    def reset(self, seed: int) -> None:
        self.initialise(seed)

    # ---- calibration support -------------------------------------------

    def enable_calibration_mode(self) -> None:
        self._calibration_mode = True
        self._drift_amount = 0.0

    def disable_calibration_mode(self) -> None:
        self._calibration_mode = False

    def get_calibration_results(self) -> dict[str, Any]:
        return dict(self._calibration_results)

    def set_disturbance(self, value: float) -> None:
        self._disturbance = value

    _asset_id: str = "a01"

    def set_asset_id(self, asset_id: str) -> None:
        self._asset_id = asset_id


# ---------------------------------------------------------------------------
# Mock simulator negotiation service (Layer A)
# ---------------------------------------------------------------------------


class MockNegotiationService(NegotiationService):
    """Negotiation service for the mock simulator.

    Implements Layer A of the adapter: discovery, validation, negotiation,
    and calibration. The mock simulator publishes its manifest and responds
    to subscription proposals with counter-proposals when needed.
    """

    def __init__(self, max_aggregate_rate_hz: float = 10000.0):
        super().__init__(max_aggregate_rate_hz=max_aggregate_rate_hz)
        self._manifest = build_manifest()
        self._calibration_passed = False

    def describe_capabilities(self, query: CapabilityQuery) -> CapabilityManifest:
        """Return the mock simulator manifest."""
        return self._manifest

    def validate_manifest(self, manifest: CapabilityManifest,
                          query: CapabilityQuery) -> None:
        """Validate manifest against twin expectations."""
        self.state = "MANIFEST_RECEIVED"

        # Check protocol compatibility
        if manifest.protocol.get("adapterApi", "0.0.0").split(".")[0] != "2":
            raise Exception("INCOMPATIBLE_PROTOCOL_MAJOR: "
                            f"unsupported {manifest.protocol.get('adapterApi')}")

        # Check required signals
        manifest_ids = {s.signal_id for s in manifest.signals}
        for req in query.required_signal_classes:
            matching = [s for s in manifest.signals
                        if s.classification == req]
            if not matching:
                raise Exception("UNKNOWN_SIGNAL: "
                                f"no signal of class {req} in manifest")

        self.state = "VALIDATED"

    def propose_subscription(self, proposal: SubscriptionProposal
                             ) -> BindingContract | None:
        """Propose a subscription binding."""
        self.state = "NEGOTIATING"
        manifest = self._manifest
        if manifest is None:
            raise Exception("MANIFEST_NOT_RECEIVED: no manifest validated")

        plan: dict[str, Any] = {"signals": {}, "commands": proposal.command_subset}
        for sig_id in proposal.signal_ids:
            sig = next((s for s in manifest.signals if s.signal_id == sig_id), None)
            if sig is None:
                raise Exception(f"UNKNOWN_SIGNAL: {sig_id} not in manifest")
            requested = proposal.per_signal_rate_hz.get(sig_id, 0.0)
            native = 1.0 / (sig.native_rate_tick_divisor or 10)
            if requested > native + 1e-9:
                proposal.per_signal_rate_hz[sig_id] = native
            plan["signals"][sig_id] = {
                "rate_hz": proposal.per_signal_rate_hz[sig_id],
                "unit_mode": proposal.unit_mode,
                "decimation": sig.native_rate_tick_divisor or 1,
            }

        total_rate = sum(s["rate_hz"] for s in plan["signals"].values())
        if self.max_aggregate_rate_hz and total_rate > self.max_aggregate_rate_hz:
            raise Exception(f"RATE_EXCEEDS_BUDGET: {total_rate:.1f} > "
                            f"{self.max_aggregate_rate_hz:.1f}")

        self.state = "PROVISIONAL_TEMPLATE"
        binding_id = hashlib.sha256(
            (manifest.compute_manifest_hash() + json.dumps(plan, sort_keys=True)).encode()
        ).hexdigest()
        binding = BindingContract(
            binding_id=binding_id,
            manifest_hash=manifest.compute_manifest_hash(),
            plan=plan,
            validated_at_tick=0,
        )
        return binding

    def calibrate(self, report: CalibrationReport) -> BindingContract:
        """Calibration probe proves the manifest true."""
        if self.state != "PROVISIONAL_TEMPLATE":
            raise Exception("CALIBRATION_FAILED: expected PROVISIONAL_TEMPLATE")
        if not report.passed:
            self.state = "FAILED"
            raise Exception(f"CALIBRATION_FAILED: {report.probe_scenario}")
        self.state = "BOUND"
        self._calibration_passed = True
        return self.binding

    def get_calibration_passed(self) -> bool:
        return self._calibration_passed


__all__ = [
    "MockSimulatorAdapter", "build_manifest", "MockNegotiationService",
    "MockSimulatorParams",
]
