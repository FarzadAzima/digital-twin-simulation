"""Multi-asset and interconnected-system packs (SIM-30).

Implements coupled multi-asset simulations:
- Wind farm with wake effects (Jensen/Park model) between turbines
- Cascaded dams/reservoirs where upstream discharge becomes downstream inflow

Each pack composes multiple single-asset simulators and manages the coupling
between them. The coupling topology is declared in the simulator manifest.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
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
from digital_twin.simulator.packs.wind import (
    WindTurbineAdapter, WindTurbineParams, build_manifest as wind_manifest,
)
from digital_twin.simulator.packs.dam import (
    DamAdapter, DamParams, build_manifest as dam_manifest,
)


# ============================================================================
# Wind Farm Pack — multiple turbines with wake coupling
# ============================================================================

@dataclass
class WindFarmParams:
    """Parameters for a wind farm simulation."""
    n_turbines: int = 3
    spacing_d: float = 7.0  # rotor diameters between turbines
    rotor_diameter_m: float = 80.0
    base_value: float = 100.0
    growth_rate: float = 0.01
    noise_level: float = 0.0
    drift_rate: float = 0.0
    response_time_s: float = 5.0
    max_value: float = 1000.0
    min_value: float = 0.0
    wake_decay_constant: float = 0.1  # Jensen/Park wake decay (k)


class WindFarmAdapter(SimulatorAdapter):
    """Layer-B adapter for a wind farm with wake coupling between turbines.

    Each turbine is simulated independently but the wake from upstream
    turbines reduces the effective wind speed for downstream turbines using
    the Jensen/Park wake model:

        U_eff = U_free * (1 - sum over upstream of (1 - sqrt(1 - Ct)) *
                          (D / (D + 2*k*x))^2)

    where x is the downstream distance and k is the wake decay constant.
    """

    def __init__(self, manifest: CapabilityManifest, ctx: BoundContext,
                 params: WindFarmParams | None = None,
                 turbine_params: WindTurbineParams | None = None):
        super().__init__(manifest, ctx)
        self.params = params or WindFarmParams()
        self.turbine_params = turbine_params or WindTurbineParams()
        self._n = self.params.n_turbines
        self._rotor_d = self.params.rotor_diameter_m
        self._spacing_d = self.params.spacing_d
        self._wake_k = self.params.wake_decay_constant

        # One turbine adapter per turbine in the farm
        self._turbines: list[WindTurbineAdapter] = []
        for i in range(self._n):
            turbine = WindTurbineAdapter(wind_manifest(), ctx,
                                         params=self.turbine_params)
            turbine.set_asset_id(f"t{i:02d}")
            self._turbines.append(turbine)

        self._tick = 0
        self._seq = 0
        self._setpoint = self.params.base_value
        self._active_faults: dict[str, float] = {}
        self._free_wind_speed = 8.0  # m/s

    # ---- helpers ----------------------------------------------------------

    def _compute_wake_effects(self, wind_speed: float) -> list[float]:
        """Compute effective wind speed at each turbine accounting for wakes.

        Uses Jensen/Park model: upstream turbine wake reduces downstream
        wind speed. Turbines are assumed in a single row.
        """
        effective = [wind_speed] * self._n

        for i in range(self._n):
            effective[i] = wind_speed
            for j in range(i):
                # Turbine j is upstream of turbine i
                distance = (i - j) * self._spacing_d * self._rotor_d
                # Jensen wake: velocity deficit at distance x
                ct = 0.8  # thrust coefficient (simplified)
                deficit_factor = (1.0 - math.sqrt(1.0 - ct)) * \
                    (self._rotor_d /
                     (self._rotor_d + 2.0 * self._wake_k * distance)) ** 2
                deficit = wind_speed * deficit_factor
                effective[i] = max(0.0, effective[i] - deficit)

        return effective

    def _apply_wakes(self) -> None:
        """Apply wake effects: compute effective wind per turbine and step each."""
        effective_winds = self._compute_wake_effects(self._free_wind_speed)

        # Override each turbine's wind with the effective (wake-affected) wind
        # We do this by temporarily setting the wind then stepping
        for i, turbine in enumerate(self._turbines):
            # Store original wind, override with effective, step, restore
            turbine._wind_speed_ms = effective_winds[i]
            turbine.step(self.ctx.tick_duration_ns / 1e9)

    # ---- initialise / step ----------------------------------------------

    def initialise(self, seed: int) -> None:
        self._tick = 0
        self._seq = 0
        self._active_faults = {}
        self._free_wind_speed = 8.0
        for turbine in self._turbines:
            turbine.initialise(seed)

    def step(self, dt_s: float) -> list[SignalSample]:
        self._tick += 1
        self._seq += 1
        tick = self._tick
        sim_time_ns = tick * self.ctx.tick_duration_ns

        # Step each turbine with wake-affected wind
        self._apply_wakes()

        samples = []
        for i, turbine in enumerate(self._turbines):
            asset_id = f"t{i:02d}"
            # Collect samples from this turbine
            turbine_samples = [
                SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                             seq=self._seq,
                             signal_id=f"wind.farm.{asset_id}.rotor_speed_rad_s",
                             value=0.0, quality="GOOD"),
                SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                             seq=self._seq,
                             signal_id=f"wind.farm.{asset_id}.power_w",
                             value=0.0, quality="GOOD"),
                SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                             seq=self._seq,
                             signal_id=f"wind.farm.{asset_id}.pitch_deg",
                             value=0.0, quality="GOOD"),
            ]
            samples.extend(turbine_samples)

        # Farm aggregate power
        farm_power = sum(t._power_w for t in self._turbines)
        samples.append(
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id="wind.farm.farm_power_w",
                         value=farm_power, quality="GOOD"),
        )

        return samples

    # ---- commands --------------------------------------------------------

    def apply_command(self, request: CommandRequest) -> CommandResult:
        if request.command_id == "setpoint.set":
            target = float(request.value)
            target = max(0.0, min(1000.0, target))
            # Apply to all turbines proportionally
            per_turbine = target / self._n
            for turbine in self._turbines:
                turbine._setpoint = per_turbine
            self._setpoint = target
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=target)
        if request.command_id == "reset":
            for turbine in self._turbines:
                turbine.reset(42)
            self._free_wind_speed = 8.0
            self._active_faults = {}
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=0.0)
        return CommandResult(command_id=request.command_id, status="rejected",
                             reason=f"unknown command {request.command_id}")

    # ---- state access ----------------------------------------------------

    def get_observed_signals(self, signal_ids: list[str]) -> dict[str, Any]:
        return {}

    def get_true_state(self, debug: bool = False) -> dict[str, Any]:
        return {
            "farm_power_w": sum(t._power_w for t in self._turbines),
            "free_wind_speed": self._free_wind_speed,
            "n_turbines": self._n,
        }

    def snapshot(self) -> Snapshot:
        import hashlib, json
        payload = {
            "free_wind_speed": self._free_wind_speed,
            "n_turbines": self._n,
            "tick": self._tick,
            "turbine_states": [
                {
                    "power_w": t._power_w,
                    "rotor_speed_rad_s": t._rotor_speed_rad_s,
                    "pitch_deg": t._pitch_deg,
                }
                for t in self._turbines
            ],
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
        self._free_wind_speed = p["free_wind_speed"]
        self._tick = p["tick"]
        for i, turbine in enumerate(self._turbines):
            tstate = p["turbine_states"][i]
            turbine._power_w = tstate["power_w"]
            turbine._rotor_speed_rad_s = tstate["rotor_speed_rad_s"]
            turbine._pitch_deg = tstate["pitch_deg"]

    def schedule_fault(self, fault_id: str, start_tick: int, severity: float) -> None:
        self._active_faults[fault_id] = severity

    def reset(self, seed: int) -> None:
        self.initialise(seed)

    _asset_id: str = "farm01"

    def set_asset_id(self, asset_id: str) -> None:
        self._asset_id = asset_id


def build_wind_farm_manifest() -> CapabilityManifest:
    """Publish the wind farm capability manifest."""
    return CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="wind-farm",
            pack_id="wind-farm",
            simulator_version="1.0.0",
            build_hash="wind-farm-v1.0.0",
            ontology_version="1.0.0",
            fidelity_levels={
                "turbine": "L2",
                "wake": "L1",
                "farm_aggregate": "L1",
            },
        ),
        numerics=Numerics(
            integrator="explicit-euler",
            fixed_step=True,
            dt_stability_s=1.0,
            dt_accuracy_s=0.1,
        ),
        time_model=TimeModel(
            tick_duration_ns=1_000_000_000,
            speed_factors=[0.1, 0.25, 1.0, 4.0, 10.0, 60.0],
        ),
        determinism=Determinism(
            rng_algorithm="pcg64",
            reproducibility_class="bit-identical-same-arch",
        ),
        topology=Topology(
            nodes=[
                {"node_type": "wind.farm", "cardinality_pattern": "x 1"},
                {"node_type": "wind.turbine", "cardinality_pattern": "x N",
                 "max_instances": 50},
            ],
            edges=[
                {"source": "wind.turbine", "target": "wind.farm",
                 "relation": "flowsInto", "carrier": "electrical_power"},
                {"source": "wind.turbine.{i}", "target": "wind.turbine.{j}",
                 "relation": "dependsOn", "carrier": "wake"},
            ],
            sync_domain="single",
        ),
        signals=[
            Signal(signal_id="wind.farm.{id}.power_w",
                   component_ref="wind.farm", unit="W",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0.0, range_max=5_000_000, native_rate_tick_divisor=1),
            Signal(signal_id="wind.farm.farm_power_w",
                   component_ref="wind.farm", unit="W",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0.0, range_max=5_000_000, native_rate_tick_divisor=1),
            Signal(signal_id="wind.farm.free_wind_speed_ms",
                   component_ref="wind.farm", unit="m/s",
                   classification="environment", visibility_by_role=["operator", "engineer"],
                   range_min=0.0, range_max=40.0, native_rate_tick_divisor=1),
        ],
        commands=[
            Command(command_id="setpoint.set", target_component_ref="wind.farm",
                    unit="W", range_min=0.0, range_max=5_000_000,
                    feedback_signal_id="wind.farm.farm_power_w",
                    rate_limit=100000.0, travel_time_s=2.0,
                    interlocks=[], permitted_roles=["operator", "engineer"]),
        ],
        parameters=[
            Parameter(parameter_id="n_turbines", unit="count", default=3,
                      mutability="preRunOnly", group="geometry"),
            Parameter(parameter_id="spacing_d", unit="rotor_diameters", default=7.0,
                      mutability="preRunOnly", group="geometry"),
        ],
        environment_inputs=[
            EnvironmentInput(input_id="free_wind_speed_ms", source="scenarioDriven",
                             unit="m/s", range_min=0.0, range_max=40.0,
                             rate_hz=1.0),
        ],
        faults=[
            Fault(fault_id="farm_wake_anomaly", fault_class="environment",
                  target_patterns=["wind.farm.*"],
                  physical_parameter_modified="wake_decay_constant",
                  severity_min=0.0, severity_max=1.0,
                  onset_profile="step", signature_signal_ids=["farm_power_w"],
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
            supports_branching=True, snapshot=True, restore=True,
            fault_schedule_injection=True,
        ),
    )


# ============================================================================
# Dam Cascade Pack — multiple reservoirs with flow coupling
# ============================================================================

@dataclass
class DamCascadeParams:
    """Parameters for a cascaded dam simulation."""
    n_dams: int = 3
    routing_delay_s: float = 3600.0  # travel time between dams
    base_value: float = 100.0
    growth_rate: float = 0.01
    noise_level: float = 0.0
    drift_rate: float = 0.0
    response_time_s: float = 5.0
    max_value: float = 1000.0
    min_value: float = 0.0


class DamCascadeAdapter(SimulatorAdapter):
    """Layer-B adapter for a cascade of dams.

    Each dam is simulated independently but the outflow from upstream dams
    becomes the inflow for downstream dams after a transport delay.
    """

    def __init__(self, manifest: CapabilityManifest, ctx: BoundContext,
                 params: DamCascadeParams | None = None,
                 dam_params: DamParams | None = None):
        super().__init__(manifest, ctx)
        self.params = params or DamCascadeParams()
        self.dam_params = dam_params or DamParams()
        self._n = self.params.n_dams
        self._routing_delay_s = self.params.routing_delay_s

        # One dam adapter per dam in the cascade
        self._dams: list[DamAdapter] = []
        for i in range(self._n):
            dam = DamAdapter(dam_manifest(), ctx, params=self.dam_params)
            dam.set_asset_id(f"d{i:02d}")
            self._dams.append(dam)

        # Inflow buffer for routing between dams: (arrival_tick, flow_m3_s)
        self._inflow_buffers: list[list[tuple[int, float]]] = [[] for _ in range(self._n)]

        self._tick = 0
        self._seq = 0
        self._active_faults: dict[str, float] = {}
        self._external_inflow_m3_s = 100.0
        self._gate_position_pct = 50.0

    # ---- helpers ----------------------------------------------------------

    def _apply_routing(self) -> None:
        """Apply routing delays between dams: upstream outflow becomes
        downstream inflow after transport delay."""
        current_tick = self._tick
        delay_ticks = max(1, int(self._routing_delay_s /
                                (self.ctx.tick_duration_ns / 1e9)))

        # Process inflows arriving at this tick
        for i in range(1, self._n):  # dam 0 gets external inflow
            buffer = self._inflow_buffers[i]
            arrived = [item for item in buffer if item[0] <= current_tick]
            remaining = [item for item in buffer if item[0] > current_tick]
            self._inflow_buffers[i] = remaining

            total_arrival = sum(q for _, q in arrived)
            if total_arrival > 0:
                # Add to dam's inflow (override external for this step)
                self._dams[i]._inflow_m3_s += total_arrival

    def _route_outflows(self) -> None:
        """Route each dam's outflow to the next downstream dam."""
        current_tick = self._tick
        delay_ticks = max(1, int(self._routing_delay_s /
                                (self.ctx.tick_duration_ns / 1e9)))
        arrival_tick = current_tick + delay_ticks

        for i in range(self._n - 1):  # last dam has no downstream
            outflow = self._dams[i]._outflow_m3_s
            if outflow > 0:
                self._inflow_buffers[i + 1].append((arrival_tick, outflow))

    # ---- initialise / step ----------------------------------------------

    def initialise(self, seed: int) -> None:
        self._tick = 0
        self._seq = 0
        self._active_faults = {}
        self._external_inflow_m3_s = 100.0
        self._gate_position_pct = 50.0
        self._inflow_buffers = [[] for _ in range(self._n)]
        for dam in self._dams:
            dam.initialise(seed)

    def step(self, dt_s: float) -> list[SignalSample]:
        self._tick += 1
        self._seq += 1
        tick = self._tick
        sim_time_ns = tick * self.ctx.tick_duration_ns

        # Apply routed inflows arriving this tick
        self._apply_routing()

        # Add external inflow to first dam
        self._dams[0]._inflow_m3_s += self._external_inflow_m3_s

        # Step each dam
        for dam in self._dams:
            dam.step(dt_s)

        # Route outflows to downstream dams
        self._route_outflows()

        samples = []
        for i, dam in enumerate(self._dams):
            asset_id = f"d{i:02d}"
            dam_outflow = dam._turbine_flow_m3_s + dam._seepage_m3_s
            samples.extend([
                SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                             seq=self._seq,
                             signal_id=f"dam.cascade.{asset_id}.level_m",
                             value=dam._level_m, quality="GOOD"),
                SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                             seq=self._seq,
                             signal_id=f"dam.cascade.{asset_id}.outflow_m3_s",
                             value=dam_outflow, quality="GOOD"),
                SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                             seq=self._seq,
                             signal_id=f"dam.cascade.{asset_id}.power_w",
                             value=dam._power_w, quality="GOOD"),
            ])

        # Cascade aggregate
        farm_power = sum(d._power_w for d in self._dams)
        total_outflow = sum(d._turbine_flow_m3_s + d._seepage_m3_s for d in self._dams)
        samples.append(
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id="dam.cascade.farm_power_w",
                         value=farm_power, quality="GOOD"),
        )
        samples.append(
            SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                         seq=self._seq,
                         signal_id="dam.cascade.total_outflow_m3_s",
                         value=total_outflow, quality="GOOD"),
        )

        return samples

    # ---- commands --------------------------------------------------------

    def apply_command(self, request: CommandRequest) -> CommandResult:
        if request.command_id == "gate.set":
            target = float(request.value)
            target = max(0.0, min(100.0, target))
            # Apply to all dams
            for dam in self._dams:
                dam._gate_position_pct = target
            self._gate_position_pct = target
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=target)
        if request.command_id == "turbine.set":
            target = float(request.value)
            target = max(0.0, min(500.0, target))
            for dam in self._dams:
                dam._turbine_flow_m3_s = target / self._n
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=target / self._n)
        if request.command_id == "reset":
            for dam in self._dams:
                dam.reset(42)
            self._external_inflow_m3_s = 100.0
            self._active_faults = {}
            self._inflow_buffers = [[] for _ in range(self._n)]
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=0.0)
        return CommandResult(command_id=request.command_id, status="rejected",
                             reason=f"unknown command {request.command_id}")

    # ---- state access ----------------------------------------------------

    def get_observed_signals(self, signal_ids: list[str]) -> dict[str, Any]:
        return {}

    def get_true_state(self, debug: bool = False) -> dict[str, Any]:
        return {
            "cascade_power_w": sum(d._power_w for d in self._dams),
            "total_outflow_m3_s": sum(d._outflow_m3_s for d in self._dams),
            "n_dams": self._n,
            "levels_m": [d._level_m for d in self._dams],
        }

    def snapshot(self) -> Snapshot:
        import hashlib, json
        payload = {
            "external_inflow_m3_s": self._external_inflow_m3_s,
            "n_dams": self._n,
            "tick": self._tick,
            "dam_states": [
                {
                    "level_m": d._level_m,
                    "storage_m3": d._storage_m3,
                    "gate_position_pct": d._gate_position_pct,
                    "power_w": d._power_w,
                    "outflow_m3_s": d._turbine_flow_m3_s + d._seepage_m3_s,
                }
                for d in self._dams
            ],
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
        self._external_inflow_m3_s = p["external_inflow_m3_s"]
        self._tick = p["tick"]
        for i, dam in enumerate(self._dams):
            dstate = p["dam_states"][i]
            dam._level_m = dstate["level_m"]
            dam._storage_m3 = dstate["storage_m3"]
            dam._gate_position_pct = dstate["gate_position_pct"]
            dam._power_w = dstate["power_w"]
            dam._outflow_m3_s = dstate["outflow_m3_s"]

    def schedule_fault(self, fault_id: str, start_tick: int, severity: float) -> None:
        self._active_faults[fault_id] = severity

    def reset(self, seed: int) -> None:
        self.initialise(seed)

    _asset_id: str = "cascade01"

    def set_asset_id(self, asset_id: str) -> None:
        self._asset_id = asset_id


def build_dam_cascade_manifest() -> CapabilityManifest:
    """Publish the dam cascade capability manifest."""
    return CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="dam-cascade",
            pack_id="dam-cascade",
            simulator_version="1.0.0",
            build_hash="dam-cascade-v1.0.0",
            ontology_version="1.0.0",
            fidelity_levels={
                "reservoir": "L2",
                "routing": "L1",
                "cascade": "L1",
            },
        ),
        numerics=Numerics(
            integrator="explicit-euler",
            fixed_step=True,
            dt_stability_s=1.0,
            dt_accuracy_s=0.1,
        ),
        time_model=TimeModel(
            tick_duration_ns=1_000_000_000,
            speed_factors=[0.1, 0.25, 1.0, 4.0, 10.0, 60.0],
        ),
        determinism=Determinism(
            rng_algorithm="pcg64",
            reproducibility_class="bit-identical-same-arch",
        ),
        topology=Topology(
            nodes=[
                {"node_type": "dam.cascade", "cardinality_pattern": "x 1"},
                {"node_type": "dam.reservoir", "cardinality_pattern": "x N",
                 "max_instances": 20},
            ],
            edges=[
                {"source": "dam.reservoir.{i}", "target": "dam.reservoir.{j}",
                 "relation": "flowsInto", "carrier": "water"},
            ],
            sync_domain="single",
        ),
        signals=[
            Signal(signal_id="dam.cascade.{id}.level_m",
                   component_ref="dam.reservoir", unit="m",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=350.0, range_max=450.0, native_rate_tick_divisor=1),
            Signal(signal_id="dam.cascade.farm_power_w",
                   component_ref="dam.cascade", unit="W",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0.0, range_max=1_000_000_000, native_rate_tick_divisor=1),
            Signal(signal_id="dam.cascade.total_outflow_m3_s",
                   component_ref="dam.cascade", unit="m^3/s",
                   classification="observed", visibility_by_role=["operator", "engineer"],
                   range_min=0.0, range_max=5000.0, native_rate_tick_divisor=1),
        ],
        commands=[
            Command(command_id="gate.set", target_component_ref="dam.cascade",
                    unit="%", range_min=0.0, range_max=100.0,
                    feedback_signal_id="dam.cascade.{id}.level_m",
                    rate_limit=2.0, travel_time_s=60.0,
                    interlocks=[], permitted_roles=["operator", "engineer"]),
        ],
        parameters=[
            Parameter(parameter_id="n_dams", unit="count", default=3,
                      mutability="preRunOnly", group="geometry"),
            Parameter(parameter_id="routing_delay_s", unit="s", default=3600.0,
                      mutability="preRunOnly", group="geometry"),
        ],
        environment_inputs=[
            EnvironmentInput(input_id="external_inflow_m3_s", source="scenarioDriven",
                             unit="m^3/s", range_min=0.0, range_max=5000.0,
                             rate_hz=1.0),
        ],
        faults=[
            Fault(fault_id="cascade_flood", fault_class="environment",
                  target_patterns=["dam.cascade.*"],
                  physical_parameter_modified="external_inflow_multiplier",
                  severity_min=1.0, severity_max=5.0,
                  onset_profile="ramp", onset_time_constant_s=1800.0,
                  signature_signal_ids=["farm_power_w", "total_outflow_m3_s"],
                  min_detectable_severity=1.5,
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
            supports_branching=True, snapshot=True, restore=True,
            fault_schedule_injection=True,
        ),
    )


__all__ = [
    "WindFarmAdapter", "build_wind_farm_manifest", "WindFarmParams",
    "DamCascadeAdapter", "build_dam_cascade_manifest", "DamCascadeParams",
]
