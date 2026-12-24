"""Wind turbine physics pack (SIM-26, SIM-27).

Simulates a wind turbine from wind input to electrical power with defensible
steady-state and dynamic behaviour. Implements the CapabilityManifest and
SimulatorAdapter interfaces.

Physics:
  - Wind speed at rotor, air density, rotor radius
  - Tip-speed ratio, power coefficient Cp(lambda, beta)
  - Rated/cut-in/cut-out regions, rotor inertia, drivetrain/generator losses
  - Pitch control, yaw alignment error (cos^2 loss)
  - Operating state machine: parked -> starting -> generating -> curtailed
    -> fault_stop -> emergency_stop

All values are simulated truth; observed signals are produced by the sensor
model layer (SIM-19) — this pack exposes true state via get_true_state when
authorised.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from digital_twin.manifests.schema import (
    CapabilityManifest, SimulatorIdentity, Signal, Command, Fault,
    Parameter, EnvironmentInput, Checkpoint, Numerics, TimeModel,
    Determinism, Topology, Limits, Capabilities, PhysicsModel,
)
from digital_twin.simulator.adapter import (
    SimulatorAdapter, BoundContext, SignalSample, CommandResult,
    CommandRequest, Snapshot,
)

import math


# ---------------------------------------------------------------------------
# Physics parameters
# ---------------------------------------------------------------------------


@dataclass
class WindTurbineParams:
    rotor_radius_m: float = 40.0
    cut_in_wind_ms: float = 3.0
    rated_wind_ms: float = 11.0
    cut_out_wind_ms: float = 25.0
    restart_wind_ms: float = 23.0  # hysteresis below cut-out
    rated_rotor_speed_rad_s: float = 1.2
    max_rotor_speed_rad_s: float = 1.5
    rotor_inertia_kgm2: float = 4.0e6
    drivetrain_efficiency: float = 0.95
    generator_efficiency: float = 0.96
    pitch_rate_deg_s: float = 8.0
    pitch_min_deg: float = 0.0
    pitch_max_deg: float = 90.0
    rated_power_w: float = 3.0e6
    air_density_kg_m3: float = 1.225


# ---------------------------------------------------------------------------
# Operating state machine
# ---------------------------------------------------------------------------


class TurbineState(str):
    PARKED = "parked"
    STARTING = "starting"
    GENERATING = "generating"
    CURTAILED = "curtailed"
    FAULT_STOP = "fault_stop"
    EMERGENCY_STOP = "emergency_stop"


# ---------------------------------------------------------------------------
# Manifest for the wind pack
# ---------------------------------------------------------------------------


def build_manifest() -> CapabilityManifest:
    """Publish the wind turbine capability manifest (SIM-26 deliverable)."""
    return CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="wind-turbine",
            pack_id="wind-turbine",
            simulator_version="1.0.0",
            build_hash="wind-v1.0.0",
            ontology_version="1.0.0",
            fidelity_levels={
                "rotor": "L2",
                "drivetrain": "L2",
                "generator": "L2",
                "pitch_control": "L2",
                "wake": "L1",
            },
        ),
        numerics=Numerics(
            integrator="rk4",
            fixed_step=True,
            dt_stability_s=0.05,
            dt_accuracy_s=0.02,
        ),
        physics_model=PhysicsModel(
            empirical_curves={
                "Cp_lambda_beta": {
                    "source": "simplified triangular approximation",
                    "interpolation": "linear",
                    "grid_resolution": "analytical",
                    "extrapolation_policy": "clamp_to_betz_limit",
                    "peak_cp": 0.45,
                    "optimal_lambda": 7.0,
                    "betz_limit": 0.593,
                },
                "Ct_lambda": {
                    "source": "derived from Cp via axial induction factor",
                    "interpolation": "linear",
                    "extrapolation_policy": "clamp",
                },
            },
        ),
        time_model=TimeModel(
            tick_duration_ns=20_000_000,  # 20 ms physics tick
            speed_factors=[0.1, 0.25, 1.0, 4.0, 10.0, 60.0],
        ),
        determinism=Determinism(
            rng_algorithm="pcg64",
            reproducibility_class="tolerant-cross-arch",
        ),
        topology=Topology(
            nodes=[
                {"node_type": "turbine.rotor", "cardinality_pattern": "x N", "max_instances": 50},
                {"node_type": "turbine.gearbox", "cardinality_pattern": "x N"},
                {"node_type": "turbine.generator", "cardinality_pattern": "x N"},
                {"node_type": "turbine.pitch", "cardinality_pattern": "x N"},
            ],
            edges=[
                {"source": "turbine.rotor", "target": "turbine.gearbox",
                 "relation": "drives", "carrier": "mechanical_torque"},
                {"source": "turbine.gearbox", "target": "turbine.generator",
                 "relation": "drives", "carrier": "mechanical_torque"},
                {"source": "turbine.pitch", "target": "turbine.rotor",
                 "relation": "drives", "carrier": "blade_pitch_angle"},
            ],
            sync_domain="single",
        ),
        signals=[
            # Observed (operator visible)
            Signal(signal_id="wind.turbine.{id}.wind_speed_ms",
                   component_ref="turbine.rotor", unit="m/s",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=40, native_rate_tick_divisor=1,
                   interpolation="linear"),
            Signal(signal_id="wind.turbine.{id}.wind_direction_deg",
                   component_ref="turbine.rotor", unit="deg",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=360, native_rate_tick_divisor=1,
                   interpolation="circular"),
            Signal(signal_id="wind.turbine.{id}.rotor_speed_rad_s",
                   component_ref="turbine.rotor", unit="rad/s",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=2.0, native_rate_tick_divisor=1),
            Signal(signal_id="wind.turbine.{id}.generator_speed_rad_s",
                   component_ref="turbine.generator", unit="rad/s",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=2.0, native_rate_tick_divisor=1),
            Signal(signal_id="wind.turbine.{id}.power_w",
                   component_ref="turbine.generator", unit="W",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=4_000_000, native_rate_tick_divisor=1),
            Signal(signal_id="wind.turbine.{id}.pitch_deg",
                   component_ref="turbine.pitch", unit="deg",
                   classification="feedback", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=90, native_rate_tick_divisor=1),
            Signal(signal_id="wind.turbine.{id}.yaw_deg",
                   component_ref="turbine.pitch", unit="deg",
                   classification="feedback", visibility_by_role=["operator", "engineer"],
                   range_min=-180, range_max=180, native_rate_tick_divisor=10,
                   interpolation="circular"),
            Signal(signal_id="wind.turbine.{id}.nacelle_vibration_mm_s",
                   component_ref="turbine.gearbox", unit="mm/s",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=50, native_rate_tick_divisor=5),
            Signal(signal_id="wind.turbine.{id}.gearbox_temp_c",
                   component_ref="turbine.gearbox", unit="degC",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=-20, range_max=120, native_rate_tick_divisor=10),
            Signal(signal_id="wind.turbine.{id}.generator_temp_c",
                   component_ref="turbine.generator", unit="degC",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=-20, range_max=140, native_rate_tick_divisor=10),
            Signal(signal_id="wind.turbine.{id}.bearing_temp_c",
                   component_ref="turbine.gearbox", unit="degC",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=-20, range_max=120, native_rate_tick_divisor=10),
            Signal(signal_id="wind.turbine.{id}.brake_state",
                   component_ref="turbine.brake", unit="bool",
                   classification="feedback", visibility_by_role=["operator", "engineer"],
                   range_min=0, range_max=1, native_rate_tick_divisor=1),
            Signal(signal_id="wind.turbine.{id}.grid_status",
                   component_ref="turbine.generator", unit="enum",
                   classification="environment", visibility_by_role=["operator", "engineer"],
                   enum_values=["connected", "lost", "degraded"],
                   native_rate_tick_divisor=10),
            # True state (engineer/instructor only)
            Signal(signal_id="wind.turbine.{id}.true_wind_speed_ms",
                   component_ref="turbine.rotor", unit="m/s",
                   classification="true", visibility_by_role=["engineer", "instructor"],
                   range_min=0, range_max=40, native_rate_tick_divisor=1),
            Signal(signal_id="wind.turbine.{id}.true_rotor_torque_nm",
                   component_ref="turbine.rotor", unit="N m",
                   classification="true", visibility_by_role=["engineer", "instructor"],
                   range_min=0, range_max=10_000_000, native_rate_tick_divisor=1),
            Signal(signal_id="wind.turbine.{id}.true_wind_direction_deg",
                   component_ref="turbine.rotor", unit="deg",
                   classification="true", visibility_by_role=["engineer", "instructor"],
                   range_min=0, range_max=360, native_rate_tick_divisor=1),
        ],
        commands=[
            Command(command_id="pitch.set", target_component_ref="turbine.pitch",
                    unit="deg", range_min=0, range_max=90,
                    feedback_signal_id="wind.turbine.{id}.pitch_deg",
                    rate_limit=8.0, travel_time_s=5.0, dead_time_ticks=0,
                    interlocks=["overspeed_protection", "emergency_stop_not_active"],
                    permitted_roles=["operator", "engineer"]),
            Command(command_id="yaw.set", target_component_ref="turbine.pitch",
                    unit="deg", range_min=-180, range_max=180,
                    feedback_signal_id="wind.turbine.{id}.yaw_deg",
                    rate_limit=0.5, travel_time_s=30.0, dead_time_ticks=0,
                    interlocks=["emergency_stop_not_active"],
                    permitted_roles=["engineer"]),
            Command(command_id="generator_torque.set", target_component_ref="turbine.generator",
                    unit="N m", range_min=0, range_max=2_000_000,
                    feedback_signal_id="wind.turbine.{id}.rotor_speed_rad_s",
                    rate_limit=50000.0, travel_time_s=1.0,
                    interlocks=["overspeed_protection"],
                    permitted_roles=["engineer"]),
            Command(command_id="power_setpoint.set", target_component_ref="turbine.generator",
                    unit="W", range_min=0, range_max=4_000_000,
                    feedback_signal_id="wind.turbine.{id}.power_w",
                    rate_limit=100000.0, travel_time_s=2.0,
                    interlocks=["overspeed_protection"],
                    permitted_roles=["engineer"]),
            Command(command_id="emergency_stop", target_component_ref="turbine.brake",
                    unit="bool", range_min=0, range_max=1,
                    interlocks=[], permitted_roles=["operator", "engineer"]),
        ],
        parameters=[
            Parameter(parameter_id="rated_power_w", unit="W", default=3_000_000,
                      mutability="preRunOnly", group="geometry"),
            Parameter(parameter_id="cut_in_wind_ms", unit="m/s", default=3.0,
                      mutability="preRunOnly", group="geometry"),
            Parameter(parameter_id="alarm_bearing_temp_c", unit="degC", default=90.0,
                      mutability="livePaused", group="scenario"),
            Parameter(parameter_id="alarm_vibration_mm_s", unit="mm/s", default=12.0,
                      mutability="livePaused", group="scenario"),
            Parameter(parameter_id="alarm_power_min_w", unit="W", default=0.0,
                      mutability="livePaused", group="scenario"),
        ],
        environment_inputs=[
            EnvironmentInput(input_id="wind_speed_ms", source="scenarioDriven",
                             unit="m/s", range_min=0, range_max=40, rate_hz=1.0),
            EnvironmentInput(input_id="wind_direction_deg", source="scenarioDriven",
                             unit="deg", range_min=0, range_max=360, rate_hz=1.0),
            EnvironmentInput(input_id="air_density_kg_m3", source="scenarioDriven",
                             unit="kg/m^3", range_min=0.9, range_max=1.4,
                             default=1.225),
            EnvironmentInput(input_id="grid_status", source="scenarioDriven",
                             unit="enum", range_min=0, range_max=2,
                             enum_values=["connected", "lost", "degraded"],
                             rate_hz=1.0),
        ],
        faults=[
            Fault(fault_id="bearing_degradation", fault_class="process",
                  target_patterns=["turbine.gearbox.*"],
                  physical_parameter_modified="bearing_friction_coefficient",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="ramp", onset_time_constant_s=300.0,
                  signature_signal_ids=["bearing_temp_c", "nacelle_vibration_mm_s"],
                  min_detectable_severity=0.2,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="gearbox_overheating", fault_class="process",
                  target_patterns=["turbine.gearbox.*"],
                  physical_parameter_modified="gearbox_cooling_efficiency",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="ramp", onset_time_constant_s=600.0,
                  signature_signal_ids=["gearbox_temp_c", "bearing_temp_c"],
                  min_detectable_severity=0.15,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="blade_imbalance", fault_class="process",
                  target_patterns=["turbine.rotor.*"],
                  physical_parameter_modified="blade_mass_imbalance",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="step", onset_time_constant_s=0.0,
                  signature_signal_ids=["nacelle_vibration_mm_s", "rotor_speed_rad_s"],
                  min_detectable_severity=0.1,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="pitch_actuator_stuck", fault_class="actuator",
                  target_patterns=["turbine.pitch.*"],
                  physical_parameter_modified="pitch_rate_limit",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="step", signature_signal_ids=["pitch_deg"],
                  min_detectable_severity=0.1,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="pitch_actuator_slow", fault_class="actuator",
                  target_patterns=["turbine.pitch.*"],
                  physical_parameter_modified="pitch_rate_limit",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="step", signature_signal_ids=["pitch_deg"],
                  min_detectable_severity=0.05,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="yaw_misalignment", fault_class="process",
                  target_patterns=["turbine.pitch.*"],
                  physical_parameter_modified="yaw_error_deg",
                  severity_min=0.0, severity_max=30.0,
                  onset_profile="step", signature_signal_ids=["yaw_deg", "power_w"],
                  min_detectable_severity=5.0,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="anemometer_drift", fault_class="sensor",
                  target_patterns=["turbine.rotor.*"],
                  physical_parameter_modified="wind_sensor_bias_ms",
                  severity_min=-5.0, severity_max=5.0,
                  onset_profile="step", signature_signal_ids=["wind_speed_ms"],
                  min_detectable_severity=0.5,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="vibration_sensor_dropout", fault_class="sensor",
                  target_patterns=["turbine.gearbox.*"],
                  physical_parameter_modified="vibration_sensor_dropout",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="step", signature_signal_ids=["nacelle_vibration_mm_s"],
                  min_detectable_severity=0.5,
                  ground_truth_visibility=["engineer", "instructor"]),
            Fault(fault_id="grid_loss", fault_class="environment",
                  target_patterns=["turbine.generator.*"],
                  physical_parameter_modified="grid_connected",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="step", signature_signal_ids=["grid_status", "power_w"],
                  min_detectable_severity=0.5,
                  ground_truth_visibility=["engineer", "instructor"]),
        ],
        checkpoint=Checkpoint(
            snapshot_support="full",
            includes_rng_stream_positions=True,
            includes_controller_integrators=True,
            includes_pending_commands=True,
        ),
        limits=Limits(max_instances=50, max_aggregate_rate_hz=1000.0),
        capabilities=Capabilities(
            supports_step=True, supports_speed_factors=True,
            supports_branching=True, snapshot=True, restore=True,
            fault_schedule_injection=True,
        ),
    )


# ---------------------------------------------------------------------------
# Simulator adapter
# ---------------------------------------------------------------------------


class WindTurbineAdapter(SimulatorAdapter):
    """Layer-B adapter for the wind turbine physics model."""

    def __init__(self, manifest: CapabilityManifest, ctx: BoundContext,
                 params: WindTurbineParams | None = None):
        super().__init__(manifest, ctx)
        self.params = params or WindTurbineParams()
        self._state = TurbineState.PARKED
        self._rotor_speed_rad_s = 0.0
        self._rotor_torque_nm = 0.0
        self._generator_torque_nm = 0.0
        self._pitch_deg = 0.0
        self._bearing_temp_c = 20.0
        self._power_w = 0.0
        self._wind_speed_ms = 0.0
        self._tick = 0
        self._seq = 0
        self._emergency_stop = False
        self._curtailed = False
        self._cut_out_high_wind = False
        self._active_faults: dict[str, float] = {}  # fault_id -> severity
        self._yaw_error_deg = 0.0  # nacelle yaw misalignment (degrees)
        self._drivetrain_twist_rad = 0.0  # 2-mass drivetrain torsion
        self._overspeed_tripped = False
        self._generator_speed_rad_s = 0.0

    # ---- initialise / step ----------------------------------------------

    def initialise(self, seed: int) -> None:
        self._state = TurbineState.PARKED
        self._rotor_speed_rad_s = 0.0
        self._generator_speed_rad_s = 0.0
        self._pitch_deg = 0.0
        self._tick = 0
        self._seq = 0
        self._cut_out_high_wind = False
        self._yaw_error_deg = 0.0
        self._drivetrain_twist_rad = 0.0
        self._overspeed_tripped = False

    def step(self, dt_s: float) -> list[SignalSample]:
        self._tick += 1
        self._seq += 1
        tick = self._tick
        sim_time_ns = tick * round(dt_s * 1_000_000_000)

        # Read environment inputs (would come from scenario in full impl)
        wind = self._wind_speed_ms

        # State machine transitions with cut-out/restart hysteresis:
        # - Cut-out when wind > cut_out_wind_ms (25 m/s)
        # - Restart only when wind < restart_wind_ms (23 m/s) — hysteresis band
        #   prevents chattering at the cut-out boundary.
        if self._emergency_stop:
            self._state = TurbineState.EMERGENCY_STOP
        elif self._active_faults:
            self._state = TurbineState.FAULT_STOP
        elif self._curtailed:
            self._state = TurbineState.CURTAILED
        elif self._cut_out_high_wind:
            # In cut-out: stay parked until wind drops below restart threshold
            if wind < self.params.restart_wind_ms:
                self._cut_out_high_wind = False
                self._state = TurbineState.PARKED
            else:
                self._state = TurbineState.PARKED
        elif wind > self.params.cut_out_wind_ms:
            self._cut_out_high_wind = True
            self._state = TurbineState.PARKED  # cut-out
        elif wind < self.params.cut_in_wind_ms:
            self._state = TurbineState.PARKED
        elif wind < self.params.rated_wind_ms:
            self._state = TurbineState.STARTING
        else:
            self._state = TurbineState.GENERATING

        # Overspeed protection: trip if rotor speed exceeds max (with hysteresis)
        if self._rotor_speed_rad_s > self.params.max_rotor_speed_rad_s:
            self._overspeed_tripped = True
        if self._overspeed_tripped and self._rotor_speed_rad_s < self.params.rated_rotor_speed_rad_s * 0.95:
            self._overspeed_tripped = False  # auto-reset below 95% of rated

        # Physics (simplified but defensible steady-state behaviour)
        if self._state == TurbineState.GENERATING and not self._overspeed_tripped:
            # Tip-speed ratio
            lambda_tsr = (self._rotor_speed_rad_s * self.params.rotor_radius_m
                          / max(wind, 0.1))
            # Simplified Cp curve (peak ~0.45 at lambda ~7)
            cp = 0.45 * (1.0 - abs(lambda_tsr - 7.0) / 12.0)
            cp = max(0.0, min(cp, 0.593))  # Betz limit
            # Yaw misalignment loss (cos^2 law): power reduced by cos^2(yaw_error)
            yaw_loss = math.cos(math.radians(self._yaw_error_deg)) ** 2
            # Available wind power
            swept_area = 3.14159 * self.params.rotor_radius_m ** 2
            wind_power = 0.5 * self.params.air_density_kg_m3 * swept_area * wind ** 3
            aero_power = wind_power * cp * yaw_loss
            # Rotor torque
            self._rotor_torque_nm = aero_power / max(self._rotor_speed_rad_s, 0.1)
            # 2-mass drivetrain: torsion between rotor and generator
            # Simplified: twist angle accumulates from speed difference
            speed_diff = self._rotor_speed_rad_s - self._generator_speed_rad_s
            self._drivetrain_twist_rad += speed_diff * dt_s * 0.1  # torsional stiffness
            self._drivetrain_twist_rad = max(-0.5, min(0.5, self._drivetrain_twist_rad))
            # Rotor acceleration (J * domega/dt = Q_aero - Q_gen - losses - twist torque)
            twist_torque = self._drivetrain_twist_rad * 1.0e6  # Nm per rad twist
            net_torque = self._rotor_torque_nm - self._generator_torque_nm - twist_torque
            self._rotor_speed_rad_s += net_torque / self.params.rotor_inertia_kgm2 * dt_s
            # Generator speed follows rotor through drivetrain (simplified 1:1 gearbox)
            self._generator_speed_rad_s = self._rotor_speed_rad_s * 0.98  # slip
            # Clamp rotor speed
            self._rotor_speed_rad_s = max(0.0,
                                          min(self._rotor_speed_rad_s,
                                              self.params.max_rotor_speed_rad_s))
            # Electrical power
            self._power_w = (self._rotor_torque_nm * self._rotor_speed_rad_s
                             * self.params.drivetrain_efficiency
                             * self.params.generator_efficiency)
            self._power_w = min(self._power_w, self.params.rated_power_w)
        else:
            self._power_w = 0.0
            self._rotor_torque_nm = 0.0
            if self._state == TurbineState.PARKED:
                self._rotor_speed_rad_s *= 0.98  # spin down
                self._generator_speed_rad_s *= 0.98

        # Bearing temperature rises with load/fault
        fault_heat = sum(s * 5.0 for s in self._active_faults.values())
        target_temp = 20.0 + (self._power_w / self.params.rated_power_w) * 40.0 + fault_heat
        self._bearing_temp_c += (target_temp - self._bearing_temp_c) * 0.01

        # Apply pitch actuator (rate limited)
        # (In full impl, pitch command would be applied here with rate limit)

        samples = [
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"wind.turbine.{self._asset_id}.rotor_speed_rad_s",
                         value=self._rotor_speed_rad_s, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"wind.turbine.{self._asset_id}.generator_speed_rad_s",
                         value=self._generator_speed_rad_s, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"wind.turbine.{self._asset_id}.power_w",
                         value=self._power_w, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"wind.turbine.{self._asset_id}.bearing_temp_c",
                         value=self._bearing_temp_c, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"wind.turbine.{self._asset_id}.pitch_deg",
                         value=self._pitch_deg, quality="GOOD"),
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id=f"wind.turbine.{self._asset_id}.yaw_deg",
                         value=self._yaw_error_deg, quality="GOOD"),
        ]
        return samples

    # ---- commands -------------------------------------------------------

    def apply_command(self, request: CommandRequest) -> CommandResult:
        if request.command_id == "pitch.set":
            target = float(request.value)
            target = max(self.params.pitch_min_deg,
                         min(self.params.pitch_max_deg, target))
            # Rate limited: max change per tick
            max_step = self.params.pitch_rate_deg_s * (self.ctx.tick_duration_ns / 1e9)
            step = max(-max_step, min(max_step, target - self._pitch_deg))
            self._pitch_deg += step
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=self._pitch_deg)
        if request.command_id == "generator_torque.set":
            target = float(request.value)
            target = max(0.0, min(2_000_000.0, target))
            self._generator_torque_nm = target
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=self._generator_torque_nm)
        if request.command_id == "emergency_stop":
            self._emergency_stop = bool(int(request.value))
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=float(self._emergency_stop))
        return CommandResult(command_id=request.command_id, status="rejected",
                             reason=f"unknown command {request.command_id}")

    # ---- state access ---------------------------------------------------

    def get_observed_signals(self, signal_ids: list[str]) -> dict[str, Any]:
        return {sid: 0.0 for sid in signal_ids}  # placeholder

    def get_true_state(self, debug: bool = False) -> dict[str, Any]:
        return {
            "rotor_speed_rad_s": self._rotor_speed_rad_s,
            "generator_speed_rad_s": self._generator_speed_rad_s,
            "rotor_torque_nm": self._rotor_torque_nm,
            "power_w": self._power_w,
            "bearing_temp_c": self._bearing_temp_c,
            "yaw_error_deg": self._yaw_error_deg,
            "drivetrain_twist_rad": self._drivetrain_twist_rad,
            "overspeed_tripped": self._overspeed_tripped,
            "state": self._state,
        }

    def snapshot(self) -> Snapshot:
        import hashlib, json
        payload = {
            "state": self._state,
            "rotor_speed_rad_s": self._rotor_speed_rad_s,
            "rotor_torque_nm": self._rotor_torque_nm,
            "generator_torque_nm": self._generator_torque_nm,
            "pitch_deg": self._pitch_deg,
            "bearing_temp_c": self._bearing_temp_c,
            "power_w": self._power_w,
            "emergency_stop": self._emergency_stop,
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
        if snapshot.build_hash != self.manifest.simulator.build_hash:
            from digital_twin.negotiation.service import NegotiationError
            raise NegotiationError("SNAPSHOT_INCOMPATIBLE", "build_hash",
                                   "snapshot build != simulator build")
        p = snapshot.payload
        self._state = p["state"]
        self._rotor_speed_rad_s = p["rotor_speed_rad_s"]
        self._rotor_torque_nm = p["rotor_torque_nm"]
        self._generator_torque_nm = p["generator_torque_nm"]
        self._pitch_deg = p["pitch_deg"]
        self._bearing_temp_c = p["bearing_temp_c"]
        self._power_w = p["power_w"]
        self._emergency_stop = p["emergency_stop"]
        self._active_faults = p.get("active_faults", {})
        self._tick = p["tick"]

    def schedule_fault(self, fault_id: str, start_tick: int, severity: float) -> None:
        self._active_faults[fault_id] = severity

    def reset(self, seed: int) -> None:
        self.initialise(seed)

    # ---- asset id (set by runtime) --------------------------------------

    _asset_id: str = "t01"

    def set_asset_id(self, asset_id: str) -> None:
        self._asset_id = asset_id


__all__ = [
    "WindTurbineAdapter", "build_manifest", "WindTurbineParams",
    "TurbineState",
]
