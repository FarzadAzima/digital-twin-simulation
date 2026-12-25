# Scenario Authoring Guide

Scenarios drive boundary inputs (wind, inflow), fault schedules, commands and
stop conditions for a simulation run.

## Scenario anatomy

A scenario references a twin template and supplies:

| Field | Meaning |
|---|---|
| `template_ref` | e.g. `wind-turbine` or `dam-hydro` |
| `template_version` | pinned version (never silently reinterpreted) |
| `boundary_inputs` | time series of wind speed / inflow |
| `fault_schedule` | list of (fault_id, start_tick, severity) |
| `commands` | list of (command_id, tick, value, actor) |
| `duration_s`, `tick_duration_s` | run length and physics step |

## Authoring a wind scenario (example)

```yaml
template_ref: wind-turbine
template_version: "1.0.0"
duration_s: 60.0
tick_duration_s: 0.02
boundary_inputs:
  - input_id: wind_speed_ms
    values: [[0, 2.0], [10, 14.0], [40, 26.0], [60, 22.0]]  # [tick, value]
fault_schedule:
  - fault_id: bearing_degradation
    start_tick: 30
    severity: 0.5
commands:
  - command_id: emergency_stop
    tick: 50
    value: 1
    actor: operator
```

## Authoring a dam scenario (example)

```yaml
template_ref: dam-hydro
template_version: "1.0.0"
duration_s: 3600.0
tick_duration_s: 1.0
boundary_inputs:
  - input_id: inflow_m3_s
    values: [[0, 100.0], [600, 500.0], [1800, 100.0]]
fault_schedule:
  - fault_id: gate_stuck
    start_tick: 600
    severity: 0.8
commands:
  - command_id: gate.set
    tick: 1200
    value: 80.0
    actor: operator
```

## Rules

- Pin the template version; upgrades produce a new manifest hash and a new
  run — old runs are never silently reinterpreted (SIM-69).
- Fault truth is separate from twin detection: instructors see injected
  faults; operators see alarms only.
- Commands carry an `actor` and `effective_tick` for audit attribution
  (SIM-66).
