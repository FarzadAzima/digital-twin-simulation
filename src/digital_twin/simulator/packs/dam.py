"""Dam / hydroelectric physics pack (SIM-28, SIM-29).

Simulates reservoir level, discharge and hydro generation using mass balance.
Physics:
  - Reservoir storage-level relation V(h) (must be monotone)
  - Inflow, evaporation/seepage losses
  - Turbine discharge, spillway discharge, gate opening
  - Penstock head, turbine efficiency, generator output
  - Downstream level and simplified routing delay
  - Operating rules: min/max level, environmental release

Water balance closes: dV/dt = Qin - Qout - losses.

All values are simulated truth; observed signals come from the sensor model
layer (SIM-19). True state exposed via get_true_state when authorised.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from digital_twin.manifests.schema import (
    CapabilityManifest, SimulatorIdentity, Signal, Command, Fault,
    Parameter, EnvironmentInput, Checkpoint, Numerics, TimeModel,
    Determinism, Topology, Limits, Capabilities,
)
from digital_twin.simulator.adapter import (
    SimulatorAdapter, BoundContext, SignalSample, CommandResult,
    CommandRequest, Snapshot,
)


# ---------------------------------------------------------------------------
# Physics parameters
# ---------------------------------------------------------------------------


@dataclass
class DamParams:
    # Reservoir geometry: V(h) = a * h^2 + b * h + c (monotone for h >= 0)
    storage_a: float = 1.0e6   # m^3 per m^2
    storage_b: float = 5.0e6   # m^3 per m
    storage_c: float = 1.0e8   # m^3 base storage
    min_operating_level_m: float = 380.0  # m a.s.l.
    max_operating_level_m: float = 420.0  # m a.s.l.
    dam_crest_m: float = 428.0  # m a.s.l.
    datum_elevation_m: float = 350.0  # m a.s.l. (level datum)
    # Turbine
    turbine_max_flow_m3_s: float = 500.0
    turbine_efficiency: float = 0.90
    generator_efficiency: float = 0.96
    # Spillway
    spillway_cd: float = 0.6
    spillway_width_m: float = 50.0
    spillway_crest_m: float = 420.0  # m a.s.l.
    # Seepage
    seepage_coefficient_m3_s_per_m: float = 0.05
    # Evaporation
    evaporation_rate_m_per_s: float = 1.0e-8
    # Safety threshold parameters (alarm setpoints)
    alarm_high_level_m: float = 415.0
    alarm_low_level_m: float = 385.0
    alarm_freeboard_margin_m: float = 5.0
    alarm_discharge_capacity_m3_s: float = 1000.0
    alarm_seepage_m3_s: float = 5.0
    alarm_level_rise_m_per_h: float = 0.5


# ---------------------------------------------------------------------------
# Manifest for the dam pack
# ---------------------------------------------------------------------------


def build_manifest() -> CapabilityManifest:
    """Publish the dam/hydro capability manifest (SIM-28 deliverable)."""
    return CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="dam-hydro",
            pack_id="dam-hydro",
            simulator_version="1.0.0",
            build_hash="dam-v1.0.0",
            ontology_version="1.0.0",
            fidelity_levels={
                "reservoir": "L2",
                "turbine": "L2",
                "spillway": "L2",
                "routing": "L1",
            },
        ),
        numerics=Numerics(
            integrator="rk4",
            fixed_step=True,
            dt_stability_s=1.0,
            dt_accuracy_s=0.5,
        ),
        time_model=TimeModel(
            tick_duration_ns=1_000_000_000,  # 1 s physics tick
            speed_factors=[0.1, 0.25, 1.0, 4.0, 10.0, 60.0],
        ),
        determinism=Determinism(
            rng_algorithm="pcg64",
            reproducibility_class="tolerant-cross-arch",
        ),
        topology=Topology(
            nodes=[
                {"node_type": "dam.reservoir", "cardinality_pattern": "x N", "max_instances": 20},
                {"node_type": "dam.turbine", "cardinality_pattern": "x N"},
                {"node_type": "dam.gate", "cardinality_pattern": "x N"},
                {"node_type": "dam.downstream", "cardinality_pattern": "x N"},
            ],
            edges=[
                {"source": "dam.reservoir", "target": "dam.turbine",
                 "relation": "flowsInto", "carrier": "water"},
                {"source": "dam.reservoir", "target": "dam.downstream",
                 "relation": "flowsInto", "carrier": "water"},
                {"source": "dam.gate", "target": "dam.reservoir",
                 "relation": "drives", "carrier": "discharge_control"},
            ],
            sync_domain="single",
        ),
        signals=[
            # Observed (operator visible)
            Signal(signal_id="dam.reservoir.{id}.level_m",
                   component_ref="dam.reservoir", unit="m",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=350, range_max=450,
                   datum={"kind": "elevation_m_a.s.l.", "datum_elevation_m": 350.0},
                   native_rate_tick_divisor=1,
                   interpolation="linear"),
            Signal(signal_id="dam.reservoir.{id}.downstream_level_m",
                   component_ref="dam.downstream", unit="m",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=340, range_max=400,
                   datum={"kind": "elevation_m_a.s.l.", "datum_elevation_m": 340.0},
                   native_rate_tick_divisor=1,
                   interpolation="linear"),
            Signal(signal_id="dam.reservoir.{id}.inflow_m3_s",
                   component_ref="dam.reservoir", unit="m^3/s",
                   classification="environment", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=5000, native_rate_tick_divisor=1),
            Signal(signal_id="dam.reservoir.{id}.outflow_m3_s",
                   component_ref="dam.reservoir", unit="m^3/s",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=5000, native_rate_tick_divisor=1),
            Signal(signal_id="dam.reservoir.{id}.turbine_flow_m3_s",
                   component_ref="dam.turbine", unit="m^3/s",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=500, native_rate_tick_divisor=1),
            Signal(signal_id="dam.reservoir.{id}.power_w",
                   component_ref="dam.turbine", unit="W",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=500_000_000, native_rate_tick_divisor=1),
            Signal(signal_id="dam.reservoir.{id}.turbine_vibration_mm_s",
                   component_ref="dam.turbine", unit="mm/s",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=50, native_rate_tick_divisor=5),
            Signal(signal_id="dam.reservoir.{id}.gate_position_pct",
                   component_ref="dam.gate", unit="%",
                   classification="feedback", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=100, native_rate_tick_divisor=1),
            Signal(signal_id="dam.reservoir.{id}.spillway_position_pct",
                   component_ref="dam.gate", unit="%",
                   classification="feedback", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=100, native_rate_tick_divisor=1),
            Signal(signal_id="dam.reservoir.{id}.pressure_piezometer_m",
                   component_ref="dam.reservoir", unit="m",
                   classification="observed", visibility_by_role=["engineer"],
                   range_min=0, range_max=100, native_rate_tick_divisor=10),
            Signal(signal_id="dam.reservoir.{id}.displacement_mm",
                   component_ref="dam.reservoir", unit="mm",
                   classification="observed", visibility_by_role=["engineer"],
                   range_min=-100, range_max=100, native_rate_tick_divisor=10),
            Signal(signal_id="dam.reservoir.{id}.rainfall_mm_h",
                   component_ref="dam.reservoir", unit="mm/h",
                   classification="environment", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=200, native_rate_tick_divisor=10),
            Signal(signal_id="dam.reservoir.{id}.seepage_m3_s",
                   component_ref="dam.reservoir", unit="m^3/s",
                   classification="observed", visibility_by_role=["engineer"],
                   range_min=0, range_max=100, native_rate_tick_divisor=10),
            # True state (engineer/instructor only)
            Signal(signal_id="dam.reservoir.{id}.true_storage_m3",
                   component_ref="dam.reservoir", unit="m^3",
                   classification="true", visibility_by_role=["engineer", "instructor"],
                   range_min=0, range_max=1_000_000_000, native_rate_tick_divisor=1),
            Signal(signal_id="dam.reservoir.{id}.true_head_m",
                   component_ref="dam.reservoir", unit="m",
                   classification="true", visibility_by_role=["engineer", "instructor"],
                   range_min=0, range_max=100, native_rate_tick_divisor=1),
        ],
        commands=[
            Command(command_id="gate.set", target_component_ref="dam.gate",
                    unit="%", range_min=0, range_max=100,
                    feedback_signal_id="dam.reservoir.{id}.gate_position_pct",
                    rate_limit=2.0, travel_time_s=60.0, dead_time_ticks=0,
                    interlocks=["min_environmental_release", "max_downstream_level"],
                    permitted_roles=["operator", "engineer"]),
            Command(command_id="spillway.set", target_component_ref="dam.gate",
                    unit="%", range_min=0, range_max=100,
                    feedback_signal_id="dam.reservoir.{id}.spillway_position_pct",
                    rate_limit=5.0, travel_time_s=120.0, dead_time_ticks=0,
                    interlocks=["max_downstream_level"],
                    permitted_roles=["operator", "engineer"]),
            Command(command_id="turbine.set", target_component_ref="dam.turbine",
                    unit="m^3/s", range_min=0, range_max=500.0,
                    feedback_signal_id="dam.reservoir.{id}.outflow_m3_s",
                    rate_limit=10.0, travel_time_s=30.0,
                    interlocks=["min_environmental_release"],
                    permitted_roles=["engineer"]),
        ],
        parameters=[
            Parameter(parameter_id="storage_a", unit="m^3/m^2", default=1.0e6,
                      mutability="preRunOnly", group="geometry"),
            Parameter(parameter_id="min_operating_level_m", unit="m", default=380.0,
                      mutability="preRunOnly", group="scenario"),
            Parameter(parameter_id="max_operating_level_m", unit="m", default=420.0,
                      mutability="preRunOnly", group="scenario"),
            Parameter(parameter_id="dam_crest_m", unit="m", default=428.0,
                      mutability="preRunOnly", group="geometry"),
            # Safety threshold parameters (alarm setpoints)
            Parameter(parameter_id="alarm_high_level_m", unit="m", default=415.0,
                      mutability="livePaused", group="scenario"),
            Parameter(parameter_id="alarm_low_level_m", unit="m", default=385.0,
                      mutability="livePaused", group="scenario"),
            Parameter(parameter_id="alarm_freeboard_margin_m", unit="m", default=5.0,
                      mutability="livePaused", group="scenario"),
            Parameter(parameter_id="alarm_discharge_capacity_m3_s", unit="m^3/s",
                      default=1000.0, mutability="livePaused", group="scenario"),
            Parameter(parameter_id="alarm_seepage_m3_s", unit="m^3/s", default=5.0,
                      mutability="livePaused", group="scenario"),
            Parameter(parameter_id="alarm_level_rise_m_per_h", unit="m/h",
                      default=0.5, mutability="livePaused", group="scenario"),
        ],
        environment_inputs=[
            EnvironmentInput(input_id="inflow_m3_s", source="scenarioDriven",
                             unit="m^3/s", range_min=0, range_max=5000, rate_hz=1.0,
                             stochastic_model="hydrograph + return period"),
            EnvironmentInput(input_id="rainfall_mm_h", source="scenarioDriven",
                             unit="mm/h", range_min=0, range_max=200, rate_hz=1.0),
            EnvironmentInput(input_id="evaporation_rate_m_s", source="scenarioDriven",
                             unit="m/s", range_min=0, range_max=1e-7,
                             default=1.0e-8),
        ],
        faults=[
            Fault(fault_id="gate_stuck", fault_class="actuator",
                  target_patterns=["dam.gate.*"],
                  physical_parameter_modified="gate_rate_limit",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="step", signature_signal_ids=["gate_position_pct"],
                  min_detectable_severity=0.1,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="gate_slow", fault_class="actuator",
                  target_patterns=["dam.gate.*"],
                  physical_parameter_modified="gate_rate_limit",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="step", signature_signal_ids=["gate_position_pct"],
                  min_detectable_severity=0.1,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="seepage_increase", fault_class="process",
                  target_patterns=["dam.reservoir.*"],
                  physical_parameter_modified="seepage_coefficient",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="ramp", onset_time_constant_s=3600.0,
                  signature_signal_ids=["seepage_m3_s", "level_m"],
                  min_detectable_severity=0.2,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="sensor_drift", fault_class="sensor",
                  target_patterns=["dam.reservoir.*"],
                  physical_parameter_modified="level_sensor_bias_m",
                  severity_min=-5.0, severity_max=5.0,
                  onset_profile="step", signature_signal_ids=["level_m"],
                  min_detectable_severity=0.5,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="sensor_dropout", fault_class="sensor",
                  target_patterns=["dam.reservoir.*"],
                  physical_parameter_modified="level_sensor_dropout",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="step", signature_signal_ids=["level_m"],
                  min_detectable_severity=0.5,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="turbine_cavitation", fault_class="process",
                  target_patterns=["dam.turbine.*"],
                  physical_parameter_modified="cavitation_risk",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="step", signature_signal_ids=["turbine_vibration_mm_s", "power_w"],
                  min_detectable_severity=0.2,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="sediment_efficiency_loss", fault_class="process",
                  target_patterns=["dam.turbine.*"],
                  physical_parameter_modified="turbine_efficiency",
                  severity_min=0.0, severity_max=0.5,
                  onset_profile="ramp", onset_time_constant_s=86400.0,
                  signature_signal_ids=["power_w", "turbine_flow_m3_s"],
                  min_detectable_severity=0.05,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="excessive_vibration", fault_class="process",
                  target_patterns=["dam.turbine.*"],
                  physical_parameter_modified="vibration_amplitude",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="step", signature_signal_ids=["turbine_vibration_mm_s"],
                  min_detectable_severity=0.3,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="flood_inflow", fault_class="environment",
                  target_patterns=["dam.reservoir.*"],
                  physical_parameter_modified="inflow_multiplier",
                  severity_min=1.0, severity_max=5.0,
                  onset_profile="ramp", onset_time_constant_s=1800.0,
                  signature_signal_ids=["inflow_m3_s", "level_m"],
                  min_detectable_severity=1.5,
                  ground_truth_visibility=["engineer", "instructor"]),
        ],
        checkpoint=Checkpoint(
            snapshot_support="full",
            includes_rng_stream_positions=True,
            includes_controller_integrators=True,
            includes_pending_commands=True,
        ),
        limits=Limits(max_instances=20, max_aggregate_rate_hz=500.0),
        capabilities=Capabilities(
            supports_step=True, supports_speed_factors=True,
            supports_branching=True, snapshot=True, restore=True,
            fault_schedule_injection=True,
        ),
    )


# ---------------------------------------------------------------------------
# Simulator adapter
# ---------------------------------------------------------------------------


class DamAdapter(SimulatorAdapter):
    """Layer-B adapter for the dam/hydro physics model."""

    def __init__(self, manifest: CapabilityManifest, ctx: BoundContext,
                 params: DamParams | None = None):
        super().__init__(manifest, ctx)
        self.params = params or DamParams()
        self._level_m = 400.0  # reservoir level m a.s.l.
        self._storage_m3 = self._level_to_storage(self._level_m)
        self._gate_position_pct = 50.0
        self._spillway_position_pct = 0.0
        self._turbine_flow_m3_s = 200.0
        self._power_w = 0.0
        self._seepage_m3_s = 0.0
        self._head_m = 50.0
        self._turbine_vibration_mm_s = 2.0
        self._pressure_piezometer_m = 50.0
        self._displacement_mm = 0.0
        self._rainfall_mm_h = 0.0
        self._downstream_level_m = 360.0
        self._prev_level_m = 400.0  # for rate-of-rise calculation
        self._tick = 0
        self._seq = 0
        self._inflow_m3_s = 100.0
        self._active_faults: dict[str, float] = {}
        # Safety alarm states
        self._alarm_high_level = False
        self._alarm_low_level = False
        self._alarm_freeboard = False
        self._alarm_discharge_capacity = False
        self._alarm_seepage = False
        self._alarm_level_rise = False

    # ---- helpers --------------------------------------------------------

    def _level_to_storage(self, level_m: float) -> float:
        p = self.params
        return p.storage_a * level_m ** 2 + p.storage_b * level_m + p.storage_c

    def _storage_to_level(self, storage_m3: float) -> float:
        # Invert V(h) = a*h^2 + b*h + c -> h = (-b + sqrt(b^2 + 4a(V-c))) / (2a)
        import math
        p = self.params
        disc = p.storage_b ** 2 + 4 * p.storage_a * (storage_m3 - p.storage_c)
        if disc < 0:
            return p.min_operating_level_m
        return (-p.storage_b + math.sqrt(disc)) / (2 * p.storage_a)

    def compute_head(self) -> float:
        return self._level_m - self._downstream_level_m

    # ---- initialise / step ----------------------------------------------

    def initialise(self, seed: int) -> None:
        self._level_m = 400.0
        self._storage_m3 = self._level_to_storage(self._level_m)
        self._tick = 0
        self._seq = 0
        self._gate_position_pct = 50.0
        self._spillway_position_pct = 0.0
        self._turbine_flow_m3_s = 200.0
        self._power_w = 0.0
        self._seepage_m3_s = 0.0
        self._turbine_vibration_mm_s = 2.0
        self._pressure_piezometer_m = 50.0
        self._displacement_mm = 0.0
        self._rainfall_mm_h = 0.0
        self._downstream_level_m = 360.0
        self._prev_level_m = 400.0
        self._inflow_m3_s = 100.0
        self._active_faults = {}
        self._alarm_high_level = False
        self._alarm_low_level = False
        self._alarm_freeboard = False
        self._alarm_discharge_capacity = False
        self._alarm_seepage = False
        self._alarm_level_rise = False

    def step(self, dt_s: float) -> list[SignalSample]:
        self._tick += 1
        self._seq += 1
        tick = self._tick
        sim_time_ns = tick * round(dt_s * 1_000_000_000)
        p = self.params

        # ---- Read environment / boundary inputs ----
        inflow = self._inflow_m3_s
        rainfall = self._rainfall_mm_h

        # ---- Apply fault: flood_inflow (inflow multiplier) ----
        flood_severity = self._active_faults.get("flood_inflow", 0.0)
        if flood_severity > 0:
            inflow *= flood_severity

        # ---- Apply fault: sediment efficiency loss (turbine efficiency derating) ----
        sediment_severity = self._active_faults.get("sediment_efficiency_loss", 0.0)
        eff_derating = 1.0 - sediment_severity * 0.5  # up to 50% efficiency loss

        # ---- Apply fault: excessive vibration ----
        vibration_severity = self._active_faults.get("excessive_vibration", 0.0)
        base_vibration = 2.0 + (self._turbine_flow_m3_s / 500.0) * 3.0
        self._turbine_vibration_mm_s = base_vibration * (1.0 + vibration_severity * 5.0)

        # ---- Apply fault: turbine cavitation (reduces power at low head/high flow) ----
        cavitation_severity = self._active_faults.get("turbine_cavitation", 0.0)

        # ---- Apply fault: sensor drift (level sensor bias) ----
        level_sensor_bias = self._active_faults.get("sensor_drift", 0.0)
        level_sensor_dropout = self._active_faults.get("sensor_dropout", 0.0)

        # ---- Gate discharge (orifice equation) ----
        # gate_stuck / gate_slow: reduce gate rate limit effectiveness
        gate_stuck_severity = self._active_faults.get("gate_stuck", 0.0)
        gate_slow_severity = self._active_faults.get("gate_slow", 0.0)
        gate_open = self._gate_position_pct / 100.0
        head = self.compute_head()
        gate_flow = 0.0
        if gate_open > 0 and head > 0:
            gate_flow = (p.spillway_cd * p.spillway_width_m * gate_open
                         * (2 * 9.81 * head) ** 0.5)
            gate_flow = min(gate_flow, p.turbine_max_flow_m3_s * 2)
        # Stuck gate: flow doesn't respond to position changes
        if gate_stuck_severity > 0.5:
            gate_flow *= (1.0 - gate_stuck_severity)

        # ---- Spillway discharge ----
        spillway_open = self._spillway_position_pct / 100.0
        spillway_flow = 0.0
        if spillway_open > 0 and head > 0:
            spillway_flow = (p.spillway_cd * p.spillway_width_m * spillway_open
                             * (2 * 9.81 * head) ** 0.5)
            spillway_flow = min(spillway_flow, p.turbine_max_flow_m3_s * 2)

        # ---- Turbine flow ----
        turbine_flow = self._turbine_flow_m3_s
        if head <= 0:
            turbine_flow = 0.0
        # Cavitation reduces effective flow at low head
        if cavitation_severity > 0 and head < 30.0:
            turbine_flow *= (1.0 - cavitation_severity * 0.5)

        # ---- Rainfall contributes to inflow (simplified: mm/h over catchment) ----
        catchment_area_km2 = 10.0  # simplified
        rainfall_inflow_m3_s = (rainfall / 1000.0) * catchment_area_km2 * 1e6 / 3600.0
        inflow += rainfall_inflow_m3_s

        # ---- Evaporation ----
        surface_area_m2 = 1.0e6
        evaporation = p.evaporation_rate_m_per_s * surface_area_m2

        # ---- Mass balance: dV/dt = Qin - Qout - losses ----
        total_outflow = turbine_flow + gate_flow + spillway_flow + self._seepage_m3_s
        dV_dt = inflow - total_outflow - evaporation
        self._storage_m3 += dV_dt * dt_s
        self._storage_m3 = max(0.0, self._storage_m3)
        self._level_m = self._storage_to_level(self._storage_m3)

        # ---- Clamp to physical limits ----
        if self._level_m > p.dam_crest_m:
            self._level_m = p.dam_crest_m
            self._storage_m3 = self._level_to_storage(self._level_m)
        if self._level_m < p.min_operating_level_m:
            self._level_m = p.min_operating_level_m
            self._storage_m3 = self._level_to_storage(self._level_m)

        # ---- Seepage ----
        seepage_severity = self._active_faults.get("seepage_increase", 0.0)
        seepage_base = p.seepage_coefficient_m3_s_per_m * self._level_m
        self._seepage_m3_s = seepage_base * (1.0 + seepage_severity * 10.0)

        # ---- Pressure piezometer (proportional to head) ----
        self._pressure_piezometer_m = head * 0.9

        # ---- Displacement (simplified: proportional to level) ----
        self._displacement_mm = (self._level_m - 400.0) * 2.0

        # ---- Power generation ----
        if head > 0 and turbine_flow > 0:
            hydraulic_power = 1000.0 * 9.81 * turbine_flow * head
            self._power_w = hydraulic_power * p.turbine_efficiency * eff_derating * p.generator_efficiency
            # Cavitation reduces power
            if cavitation_severity > 0:
                self._power_w *= (1.0 - cavitation_severity * 0.3)
        else:
            self._power_w = 0.0

        # ---- Outflow total ----
        self._outflow_m3_s = turbine_flow + gate_flow + spillway_flow
        self._head_m = head

        # ---- Safety threshold alarms ----
        # High level alarm
        self._alarm_high_level = self._level_m > p.alarm_high_level_m
        # Low level alarm
        self._alarm_low_level = self._level_m < p.alarm_low_level_m
        # Freeboard margin alarm (crest - level < margin)
        self._alarm_freeboard = (p.dam_crest_m - self._level_m) < p.alarm_freeboard_margin_m
        # Discharge capacity alarm (total outflow > capacity)
        self._alarm_discharge_capacity = self._outflow_m3_s > p.alarm_discharge_capacity_m3_s
        # Seepage alarm
        self._alarm_seepage = self._seepage_m3_s > p.alarm_seepage_m3_s
        # Rate of level rise alarm
        dt_h = dt_s / 3600.0
        if dt_h > 0:
            level_rise_m_per_h = (self._level_m - self._prev_level_m) / dt_h
            self._alarm_level_rise = abs(level_rise_m_per_h) > p.alarm_level_rise_m_per_h
        self._prev_level_m = self._level_m

        # ---- Build output samples ----
        # Apply sensor dropout: dropout signal shows NO_DATA quality
        dropout_quality = "DROPPED_OUT" if level_sensor_dropout > 0.5 else "GOOD"
        level_value = self._level_m + level_sensor_bias if level_sensor_bias != 0 else self._level_m

        samples = [
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.level_m",
                         value=level_value, quality=dropout_quality),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.downstream_level_m",
                         value=self._downstream_level_m, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.inflow_m3_s",
                         value=inflow, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.outflow_m3_s",
                         value=self._outflow_m3_s, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.turbine_flow_m3_s",
                         value=turbine_flow, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.power_w",
                         value=self._power_w, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.turbine_vibration_mm_s",
                         value=self._turbine_vibration_mm_s, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.gate_position_pct",
                         value=self._gate_position_pct, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.spillway_position_pct",
                         value=self._spillway_position_pct, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.pressure_piezometer_m",
                         value=self._pressure_piezometer_m, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.displacement_mm",
                         value=self._displacement_mm, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.rainfall_mm_h",
                         value=rainfall, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"dam.reservoir.{self._asset_id}.seepage_m3_s",
                         value=self._seepage_m3_s, quality="GOOD"),
        ]
        return samples

    # ---- commands -------------------------------------------------------

    def apply_command(self, request: CommandRequest) -> CommandResult:
        if request.command_id == "gate.set":
            target = float(request.value)
            target = max(0.0, min(100.0, target))
            # Rate limited: max change per tick
            max_step = 2.0 * (self.ctx.tick_duration_ns / 1e9)  # 2%/s
            step = max(-max_step, min(max_step, target - self._gate_position_pct))
            self._gate_position_pct += step
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=self._gate_position_pct)
        if request.command_id == "spillway.set":
            target = float(request.value)
            target = max(0.0, min(100.0, target))
            max_step = 5.0 * (self.ctx.tick_duration_ns / 1e9)  # 5%/s
            step = max(-max_step, min(max_step, target - self._spillway_position_pct))
            self._spillway_position_pct += step
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=self._spillway_position_pct)
        if request.command_id == "turbine.set":
            target = float(request.value)
            target = max(0.0, min(500.0, target))
            self._turbine_flow_m3_s = target
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=self._turbine_flow_m3_s)
        return CommandResult(command_id=request.command_id, status="rejected",
                             reason=f"unknown command {request.command_id}")

    # ---- state access ---------------------------------------------------

    def get_observed_signals(self, signal_ids: list[str]) -> dict[str, Any]:
        return {sid: 0.0 for sid in signal_ids}

    def get_true_state(self, debug: bool = False) -> dict[str, Any]:
        return {
            "level_m": self._level_m,
            "storage_m3": self._storage_m3,
            "head_m": self._head_m,
            "power_w": self._power_w,
            "outflow_m3_s": self._outflow_m3_s,
            "seepage_m3_s": self._seepage_m3_s,
            "turbine_flow_m3_s": self._turbine_flow_m3_s,
            "gate_position_pct": self._gate_position_pct,
            "spillway_position_pct": self._spillway_position_pct,
            "turbine_vibration_mm_s": self._turbine_vibration_mm_s,
            "pressure_piezometer_m": self._pressure_piezometer_m,
            "displacement_mm": self._displacement_mm,
            "inflow_m3_s": self._inflow_m3_s,
            "active_alarms": {
                "high_level": self._alarm_high_level,
                "low_level": self._alarm_low_level,
                "freeboard": self._alarm_freeboard,
                "discharge_capacity": self._alarm_discharge_capacity,
                "seepage": self._alarm_seepage,
                "level_rise": self._alarm_level_rise,
            },
        }

    def snapshot(self) -> Snapshot:
        import hashlib, json
        payload = {
            "level_m": self._level_m,
            "storage_m3": self._storage_m3,
            "gate_position_pct": self._gate_position_pct,
            "spillway_position_pct": self._spillway_position_pct,
            "turbine_flow_m3_s": self._turbine_flow_m3_s,
            "power_w": self._power_w,
            "seepage_m3_s": self._seepage_m3_s,
            "head_m": self._head_m,
            "turbine_vibration_mm_s": self._turbine_vibration_mm_s,
            "pressure_piezometer_m": self._pressure_piezometer_m,
            "displacement_mm": self._displacement_mm,
            "rainfall_mm_h": self._rainfall_mm_h,
            "downstream_level_m": self._downstream_level_m,
            "prev_level_m": self._prev_level_m,
            "inflow_m3_s": self._inflow_m3_s,
            "active_faults": self._active_faults,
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
        self._level_m = p["level_m"]
        self._storage_m3 = p["storage_m3"]
        self._gate_position_pct = p["gate_position_pct"]
        self._spillway_position_pct = p["spillway_position_pct"]
        self._turbine_flow_m3_s = p["turbine_flow_m3_s"]
        self._power_w = p["power_w"]
        self._seepage_m3_s = p["seepage_m3_s"]
        self._head_m = p["head_m"]
        self._turbine_vibration_mm_s = p.get("turbine_vibration_mm_s", 2.0)
        self._pressure_piezometer_m = p.get("pressure_piezometer_m", 50.0)
        self._displacement_mm = p.get("displacement_mm", 0.0)
        self._rainfall_mm_h = p.get("rainfall_mm_h", 0.0)
        self._downstream_level_m = p.get("downstream_level_m", 360.0)
        self._prev_level_m = p.get("prev_level_m", 400.0)
        self._inflow_m3_s = p["inflow_m3_s"]
        self._active_faults = p.get("active_faults", {})
        self._tick = p["tick"]

    def schedule_fault(self, fault_id: str, start_tick: int, severity: float) -> None:
        self._active_faults[fault_id] = severity

    def reset(self, seed: int) -> None:
        self.initialise(seed)

    _asset_id: str = "d01"

    def set_asset_id(self, asset_id: str) -> None:
        self._asset_id = asset_id


__all__ = [
    "DamAdapter", "build_manifest", "DamParams",
]
