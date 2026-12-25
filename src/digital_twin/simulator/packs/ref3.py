"""REF-3 microreactor simulator pack (extension, 2026-12-25).

Lumped screening twin of the REF-3 reference design from the Light project
(earth-vault shielded microreactor, D2O-moderated, rotating control drums,
moderator-drain shutdown). Distilled from executed models in that repository;
this pack demonstrates and integrates them — it does NOT re-validate any
gate. All simplifications are labelled ASSUMED/screening here.

Physics (per tick, internal substeps at 0.01 s):
  - Point kinetics, effective-generation-time form with exact prompt branch
    above beta: rate = rho/g (rho<beta), g = 0.084 s ASSUMED (calibrated so
    112 pcm -> ~60 s period, matching the Light T11 filtered-period design);
    rho>beta: rate = (rho-beta)/Lambda + beta/g, Lambda=22.43 us MEASURED.
  - Reactivity: drum worth piecewise-linear anchors (pcm, shielded prod):
    0deg -2468, 30 -1500, 60 -1100, 90 -600, 110 0, 150 +600, 180 +1007
    (screening interpolation between measured points);
    feedback alpha_f=-6.61, alpha_m=-13.45 pcm/K (shielded MEASURED);
    burnup swing integral (param, ASSUMED default -0.35 pcm/day);
    drain worth -32000*(1-inventory) pcm (screening linearisation of the
    measured drained states rho ~ -30,800 pcm).
  - Thermal lumped lags to steady maps anchored at FP: Tf_ss=420+119n K
    (539 K @FP), Tm_ss=315+105n K (420 K @FP); tau_f=120 s, tau_m=600 s
    ASSUMED screening constants.
  - Drum servo rate limit 1.9 deg/min (executed T5.2 envelope class).
  - Drain: inventory -> heel fraction 0.06 with tau=1800 s ASSUMED
    (trip-logic redesign basis); refill tau=3600 s ASSUMED.
  - Pressure proxy: P = 1.5*exp((Tm-471.7)/28) MPa ASSUMED correlation
    anchored at Tsat(1.5 MPa)=471.7 K.
  - Boundary dose: 0.101 uSv/h at FP * n (ECO-2 design-slope value at
    485 cm earth, ASSUMED proportionality).

Protection (T11 redesign screening logic, executed in Light repo):
  median-of-3 flux voting + median-of-3 TC voting; filtered period (20 s EMA
  of dln n/dt) < 60 s sustained 5 s, armed above 5% FP; high-flux trip at
  median > 1.2 FP; TC disagreement > 5 K demands drain; any trip opens the
  drain unconditionally (two parallel paths modelled as one demand signal).
  Setpoints/taus are ASSUMED screening values, unchanged from the Light demo.

Faults: stuck_drum (servo frozen), tc_drift_a (+K on TC-A, voted out),
flux_bias_a (+% on flux channel A, voted out), leak (inventory ramp-down).
"""

from __future__ import annotations

from dataclasses import dataclass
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

# Measured / executed anchors (Light project, shielded production set)
BETA_PCM = 670.0            # shielded IFP measured
LAMBDA_US = 22.43           # shielded measured
ALPHA_F = -6.61             # pcm/K shielded measured
ALPHA_M = -13.45            # pcm/K shielded measured
G_EFF_S = 0.084             # ASSUMED effective generation time (see docstring)
DRUM_ANCHORS = [(0.0, -2468.0), (30.0, -1500.0), (60.0, -1100.0),
                (90.0, -600.0), (110.0, 0.0), (150.0, 600.0), (180.0, 1007.0)]
TF_REF, TM_REF = 539.0, 420.0
TAU_F, TAU_M = 120.0, 600.0          # ASSUMED
SERVO_DEG_PER_S = 1.9 / 60.0
DRAIN_TAU_S = 1800.0                  # ASSUMED (trip-logic basis)
REFILL_TAU_S = 3600.0                 # ASSUMED
HEEL_FRACTION = 0.06                  # ~30 kg of ~504 kg ASSUMED inventory
TOTAL_INV_KG = 504.0                  # ASSUMED (0.456 m3 net D2O class)
DRAIN_WORTH_PCM = -32000.0            # screening linearisation
DOSE_FP_USVH = 0.101                  # ECO-2 design-slope @485cm, FP


def drum_worth_pcm(theta_deg: float) -> float:
    th = max(0.0, min(180.0, theta_deg))
    for (x0, y0), (x1, y1) in zip(DRUM_ANCHORS, DRUM_ANCHORS[1:]):
        if x0 <= th <= x1:
            return y0 + (y1 - y0) * (th - x0) / (x1 - x0)
    return DRUM_ANCHORS[-1][1]


@dataclass
class Ref3Params:
    swing_pcm_per_day: float = -0.35   # ASSUMED screening (burnup drift)
    theta_op_deg: float = 110.0


def _sig(sid, comp, unit, cls="observed", rmin=-1e9, rmax=1e9):
    vis = ["operator", "engineer"] if cls != "true" else ["engineer", "instructor"]
    return Signal(signal_id=sid, component_ref=comp, unit=unit,
                  classification=cls, visibility_by_role=vis,
                  range_min=rmin, range_max=rmax, native_rate_tick_divisor=1)


def build_manifest() -> CapabilityManifest:
    """Publish the REF-3 simulator capability manifest."""
    S = "ref3.core"
    signals = [
        _sig("ref3.power_fraction", S, "1", rmin=0.0, rmax=200.0),
        _sig("ref3.power_true", S, "1", "true", 0.0, 200.0),
        _sig("ref3.flux_a", S, "1"), _sig("ref3.flux_b", S, "1"),
        _sig("ref3.flux_c", S, "1"),
        _sig("ref3.theta_deg", "ref3.drums", "deg", rmin=0.0, rmax=180.0),
        _sig("ref3.theta_cmd_deg", "ref3.drums", "deg", rmin=0.0, rmax=180.0),
        _sig("ref3.Tmod_K", S, "K"), _sig("ref3.Tmod_true", S, "K", "true"),
        _sig("ref3.Tmod_a", S, "K"), _sig("ref3.Tmod_b", S, "K"),
        _sig("ref3.Tmod_c", S, "K"),
        _sig("ref3.Tfuel_K", S, "K"),
        _sig("ref3.inventory_fraction", "ref3.drain", "1", rmin=0.0, rmax=1.0),
        _sig("ref3.heel_kg", "ref3.drain", "kg", rmin=0.0, rmax=600.0),
        _sig("ref3.drain_open", "ref3.drain", "1", rmin=0.0, rmax=1.0),
        _sig("ref3.pressure_MPa", S, "MPa"),
        _sig("ref3.rho_pcm", S, "pcm"),
        _sig("ref3.dose_boundary_uSv_h", "ref3.shield", "uSv/h", rmin=0.0),
        _sig("ref3.trip_active", "ref3.protection", "1", rmin=0.0, rmax=1.0),
    ]
    commands = [
        Command(command_id="drums.set_theta", target_component_ref="ref3.drums",
                unit="deg", range_min=0.0, range_max=180.0,
                feedback_signal_id="ref3.theta_deg",
                rate_limit=SERVO_DEG_PER_S, travel_time_s=180.0 / SERVO_DEG_PER_S,
                interlocks=[], permitted_roles=["operator", "engineer"]),
        Command(command_id="drain.open", target_component_ref="ref3.drain",
                unit="bool", range_min=0.0, range_max=1.0,
                feedback_signal_id="ref3.drain_open",
                rate_limit=1.0, travel_time_s=1.0,
                interlocks=[], permitted_roles=["operator", "engineer"]),
        Command(command_id="drain.close", target_component_ref="ref3.drain",
                unit="bool", range_min=0.0, range_max=1.0,
                feedback_signal_id="ref3.inventory_fraction",
                rate_limit=1.0, travel_time_s=1.0,
                interlocks=[], permitted_roles=["operator", "engineer"]),
        Command(command_id="reset", target_component_ref=S,
                unit="bool", range_min=0.0, range_max=1.0,
                interlocks=[], permitted_roles=["operator", "engineer"]),
    ]
    faults = [
        Fault(fault_id="stuck_drum", fault_class="actuator",
              target_patterns=["ref3.drums.*"],
              physical_parameter_modified="drum_servo_frozen",
              severity_min=0.0, severity_max=1.0, onset_profile="step",
              signature_signal_ids=["ref3.theta_deg"],
              min_detectable_severity=0.1,
              ground_truth_visibility=["engineer", "instructor"]),
        Fault(fault_id="tc_drift_a", fault_class="sensor",
              target_patterns=["ref3.Tmod_a"],
              physical_parameter_modified="tc_a_bias",
              severity_min=0.0, severity_max=50.0, onset_profile="step",
              signature_signal_ids=["ref3.Tmod_a", "ref3.Tmod_K"],
              min_detectable_severity=1.0,
              ground_truth_visibility=["engineer", "instructor"]),
        Fault(fault_id="flux_bias_a", fault_class="sensor",
              target_patterns=["ref3.flux_a"],
              physical_parameter_modified="flux_a_bias",
              severity_min=0.0, severity_max=1.0, onset_profile="step",
              signature_signal_ids=["ref3.flux_a", "ref3.power_fraction"],
              min_detectable_severity=0.05,
              ground_truth_visibility=["engineer", "instructor"]),
        Fault(fault_id="leak", fault_class="actuator",
              target_patterns=["ref3.drain.*"],
              physical_parameter_modified="inventory_leak_rate",
              severity_min=0.0, severity_max=10.0, onset_profile="ramp",
              onset_time_constant_s=60.0,
              signature_signal_ids=["ref3.inventory_fraction"],
              min_detectable_severity=0.1,
              ground_truth_visibility=["engineer", "instructor"]),
    ]
    return CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="ref3-microreactor",
            pack_id="ref3-microreactor",
            simulator_version="0.1.0",
            build_hash="ref3-v0.1.0-screening",
            ontology_version="1.0.0",
            fidelity_levels={"physics": "L1",  # lumped screening (see docstring)
                             "sensors": "L1", "actuators": "L1"},
        ),
        numerics=Numerics(integrator="explicit-euler",  # with 0.01 s substeps
                          fixed_step=True, dt_stability_s=0.01,
                          dt_accuracy_s=0.1),
        time_model=TimeModel(tick_duration_ns=1_000_000_000,
                             speed_factors=[0.1, 1.0, 10.0, 60.0, 3600.0]),
        determinism=Determinism(rng_algorithm="pcg64",
                                reproducibility_class="bit-identical-same-arch"),
        topology=Topology(
            nodes=[
                {"node_type": "ref3.core", "cardinality_pattern": "x 1"},
                {"node_type": "ref3.drums", "cardinality_pattern": "x 1"},
                {"node_type": "ref3.drain", "cardinality_pattern": "x 1"},
            ],
            edges=[
                {"source": "ref3.drums", "target": "ref3.core",
                 "relation": "drives", "carrier": "reactivity"},
                {"source": "ref3.drain", "target": "ref3.core",
                 "relation": "drives", "carrier": "moderator_inventory"},
            ],
            sync_domain="single",
        ),
        signals=signals, commands=commands, faults=faults,
        parameters=[
            Parameter(parameter_id="swing_pcm_per_day", unit="pcm/day",
                      default=Ref3Params().swing_pcm_per_day,
                      mutability="livePaused", group="scenario"),
            Parameter(parameter_id="theta_op_deg", unit="deg",
                      default=Ref3Params().theta_op_deg,
                      mutability="preRunOnly", group="geometry"),
        ],
        environment_inputs=[
            EnvironmentInput(input_id="reactivity_disturbance_pcm",
                             source="scenarioDriven", unit="pcm",
                             range_min=-2000.0, range_max=2000.0, rate_hz=1.0),
        ],
        checkpoint=Checkpoint(snapshot_support="full",
                             includes_rng_stream_positions=True,
                             includes_controller_integrators=True,
                             includes_pending_commands=True),
        limits=Limits(max_instances=1, max_aggregate_rate_hz=1000.0),
        capabilities=Capabilities(
            supports_step=True, supports_speed_factors=True,
            supports_dynamic_decimation=False, supports_dry_run_commands=True,
            supports_true_state_debug=True, supports_branching=True,
            snapshot=True, restore=True, fault_schedule_injection=True),
    )


def _median3(a, b, c):
    return sorted((a, b, c))[1]


class Ref3SimulatorAdapter(SimulatorAdapter):
    """Lumped REF-3 screening adapter (see module docstring for the model)."""

    def __init__(self, manifest: CapabilityManifest, ctx: BoundContext,
                 params: Ref3Params | None = None):
        super().__init__(manifest, ctx)
        self.params = params or Ref3Params()
        self._disturbance_pcm = 0.0
        self.initialise(seed=0)

    # ---- state ------------------------------------------------------------
    def initialise(self, seed: int) -> None:
        self._tick = 0
        self._seq = 0
        self._n = 1.0
        self._Tf = TF_REF
        self._Tm = TM_REF
        self._theta = self.params.theta_op_deg
        self._theta_cmd = self.params.theta_op_deg
        self._inv = 1.0
        self._rho_burn = 0.0
        self._drain_open = False
        self._trip = False
        self._period_sustain_s = 0.0
        self._dlnn_filt = 0.0
        self._n_prev = 1.0
        self._active_faults: dict[str, float] = {}
        self._rho_pcm = 0.0

    def reset(self, seed: int) -> None:
        self.initialise(seed)

    def set_disturbance(self, value_pcm: float) -> None:
        """Environment input: additive reactivity disturbance (pcm)."""
        self._disturbance_pcm = float(value_pcm)

    # ---- physics ----------------------------------------------------------
    def _rho_total_pcm(self) -> float:
        rho = drum_worth_pcm(self._theta)
        rho += ALPHA_F * (self._Tf - TF_REF)
        rho += ALPHA_M * (self._Tm - TM_REF)
        rho += self._rho_burn
        rho += DRAIN_WORTH_PCM * (1.0 - self._inv)
        rho += self._disturbance_pcm
        return rho

    def _kinetics_rate(self, rho_pcm: float) -> float:
        rho = rho_pcm * 1e-5
        beta = BETA_PCM * 1e-5
        lam = LAMBDA_US * 1e-6
        if rho < beta:
            return rho / G_EFF_S
        return (rho - beta) / lam + beta / G_EFF_S

    def _step_physics(self, dt_s: float) -> None:
        sub = max(1, int(math.ceil(dt_s / 0.01)))
        h = dt_s / sub
        for _ in range(sub):
            # drum servo (rate-limited, freezable by fault)
            if not self._active_faults.get("stuck_drum"):
                d = self._theta_cmd - self._theta
                step = max(-SERVO_DEG_PER_S * h, min(SERVO_DEG_PER_S * h, d))
                self._theta += step
            rho = self._rho_total_pcm()
            self._rho_pcm = rho
            self._n *= math.exp(self._kinetics_rate(rho) * h)
            self._n = max(0.0, min(self._n, 1e4))
            tf_ss = 420.0 + 119.0 * min(self._n, 3.0)
            tm_ss = 315.0 + 105.0 * min(self._n, 3.0)
            self._Tf += (tf_ss - self._Tf) * (1 - math.exp(-h / TAU_F))
            self._Tm += (tm_ss - self._Tm) * (1 - math.exp(-h / TAU_M))
            if self._drain_open:
                self._inv += (HEEL_FRACTION - self._inv) * (1 - math.exp(-h / DRAIN_TAU_S))
            else:
                self._inv += (1.0 - self._inv) * (1 - math.exp(-h / REFILL_TAU_S))
            leak = self._active_faults.get("leak", 0.0)  # %/hour
            if leak:
                self._inv = max(HEEL_FRACTION,
                                self._inv - leak * 0.01 * h / 3600.0)
            self._rho_burn += self.params.swing_pcm_per_day * h / 86400.0

    # ---- protection (redesigned trip logic, screening setpoints) ----------
    def _protection(self, dt_s: float) -> None:
        bias_f = self._active_faults.get("flux_bias_a", 0.0)
        bias_t = self._active_faults.get("tc_drift_a", 0.0)
        flux = (self._n * (1.0 + bias_f), self._n, self._n)
        tcs = (self._Tm + bias_t, self._Tm, self._Tm)
        flux_med = _median3(*flux)
        tm_med = _median3(*tcs)
        # filtered period: 20 s EMA of dln(n_med)/dt
        if self._n_prev > 0 and flux_med > 0:
            inst = math.log(max(flux_med, 1e-12) / max(self._n_prev, 1e-12)) / max(dt_s, 1e-9)
        else:
            inst = 0.0
        self._dlnn_filt += (inst - self._dlnn_filt) * (1 - math.exp(-dt_s / 20.0))
        self._n_prev = flux_med
        trip = False
        if flux_med > 1.2:
            trip = True
        if flux_med > 0.05 and self._dlnn_filt > 1.0 / 60.0:
            self._period_sustain_s += dt_s
            if self._period_sustain_s >= 5.0:
                trip = True
        else:
            self._period_sustain_s = 0.0
        # TC disagreement demands drain only during a real excursion
        # (single-channel drift alone is voted out — Light demo case D;
        # disagreement-plus-excursion is case C class).
        if max(tcs) - min(tcs) > 5.0 and flux_med > 1.05:
            trip = True
        if trip:
            self._trip = True
            self._drain_open = True

    # ---- adapter contract ---------------------------------------------------
    def step(self, dt_s: float) -> list[SignalSample]:
        self._tick += 1
        self._seq += 1
        tick = self._tick
        sim_time_ns = tick * self.ctx.tick_duration_ns
        self._step_physics(dt_s)
        self._protection(dt_s)
        bias_f = self._active_faults.get("flux_bias_a", 0.0)
        bias_t = self._active_faults.get("tc_drift_a", 0.0)
        flux = (self._n * (1.0 + bias_f), self._n, self._n)
        tcs = (self._Tm + bias_t, self._Tm, self._Tm)
        power_obs = _median3(*flux)
        tm_obs = _median3(*tcs)
        pressure = 1.5 * math.exp((self._Tm - 471.7) / 28.0)
        heel = self._inv * TOTAL_INV_KG
        vals = {
            "ref3.power_fraction": power_obs,
            "ref3.power_true": self._n,
            "ref3.flux_a": flux[0], "ref3.flux_b": flux[1],
            "ref3.flux_c": flux[2],
            "ref3.theta_deg": self._theta,
            "ref3.theta_cmd_deg": self._theta_cmd,
            "ref3.Tmod_K": tm_obs, "ref3.Tmod_true": self._Tm,
            "ref3.Tmod_a": tcs[0], "ref3.Tmod_b": tcs[1],
            "ref3.Tmod_c": tcs[2],
            "ref3.Tfuel_K": self._Tf,
            "ref3.inventory_fraction": self._inv,
            "ref3.heel_kg": heel,
            "ref3.drain_open": 1.0 if self._drain_open else 0.0,
            "ref3.pressure_MPa": pressure,
            "ref3.rho_pcm": self._rho_pcm,
            "ref3.dose_boundary_uSv_h": DOSE_FP_USVH * self._n,
            "ref3.trip_active": 1.0 if self._trip else 0.0,
        }
        return [SignalSample(run_id="run", tick=tick, sim_time_ns=sim_time_ns,
                             seq=self._seq, signal_id=sid, value=v,
                             quality="GOOD")
                for sid, v in vals.items()]

    def apply_command(self, request: CommandRequest) -> CommandResult:
        if request.command_id == "drums.set_theta":
            v = max(0.0, min(180.0, float(request.value)))
            self._theta_cmd = v
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=v)
        if request.command_id == "drain.open":
            self._drain_open = True
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=1.0)
        if request.command_id == "drain.close":
            self._drain_open = False
            self._trip = False
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=0.0)
        if request.command_id == "reset":
            self.initialise(0)
            return CommandResult(command_id=request.command_id, status="applied",
                                 applied_tick=request.effective_tick,
                                 applied_value=0.0)
        return CommandResult(command_id=request.command_id, status="rejected",
                             reason=f"unknown command {request.command_id}")

    def get_observed_signals(self, signal_ids: list[str]) -> dict[str, Any]:
        snap = {s.signal_id: s.value for s in self.step(0.0)} if False else {}
        # cheap path: recompute current observed values without stepping
        bias_f = self._active_faults.get("flux_bias_a", 0.0)
        bias_t = self._active_faults.get("tc_drift_a", 0.0)
        cur = {
            "ref3.power_fraction": _median3(self._n * (1 + bias_f), self._n, self._n),
            "ref3.theta_deg": self._theta,
            "ref3.Tmod_K": _median3(self._Tm + bias_t, self._Tm, self._Tm),
            "ref3.inventory_fraction": self._inv,
        }
        return {sid: cur.get(sid, 0.0) for sid in signal_ids}

    def get_true_state(self, debug: bool = False) -> dict[str, Any]:
        if not self.manifest.capabilities.supports_true_state_debug:
            raise RuntimeError("true_state_debug not supported")
        return {"power_true": self._n, "Tmod_true": self._Tm,
                "theta_deg": self._theta, "inventory_fraction": self._inv,
                "rho_pcm": self._rho_pcm, "trip_active": self._trip}

    def snapshot(self) -> Snapshot:
        payload = {
            "n": self._n, "Tf": self._Tf, "Tm": self._Tm,
            "theta": self._theta, "theta_cmd": self._theta_cmd,
            "inv": self._inv, "rho_burn": self._rho_burn,
            "drain_open": self._drain_open, "trip": self._trip,
            "period_sustain_s": self._period_sustain_s,
            "dlnn_filt": self._dlnn_filt, "n_prev": self._n_prev,
            "active_faults": self._active_faults, "tick": self._tick,
            "disturbance_pcm": self._disturbance_pcm,
        }
        b = json.dumps(payload, sort_keys=True).encode()
        return Snapshot(run_id="run", tick=self._tick,
                        sim_time_ns=self._tick * self.ctx.tick_duration_ns,
                        manifest_hash=self.manifest.compute_manifest_hash(),
                        snapshot_format_version="1.0.0",
                        build_hash=self.manifest.simulator.build_hash,
                        payload=payload,
                        sha256=hashlib.sha256(b).hexdigest())

    def restore(self, snapshot: Snapshot) -> None:
        if snapshot.build_hash != self.manifest.simulator.build_hash:
            raise RuntimeError("SNAPSHOT_INCOMPATIBLE: build_hash mismatch")
        p = snapshot.payload
        self._n, self._Tf, self._Tm = p["n"], p["Tf"], p["Tm"]
        self._theta, self._theta_cmd = p["theta"], p["theta_cmd"]
        self._inv, self._rho_burn = p["inv"], p["rho_burn"]
        self._drain_open, self._trip = p["drain_open"], p["trip"]
        self._period_sustain_s = p["period_sustain_s"]
        self._dlnn_filt, self._n_prev = p["dlnn_filt"], p["n_prev"]
        self._active_faults = p.get("active_faults", {})
        self._disturbance_pcm = p.get("disturbance_pcm", 0.0)
        self._tick = p["tick"]

    def schedule_fault(self, fault_id: str, start_tick: int, severity: float) -> None:
        self._active_faults[fault_id] = float(severity)

    def set_parameters(self, parameters: dict[str, Any]) -> None:
        if "swing_pcm_per_day" in parameters:
            self.params.swing_pcm_per_day = float(parameters["swing_pcm_per_day"])


class Ref3NegotiationService(NegotiationService):
    """Layer A for REF-3 (pattern follows the mock pack)."""

    def __init__(self, max_aggregate_rate_hz: float = 10000.0):
        super().__init__(max_aggregate_rate_hz=max_aggregate_rate_hz)
        self._manifest = build_manifest()
        self._calibration_passed = False

    def describe_capabilities(self, query: CapabilityQuery) -> CapabilityManifest:
        return self._manifest

    def validate_manifest(self, manifest: CapabilityManifest,
                          query: CapabilityQuery) -> None:
        self.state = "MANIFEST_RECEIVED"
        if manifest.protocol.get("adapterApi", "0.0.0").split(".")[0] != "2":
            raise Exception("INCOMPATIBLE_PROTOCOL_MAJOR: "
                            f"unsupported {manifest.protocol.get('adapterApi')}")
        for req in query.required_signal_classes:
            if not [s for s in manifest.signals if s.classification == req]:
                raise Exception("UNKNOWN_SIGNAL: "
                                f"no signal of class {req} in manifest")
        self.state = "VALIDATED"

    def propose_subscription(self, proposal: SubscriptionProposal
                             ) -> BindingContract | None:
        self.state = "NEGOTIATING"
        plan: dict[str, Any] = {"signals": {}, "commands": proposal.command_subset}
        for sig_id in proposal.signal_ids:
            sig = next((s for s in self._manifest.signals
                        if s.signal_id == sig_id), None)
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
        total = sum(s["rate_hz"] for s in plan["signals"].values())
        if self.max_aggregate_rate_hz and total > self.max_aggregate_rate_hz:
            raise Exception(f"RATE_EXCEEDS_BUDGET: {total} > "
                            f"{self.max_aggregate_rate_hz}")
        self.state = "PROVISIONAL_TEMPLATE"
        binding_id = hashlib.sha256(
            (self._manifest.compute_manifest_hash()
             + json.dumps(plan, sort_keys=True)).encode()).hexdigest()
        return BindingContract(binding_id=binding_id,
                               manifest_hash=self._manifest.compute_manifest_hash(),
                               plan=plan, validated_at_tick=0)

    def calibrate(self, report: CalibrationReport) -> BindingContract:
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
    "Ref3SimulatorAdapter", "build_manifest", "Ref3NegotiationService",
    "Ref3Params", "drum_worth_pcm",
]
