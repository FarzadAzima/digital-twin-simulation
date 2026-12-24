"""Simulator Capability Manifest schema (ADR-001 / protocol §3).

A simulator self-describes via an immutable, content-hashed manifest. The twin
interrogates the simulator at bind time; the manifest is never hand-maintained
(it is generated from the simulator's sensor/actuator/component registries) and
is validated + calibrated before any user run.

See SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md section 3.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Enumerations / aliases
# ---------------------------------------------------------------------------

SignalClassification = Literal[
    "true",
    "observed",
    "calculated",
    "commanded",
    "feedback",
    "environment",
    "event",
    "static",
]

VisibilityRole = Literal["operator", "engineer", "instructor", "maintenance", "manager"]

UnitSystem = Literal["SI", "native", "mixed"]

FidelityLevel = Literal["L0", "L1", "L2", "L3"]

SnapshotSupport = Literal["none", "full"]

Transport = Literal["stdio", "grpc", "in-process"]

CommandType = Literal["absolute", "incremental", "rate", "mode"]

Mutability = Literal["preRunOnly", "livePaused", "liveRunning"]

EnvSource = Literal["simulatorGenerated", "scenarioDriven", "twinSupplied"]

SyncDomain = Literal["single", "distributed"]

FailureBehaviour = Literal["clamp", "reject", "hold", "springToSafe", "brake"]


# ---------------------------------------------------------------------------
# Identity / version (four independent version axes — never collapsed)
# ---------------------------------------------------------------------------


class SimulatorIdentity(BaseModel):
    model_config = ConfigDict(frozen=True)

    simulator_id: str = Field(
        ...,
        description="Stable, namespaced simulator id, e.g. 'wind-turbine'.",
    )
    pack_id: str = Field(..., description="Pack the templates bind to.")
    simulator_version: str = Field(..., description="SemVer of the simulator build.")
    build_hash: str = Field(
        ...,
        description="Exact build / artifact digest. Snapshot restore requires same build.",
    )
    manifest_schema_version: str = Field(
        default="1.0.0",
        description="Schema of this manifest document.",
    )
    adapter_protocol_version: str = Field(
        default="2.1.0",
        description="Adapter API version this manifest implements.",
    )
    ontology_version: str = Field(
        default="1.0.0",
        description="Canonical ontology (SIM-08) version referenced.",
    )
    unit_system: UnitSystem = Field(
        default="SI",
        description="Twin canonical unit system.",
    )
    supported_manifest_schema_versions: list[str] = Field(
        default_factory=lambda: ["1.0.0"],
    )
    author: str | None = None
    licence: Literal["none", "file", "server", "dongle"] = Field(
        default="none",
        description="Licence type; dongle/host-locked needs an explicit waiver host.",
    )
    fidelity_levels: dict[str, FidelityLevel] = Field(
        default_factory=dict,
        description="Per-subsystem fidelity class (SIM-03 L0-L3).",
    )
    manifest_hash: str | None = Field(
        default=None,
        description="sha256(canonical JSON) — set at publication.",
    )
    signature: str | None = Field(
        default=None,
        description="Optional signature for third-party packs (SIM-66).",
    )


# ---------------------------------------------------------------------------
# Physics model (Multiphysics)
# ---------------------------------------------------------------------------


class PhysicsComponent(BaseModel):
    model_config = ConfigDict(frozen=True)

    component_id: str
    governing_form: Literal["ODE", "DAE", "discrete-event", "algebraic", "hybrid"]
    lumped: bool = True
    spatial_segments: int | None = Field(
        default=None,
        description="Number of segments if spatially discretised (0-D lumped when None).",
    )
    retained_modes: list[str] = Field(default_factory=list)
    discarded_modes: list[str] = Field(default_factory=list)
    cut_off_frequencies_hz: dict[str, float] = Field(default_factory=dict)
    omission_list: list[str] = Field(
        default_factory=list,
        description="Explicitly modelled-out physics; 'not modelled' is acceptable, silence is not.",
    )
    conserved_quantities: list[str] = Field(default_factory=list)
    closure_tolerance: dict[str, float] = Field(
        default_factory=dict,
        description="Per conserved quantity closure tolerance (e.g. mass <=1e-6 L2).",
    )


class PhysicsModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    components: dict[str, PhysicsComponent] = Field(default_factory=dict)
    coupling_graph: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Edges: {source, target, relation, carrier, direction}.",
    )
    validity_envelope: dict[str, Any] = Field(
        default_factory=dict,
        description="Quantified operating envelope per component + edge behaviour.",
    )
    nonlinearities: list[str] = Field(
        default_factory=list,
        description="Saturation, dead-zone, backlash, stiction, hysteresis, stall, ...",
    )
    empirical_curves: dict[str, dict[str, Any]] = Field(
        default_factory=dict,
        description="Per curve: source, interpolation, grid resolution, extrapolation policy.",
    )


# ---------------------------------------------------------------------------
# Numerics
# ---------------------------------------------------------------------------


class Numerics(BaseModel):
    model_config = ConfigDict(frozen=True)

    integrator: Literal[
        "explicit-euler", "rk4", "implicit-trapezoidal", "bdf", "radau", "dae"
    ] = "rk4"
    fixed_step: bool = True
    multi_rate_subcycling: bool = False
    rtol: dict[str, float] = Field(default_factory=dict)
    atol: dict[str, float] = Field(default_factory=dict)
    dt_stability_s: float | None = Field(
        default=None,
        description="Maximum step for stability (derived, not guessed).",
    )
    dt_accuracy_s: float | None = Field(
        default=None,
        description="Step for accuracy (>=20 steps per period of highest retained mode).",
    )
    algebraic_loops: list[dict[str, Any]] = Field(
        default_factory=list,
        description="{loop_id, members, method, tolerance, max_iterations, delay_broken_s}.",
    )
    event_localisation: Literal["zero-crossing", "step-endpoint"] = "step-endpoint"
    invalid_state_detection: bool = True
    stiffness_rationale: str | None = None
    fmi_version: Literal["2.0", "3.0"] | None = None
    fmi_type: Literal["model-exchange", "co-simulation"] | None = None
    can_get_and_set_fmu_state: bool | None = None
    can_reject_timestep: bool | None = None


# ---------------------------------------------------------------------------
# Time model
# ---------------------------------------------------------------------------


class RateTable(BaseModel):
    model_config = ConfigDict(frozen=True)

    physics_substep_s: float | None = None
    sensor_period_s: float | None = None
    twin_telemetry_s: float | None = None
    kpi_tick_s: float | None = None


class TimeModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    tick_duration_ns: int | None = Field(
        default=None,
        description="Fixed-step tick duration in ns. Integer tick x dt is the time authority.",
    )
    variable_step_policy: str | None = None
    time_origin: str | None = None
    speed_factors: list[float] = Field(default_factory=lambda: [0.1, 0.25, 1.0, 4.0, 10.0, 60.0])
    supports_pause: bool = True
    supports_step: bool = True
    supports_fast_forward: bool = True
    multi_rate: RateTable = Field(default_factory=RateTable)


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------


class Determinism(BaseModel):
    model_config = ConfigDict(frozen=True)

    rng_algorithm: str = "pcg64"
    stream_topology: str = (
        "streamID = hash(masterSeed, subsystem) — adding a sensor must not reseed the wind."
    )
    reproducibility_class: Literal[
        "bit-identical-same-arch", "tolerant-cross-arch", "nondeterministic"
    ] = "tolerant-cross-arch"
    cross_machine_caveats: list[str] = Field(default_factory=list)
    gpu: bool = False
    gpu_deterministic_mode: Literal["bit-exact", "tolerant", "none"] | None = None


# ---------------------------------------------------------------------------
# Topology
# ---------------------------------------------------------------------------


class TopologyNode(BaseModel):
    model_config = ConfigDict(frozen=True)

    node_type: str
    cardinality_pattern: str  # e.g. "turbine.rotor x N", "dam.gate[] x G"
    max_instances: int | None = None


class TopologyEdge(BaseModel):
    model_config = ConfigDict(frozen=True)

    source: str
    target: str
    relation: Literal[
        "contains", "drives", "measures", "flowsInto", "connectedTo", "supplies", "dependsOn"
    ]
    carrier: str | None = None
    direction: Literal["one-way", "bidirectional"] = "one-way"
    transport_delay_s: float | None = None


class Topology(BaseModel):
    model_config = ConfigDict(frozen=True)

    nodes: list[TopologyNode] = Field(default_factory=list)
    edges: list[TopologyEdge] = Field(default_factory=list)
    dynamic_topology_events: list[str] = Field(
        default_factory=list,
        description="Runtime topology changes only as declared events, never silent mutation.",
    )
    sync_domain: SyncDomain = "single"


# ---------------------------------------------------------------------------
# Signal catalogue (the heart of the manifest)
# ---------------------------------------------------------------------------


class Signal(BaseModel):
    model_config = ConfigDict(frozen=True)

    signal_id: str = Field(
        ...,
        description="Stable, never reused, namespaced pattern e.g. wind.turbine.{id}.bearing.temp.",
    )
    component_ref: str
    display_name: str | None = None
    description: str | None = None
    quantity_kind: str | None = Field(
        default=None,
        description="Canonical semantics (temperature, power, level, flowRate, ...).",
    )
    ontology_class: str | None = None
    unit: str  # UCUM canonical SI unit
    native_unit: str | None = None
    conversion: dict[str, float] | None = Field(
        default=None,
        description="Affine {scale, offset} or ref to lookup table when unit != native_unit.",
    )
    value_type: Literal["float64", "int64", "bool", "enum", "string"] = "float64"
    enum_values: list[str] | None = None
    classification: SignalClassification
    visibility_by_role: list[VisibilityRole] = Field(default_factory=list)
    range_min: float | None = None
    range_max: float | None = None
    hard_limits: dict[str, float] | None = None
    resolution: float | None = None
    quantisation_step: float | None = None
    native_rate_tick_divisor: int | None = Field(
        default=None,
        description="Production rate anchored to tick (ceiling; negotiation decimates).",
    )
    native_rate_period_s: float | None = None
    min_rate_for_fidelity_hz: float | None = Field(
        default=None,
        description="Anti-aliasing guidance; decimation below needs declared averaging kernel.",
    )
    aggregation: Literal["sum", "mean", "max"] | None = Field(
        default=None,
        description="Roll-up rule for grouped/farm/cascade KPIs.",
    )
    sensor_model_ref: str | None = None
    quality_semantics: list[str] = Field(default_factory=list)
    stale_after_multiplier: float = Field(default=3.0)
    pipeline_latency_ticks: int | None = None
    interpolation: Literal["step", "linear", "circular", "cumulative", "none"] = "step"
    derivative_available: bool = False
    cumulative: bool = False
    datum: dict[str, Any] | None = Field(
        default=None,
        description="Datum/declaration for level-like signals (e.g. {kind: elevation_m_a.s.l., datum_elevation_m: 350.0}).",
    )


# ---------------------------------------------------------------------------
# Commands / actuators
# ---------------------------------------------------------------------------


class Command(BaseModel):
    model_config = ConfigDict(frozen=True)

    command_id: str
    target_component_ref: str
    command_type: CommandType = "absolute"
    unit: str
    range_min: float | None = None
    range_max: float | None = None
    resolution: float | None = None
    enum_values: list[str] | None = None
    feedback_signal_id: str | None = Field(
        default=None,
        description="Observed signal proving the physical effect (closed-loop evidence).",
    )
    rate_limit: float | None = None
    travel_time_s: float | None = None
    dead_time_ticks: int = 0
    saturation_behaviour: FailureBehaviour = "clamp"
    stiction_backlash: bool = False
    interlocks: list[str] = Field(
        default_factory=list,
        description="Preconditions the simulator enforces regardless of UI.",
    )
    ack_semantics: list[str] = Field(
        default_factory=lambda: ["accepted", "rejected", "applied", "completed"],
    )
    idempotency_key: bool = True
    command_expiry_ticks: int | None = None
    mutable_while_running: bool = False
    permitted_roles: list[VisibilityRole] = Field(default_factory=list)
    fail_safe_on_timeout: FailureBehaviour = "hold"
    fail_safe_on_fault: FailureBehaviour = "hold"


# ---------------------------------------------------------------------------
# Parameters & environment inputs
# ---------------------------------------------------------------------------


class Parameter(BaseModel):
    model_config = ConfigDict(frozen=True)

    parameter_id: str
    unit: str | None = None
    range_min: float | None = None
    range_max: float | None = None
    default: Any = None
    mutability: Mutability = "preRunOnly"
    group: Literal[
        "geometry", "sensor", "controller", "scenario"
    ] = "scenario"
    affects_determinism: bool = False
    permitted_roles: list[VisibilityRole] = Field(default_factory=list)


class EnvironmentInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    input_id: str
    source: EnvSource
    unit: str | None = None
    range_min: float | None = None
    range_max: float | None = None
    rate_hz: float | None = None
    profile_format: str | None = None
    stochastic_model: str | None = Field(
        default=None,
        description="E.g. Kaimal/Mann + IEC class; hydrograph shape + return period.",
    )
    boundary_correlations: list[str] = Field(default_factory=list)
    realised_series_archived: bool = True


# ---------------------------------------------------------------------------
# Faults
# ---------------------------------------------------------------------------


class Fault(BaseModel):
    model_config = ConfigDict(frozen=True)

    fault_id: str
    fault_class: Literal[
        "process", "sensor", "actuator", "environment"
    ] = "process"
    target_patterns: list[str]
    physical_parameter_modified: str | None = Field(
        default=None,
        description="The physical parameter changed (never a single-channel signal hack).",
    )
    severity_min: float = 0.0
    severity_max: float = 1.0
    severity_physical_mapping: dict[str, Any] = Field(default_factory=dict)
    onset_profile: Literal["step", "ramp", "exponential"] = "step"
    onset_time_constant_s: float | None = None
    duration_s: float | None = None
    recovery_s: float | None = None
    propagation_path: list[str] = Field(default_factory=list)
    signature_signal_ids: list[str] = Field(
        default_factory=list,
        description="Observable signals the fault affects (for twin alarm rules).",
    )
    min_detectable_severity: float | None = None
    ground_truth_visibility: list[VisibilityRole] = Field(
        default_factory=list,
        description="Fault truth is declared but gated; never in an operator subscription.",
    )


# ---------------------------------------------------------------------------
# Checkpoint
# ---------------------------------------------------------------------------


class Checkpoint(BaseModel):
    model_config = ConfigDict(frozen=True)

    snapshot_support: SnapshotSupport = "full"
    snapshot_format_version: str = "1.0.0"
    includes_dynamic_state: bool = True
    includes_discrete_state: bool = True
    includes_algebraic_lag: bool = True
    includes_controller_integrators: bool = True
    includes_actuator_positions: bool = True
    includes_rng_stream_positions: bool = True
    includes_disturbance_phase: bool = True
    includes_scheduled_events: bool = True
    includes_pending_commands: bool = True
    includes_solver_internals: bool = True
    includes_cumulative_integrals: bool = True
    estimated_size_bytes: int | None = None
    restore_compatibility: str = "same-build"


# ---------------------------------------------------------------------------
# Limits & capabilities
# ---------------------------------------------------------------------------


class Limits(BaseModel):
    model_config = ConfigDict(frozen=True)

    max_instances: int | None = None
    max_runs_concurrent: int | None = None
    max_aggregate_rate_hz: float | None = None
    max_signal_count_expanded: int | None = None
    estimated_cpu_per_run: str | None = None
    max_signal_count_expanded_deprecated: int | None = None


class Capabilities(BaseModel):
    model_config = ConfigDict(frozen=True)

    supports_step: bool = True
    supports_speed_factors: bool = True
    supports_dynamic_decimation: bool = False
    supports_dry_run_commands: bool = True
    supports_true_state_debug: bool = False
    supports_branching: bool = True
    snapshot: bool = True
    restore: bool = True
    fault_schedule_injection: bool = True
    transports: list[Transport] = Field(default_factory=lambda: ["in-process"])


# ---------------------------------------------------------------------------
# Top-level manifest
# ---------------------------------------------------------------------------


class CapabilityManifest(BaseModel):
    model_config = ConfigDict(frozen=True)

    manifest_schema_version: str = "1.0.0"
    protocol: dict[str, str] = Field(
        default_factory=lambda: {"adapterApi": "2.1.0", "discoveryApi": "1.0.0"}
    )
    simulator: SimulatorIdentity
    physics_model: PhysicsModel = Field(default_factory=PhysicsModel)
    numerics: Numerics = Field(default_factory=Numerics)
    time_model: TimeModel = Field(default_factory=TimeModel)
    determinism: Determinism = Field(default_factory=Determinism)
    topology: Topology = Field(default_factory=Topology)
    signals: list[Signal] = Field(default_factory=list)
    commands: list[Command] = Field(default_factory=list)
    parameters: list[Parameter] = Field(default_factory=list)
    environment_inputs: list[EnvironmentInput] = Field(default_factory=list)
    faults: list[Fault] = Field(default_factory=list)
    checkpoint: Checkpoint = Field(default_factory=Checkpoint)
    limits: Limits = Field(default_factory=Limits)
    capabilities: Capabilities = Field(default_factory=Capabilities)
    extensions: dict[str, Any] = Field(default_factory=dict)

    def to_canonical_json(self) -> str:
        """Stable JSON for content hashing (manifest_hash)."""
        import json

        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))

    def compute_manifest_hash(self) -> str:
        import hashlib

        return hashlib.sha256(self.to_canonical_json().encode("utf-8")).hexdigest()


__all__ = [
    "CapabilityManifest",
    "Signal",
    "Command",
    "Fault",
    "SignalClassification",
    "SnapshotSupport",
]
