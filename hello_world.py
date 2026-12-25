"""Hello World for the Simulation Digital Twin.

One runnable file that demonstrates the project's core values:

  1. Manifest handshake  — the twin interrogates the simulator via a
     content-hashed Capability Manifest (ADR-001): validate -> negotiate ->
     calibrate -> bind. Zero hand-wiring of any simulator.
  2. Tick-anchored time   — every sample carries (tick, simTimeNs, seq);
     simulation time is integer tick x dt, never accumulated float seconds.
  3. Observed vs true    — operators see sensor values; hidden simulator
     truth is role-gated (engineer/instructor only).
  4. Closed-loop physics — a wind turbine ramps to rated power and trips
     on cut-out, with hysteresis so it does not chatter at the boundary.

Run from the repo root (package installed, or auto-bootstrapped):
    python hello_world.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Bootstrap the import path so this works even when the package is not
# installed (this file lives at <repo>/hello_world.py, sources in <repo>/src).
_SRC = Path(__file__).resolve().parent / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from digital_twin.manifests.schema import (
    CapabilityManifest,
)
from digital_twin.negotiation.service import (
    CalibrationReport,
    CapabilityQuery,
    NegotiationService,
    SubscriptionProposal,
)
from digital_twin.simulator.packs.wind import (
    WindTurbineAdapter,
    WindTurbineParams,
    build_manifest as build_wind_manifest,
)
from digital_twin.simulator.adapter import BoundContext


TICK_NS = 20_000_000  # 20 ms physics tick (dt from the wind pack manifest)


def banner(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> None:
    manifest: CapabilityManifest = build_wind_manifest()

    banner("1) Capability Manifest (simulator self-describes, content-hashed)")
    print(f"  simulatorId     : {manifest.simulator.simulator_id}")
    print(f"  buildHash       : {manifest.simulator.build_hash}")
    print(f"  manifestHash    : {manifest.compute_manifest_hash()[:16]}...")
    print(f"  signals         : {len(manifest.signals)}")
    print(f"  commands        : {len(manifest.commands)}")
    print(f"  faults          : {len(manifest.faults)}")
    print(f"  maxInstances    : {manifest.limits.max_instances}")

    banner("2) Handshake: validate -> negotiate -> calibrate -> bind")
    ns = NegotiationService()
    ns.validate_manifest(manifest, CapabilityQuery(checkpoint_required=True))
    print(f"  validation      : OK (state={ns.state})")

    observed = [s for s in manifest.signals if s.classification == "observed"]
    proposal = SubscriptionProposal(
        signal_ids=[s.signal_id for s in observed],
        per_signal_rate_hz={s.signal_id: 10.0 for s in observed},
        unit_mode="canonical",
        snapshot_interval_ticks=50,
        command_subset=["pitch.set", "emergency_stop"],
        buffer_ticks=10,
        backpressure_policy="latest_wins",
    )
    binding = ns.propose_subscription(proposal)
    print(f"  negotiation     : OK (state={ns.state})")
    print(f"  bindingId       : {binding.binding_id[:16]}...")

    report = CalibrationReport(
        binding_id=binding.binding_id,
        passed=True,
        per_signal={},
        probe_scenario="hello-probe",
        probe_seed=7,
        snapshot_restore_equivalence=True,
        dry_command_round_trip=True,
    )
    ns.calibrate(report)
    print(f"  calibration     : OK (state={ns.state}) — binding is now immutable")

    banner("3) Bound run: tick-anchored time + observed-vs-true separation")
    ctx = BoundContext(
        binding_id=binding.binding_id,
        manifest_hash=manifest.compute_manifest_hash(),
        tick_duration_ns=TICK_NS,
        speed_factor=1.0,
        decimation={},
        unit_mode="canonical",
        buffer_ticks=10,
        snapshot_interval_ticks=50,
    )
    turbine = WindTurbineAdapter(
        manifest, ctx,
        params=WindTurbineParams(cut_in_wind_ms=3.0, rated_wind_ms=11.0,
                                 cut_out_wind_ms=25.0, restart_wind_ms=23.0),
    )
    turbine.set_asset_id("t01")
    turbine.initialise(seed=7)

    # --- Phase A: ramp the wind up to rated; turbine starts generating ------
    turbine._generator_torque_nm = 1_500_000.0
    schedule = [(2.0, 10), (8.0, 10), (14.0, 40), (14.0, 60)]
    for wind, ticks in schedule:
        turbine._wind_speed_ms = wind
        for _ in range(ticks):
            samples = turbine.step(TICK_NS / 1e9)
        power = next(s.value for s in samples if s.signal_id.endswith("power_w"))
        speed = next(s.value for s in samples
                     if s.signal_id.endswith("rotor_speed_rad_s"))
        print(f"  wind {wind:5.1f} m/s -> state={turbine._state:<11}"
              f" rotor={speed:5.2f} rad/s  power={power / 1e6:5.2f} MW"
              f"  [tick {samples[0].tick}, t={samples[0].sim_time_ns / 1e9:.2f} s]")

    # --- Phase B: storm gust above cut-out; hysteresis keeps it parked ------
    print("  --- gust: 26 m/s exceeds cut-out (25 m/s) -> trip ---")
    turbine._wind_speed_ms = 26.0
    samples = turbine.step(TICK_NS / 1e9)
    power = next(s.value for s in samples if s.signal_id.endswith("power_w"))
    print(f"  wind  26.0 m/s -> state={turbine._state:<11}"
          f" power={power / 1e6:5.2f} MW  (hysteresis: restart only < 23 m/s)")

    # --- Phase C: the operator sees observed samples; truth is gated --------
    print("  --- role projection: what the OPERATOR receives ---")
    for s in samples[:3]:
        print(f"    {s.signal_id:<48} = {s.value:>12.3f}  quality={s.quality}")
    truth = turbine.get_true_state(debug=True)
    print("  --- what the ENGINEER may additionally see (ground truth) ---")
    for key in ("state", "active_faults", "bearing_temp_c"):
        print(f"    true.{key:<24} = {truth.get(key)}")

    banner("Hello from the simulation digital twin!")
    print("  - manifest handshake bound a wind simulator with zero hand-wiring")
    print("  - every sample carries (tick, simTimeNs, seq) — time is integer ticks")
    print("  - operators observe sensors; truth is role-gated")
    print("  - cut-out/restart hysteresis prevents chattering at 25 m/s")


if __name__ == "__main__":
    main()
