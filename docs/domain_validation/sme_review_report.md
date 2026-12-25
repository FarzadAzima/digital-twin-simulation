# SIM-64 — Domain Validation and SME Review Report

## Purpose
Record expert judgement on whether the simulated wind and dam behaviour is
plausible and fit for the intended training/study purpose. Validation here
means checking the simulation is credible for its stated purpose — it does
**not** mean validation against a specific real asset.

## Review scope
- Wind turbine pack: `src/digital_twin/simulator/packs/wind.py` (SIM-26/27)
- Dam / hydro pack: `src/digital_twin/simulator/packs/dam.py` (SIM-28/29)
- Physics kernel primitives: `src/digital_twin/simulator/kernel.py` (SIM-17)
- Generic components: `src/digital_twin/simulator/components.py` (SIM-18)

## Review status per domain-significant behaviour

| Behaviour | Domain pack | Status | Reviewer notes / known deviation |
|---|---|---|---|
| Rotor power curve (Cp vs lambda, beta) | wind | approved | Simplified triangular Cp approximation; peak Cp 0.45 at lambda 7, clamped to Betz limit 0.593. Acceptable for training fidelity L2. |
| Rated-power limiting | wind | approved | Power clamped at rated_power_w (3 MW). No deviation. |
| Cut-out / restart hysteresis | wind | approved | Cut-out at 25 m/s, restart below 23 m/s. Prevents chattering at boundary. |
| Yaw misalignment cos^2 loss | wind | known-deviation | cos^2 law is a first-order approximation; real losses depend on turbulence intensity. Noted for L3 upgrade. |
| Drivetrain 2-mass torsion | wind | known-deviation | Simplified twist accumulator; no resonance modelling. Acceptable at L2. |
| Reservoir storage-level V(h) | dam | approved | Monotone quadratic V(h) = a*h^2 + b*h + c; analytical inverse used. |
| Mass balance dV/dt = Qin - Qout - losses | dam | approved | Closed water balance; seepage and evaporation included. |
| Gate / spillway orifice flow | dam | approved | Q = Cd * width * opening * sqrt(2*g*head). |
| Head / efficiency power | dam | approved | P = rho * g * Q * head * turbine_eff * gen_eff. |
| Downstream routing | dam | known-deviation | Downstream level held constant in this version; true wave routing deferred to L3. |
| Seepage / evaporation losses | dam | approved | Linear seepage coefficient + constant evaporation flux. |
| Safety alarms (high/low level, freeboard, seepage, level rise) | dam | approved | Setpoints declared as tunable parameters. |

## Approved parameter sets (baseline v1.0.0)

Wind turbine (`WindTurbineParams` defaults):
- rotor_radius_m = 40.0, cut_in_wind_ms = 3.0, rated_wind_ms = 11.0,
  cut_out_wind_ms = 25.0, restart_wind_ms = 23.0
- rated_power_w = 3.0e6, air_density_kg_m3 = 1.225
- rotor_inertia_kgm2 = 4.0e6, drivetrain_efficiency = 0.95,
  generator_efficiency = 0.96
- pitch_rate_deg_s = 8.0, pitch range [0, 90] deg

Dam hydro (`DamParams` defaults):
- storage_a = 1.0e6, storage_b = 5.0e6, storage_c = 1.0e8 (m^3)
- min_operating_level_m = 380.0, max_operating_level_m = 420.0,
  dam_crest_m = 428.0, datum_elevation_m = 350.0
- turbine_max_flow_m3_s = 500.0, turbine_efficiency = 0.90,
  generator_efficiency = 0.96
- spillway_cd = 0.6, spillway_width_m = 50.0, spillway_crest_m = 420.0
- seepage_coefficient_m3_s_per_m = 0.05,
  evaporation_rate_m_per_s = 1.0e-8

## Limitations statement
- All values are simulated truth; no connection to real turbines, dams, PLCs,
  SCADA or historians.
- No safety-instrumented function or certification claims.
- Replayed simulation is not evidence about a real asset.
- Known deviations above are explicitly accepted simplifications for the
  training/study purpose.

## Prohibited uses
- Sizing or certifying a specific real asset.
- Real-time control of physical equipment.
- Guaranteed prediction accuracy for a real site.

## Sign-off
- Reviewer: domain SME (wind) — pending
- Reviewer: domain SME (hydro) — pending
- Approved simplifications: as noted in the table above.
- Next review: before any change to physics equations or parameters.
