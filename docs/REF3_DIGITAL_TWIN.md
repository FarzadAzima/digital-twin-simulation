# REF-3 digital twin extension

Extension of this platform with a lumped screening twin of the REF-3
microreactor (Light project: D₂O-moderated, rotating-drum control,
earth-vault shielded, moderator-drain shutdown). Demonstrates the whole
plant — core, drums, vessel, vault/liner, earth shield, dose boundary,
heat-rejection duct/labyrinth, TEG, drain system, sensors and protection
logic — in 2D schematic (SIM-53 `SpatialEngine`), 3D scene description,
and a standalone interactive HTML viewer.

## Components

| Piece | File | Role |
|---|---|---|
| Simulator pack | `src/digital_twin/simulator/packs/ref3.py` | Manifest + adapter + negotiation; lumped kinetics/thermal/drum-servo/drain/protection |
| Spatial views | `src/digital_twin/app/ref3_spatial.py` | Whole-plant registry (19 components) + signal bindings |
| 3D runtime hook | `src/digital_twin/app/_spatial3d_runtime.py` | Enables `Spatial3D` scene output (instanced groups, z = axial placement) |
| Demo driver | `scripts/run_ref3_twin_demo.py` | 5 scenarios, SVG snapshots, 3D scene, HTML viewer |
| Tests | `tests/test_ref3_pack.py` | 10 tests mirroring the pack contract + Light demo cases |

## Physics mapping (screening distillation, not re-validation)

- Kinetics: effective-generation-time point kinetics, g=0.084 s ASSUMED
  (calibrated: 112 pcm → ~60 s period, Light T11 filtered-period basis);
  prompt branch exact above β=670 pcm (shielded IFP measured), Λ=22.43 µs.
- Reactivity: drum-worth anchors (shielded production, pcm): 0° −2468,
  110° 0, 180° +1007 (piecewise-linear screening interpolation);
  α_f=−6.61, α_m=−13.45 pcm/K (shielded measured); burnup-swing integral
  (ASSUMED −0.35 pcm/day default); drain worth −32,000·(1−inventory) pcm
  (linearisation of measured drained states ≈ −30,800 pcm).
- Thermal: lumped lags to FP-anchored maps (Tf 539 K, Tm 420 K at FP);
  τ ASSUMED. Pressure proxy anchored at Tsat(1.5 MPa)=471.7 K (ASSUMED corr).
- Dose boundary: 0.101 µSv/h at FP (ECO-2 design-slope, 485 cm earth),
  ASSUMED ∝ power.
- Protection: median-of-3 flux/TC voting, filtered period <60 s sustained
  5 s (armed >5% FP), high-flux trip >1.2 FP, unconditional drain on any
  trip — the redesigned T11 logic demonstrated in the Light project
  (screening setpoints, unchanged).

## Demonstrations

`python scripts/run_ref3_twin_demo.py` (12 checks, all must pass):

- S1 nominal +30 pcm: stable, no trip.
- S2 runaway +500 pcm @60 s: high-flux trip ~3 s (tick 63 in reference
  run), peak 2.38×FP, unconditional drain → power collapses.
- S3 TC-A drift +20 K: voted out, median unaffected, no trip.
- S4 stuck drum servo: θ frozen at 110° despite 160° command.
- S5 flux-A bias +30%: voted out, no trip.
- Renders: 2D SVG at t=30/75/400 (core red 214%FP + amber dose at t=75),
  3D scene JSON (11 instanced groups), `examples/ref3_viewer.html`
  (open in any browser; play/pause + scrubber, live gauges).

## Status / honesty bounds

Screening twin only. It visualises and integrates the Light project's
executed screening models; it does not validate gates G5/G9/G11, carries
no licence/stamp, and its ASSUMED constants (generation time, thermal
taus, drain/refill taus, dose proportionality, setpoints) must be replaced
by designed values in detailed design. ECO-2 is adopted in the Light
project (Integrity Lead attestation 2026-12-25, conditions C1–C4); the
dose signal here uses its design-slope screening value.
