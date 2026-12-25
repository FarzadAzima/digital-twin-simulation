# Digital Twin Simulation — User Guide

Run and interpret reference scenarios using this guide alone. No developer
assistance is required for the common operator/engineer tasks below.

## 1. Roles and what each role can do

| Role | Can do | Cannot do |
|---|---|---|
| Operator | Start/pause/stop a scenario, respond to faults, view live telemetry and alarms | Inject faults, see ground-truth state |
| Engineer | Configure templates and parameters, branch checkpoints, compare runs, view true state | Administer users/tenancy |
| Instructor | Inject hidden faults, run training scenarios, observe trainee responses | — |
| Maintenance | Interpret health evidence, acknowledge alarms, review vibration/temperature trends | Issue power/gate commands |
| Manager | Read summary/KPI reports, view storage and retention reports | Commands, faults, configuration |
| Administrator | Register/deprecate templates, manage assets, run cleanup/retention | — |

Ground truth (true state, fault truth) is visible only to **engineer** and
**instructor**; it is removed from operator/maintenance/manager payloads
entirely (not merely hidden).

## 2. Running a reference scenario (worked example)

### Wind turbine scenario

1. Start the platform (see [deployment guide](deployment_guide.md)) or run
   locally:

   ```bash
   PYTHONPATH=src python scripts/run_demo.py
   ```

2. The reference wind scenario steps through:
   - below cut-in (3 m/s): turbine **parked**, power 0 W
   - ramp to 14 m/s: **generating**, power rises and is capped at the rated
     3 MW
   - gust to 26 m/s (above cut-out 25 m/s): **cut-out**, parked, power 0 W
   - wind falls below restart (23 m/s): ready to start again (hysteresis)

3. Interpret the results: `peak_power_w` must be > 0 and <= 3 MW; the final
   state after the gust is `parked`.

### Dam / hydro scenario

1. Run `scripts/run_demo.py` (dam section).
2. The reference dam scenario:
   - sustained inflow (300 m3/s) raises reservoir level
   - level stays below the 428 m crest
   - opening the gate (80%) releases water; level responds

3. Interpret: `final_level_m > initial_level_m` and `<= 428 m`.

## 3. Responding to a fault (operator)

When an alarm fires (e.g. "High reservoir level"):

1. Acknowledge the alarm from the operator view.
2. Check the supporting signals (level, inflow, gate position).
3. If a developing fault is suspected, raise it with an engineer/instructor —
   operators do not inject faults or see ground-truth fault names.

## 4. Branching and comparing runs (engineer)

1. Open a completed run and create a checkpoint.
2. Branch with a different pitch or release policy.
3. Replay the original run for comparison.
4. Compare branch traces (power, level, flood peak) side by side.

## 5. Where to find more

- [Deployment guide](deployment_guide.md) — profiles, ports, startup/shutdown
- [Scenario authoring](scenario_authoring.md) — authoring new scenarios
- [Physics guide](physics_guide.md) — wind and dam model equations
- [Fault catalogue](fault_catalogue.md) — faults, signatures, alarms
- [API / developer guide](api_developer.md) — programmatic access
- [Troubleshooting](troubleshooting.md) — common problems and fixes
- [Retention policy](retention_policy.md) — data lifecycle
- [SME review report](domain_validation/sme_review_report.md) — approved parameters & known deviations

## 6. Safety and scope

This is a **simulation-only** training/study platform. It does not connect to
real turbines, dams, PLCs or SCADA, does not control physical equipment, and
replayed simulation is not evidence about a real asset.
