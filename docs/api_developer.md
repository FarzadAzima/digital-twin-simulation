# API / Developer Guide

## Package layout

```
src/digital_twin/
  simulator/          physics packs, kernel, runtime, sensors, faults, adapter
    packs/            wind.py, dam.py, mock.py, multi_asset.py
  twin/               state, sync, replay, alarms, registry, clock, kpi, ...
  auth/               role-based access and view projection (projection.py)
  manifests/          capability manifest schema
  observability.py    structured logs, metrics, health (SIM-68)
  retention.py        retention, archival, cleanup (SIM-70)
  negotiation/        simulator capability negotiation service
scenario/             scenario format and catalogue
app/                  role views: operator, engineering, maintenance,
                      management, shell, timeline
```

## Key interfaces

### SimulatorAdapter (wind / dam)
- `step(dt_s)` -> list[SignalSample] — advance one physics tick
- `apply_command(request)` -> CommandResult — apply a rate-limited command
- `get_true_state()` -> dict — ground truth (engineer/instructor only)
- `snapshot()` / `restore(snapshot)` — checkpoint / restore
- `schedule_fault(fault_id, start_tick, severity)` — inject a fault

### TwinStateService
- `apply_patch(run_id, asset_id, signal_id, value, tick, sim_time_ns, seq, ...)`
  — idempotent on (run, tick, seq); duplicate patches ignored
- `set_simulator_disconnected(asset_id)` / `set_held_paused(asset_id)` — quality flags

### SimulatorToTwinSync
- `subscribe(signal_id, config, listener)` — decimation, sampling
- `apply_sample(...)` — publish decimated samples
- `snapshot()` / `reconcile(snapshot)` — late-joiner recovery

### Replay
- `Recorder` — captures samples, commands, events, final KPIs
- `ReplayEngine(recording, mode="playback\|resimulation")` — playback-only or re-simulation

### ProjectionEngine (auth)
- `authorize_command(role, run_id)`, `authorize_fault`, `authorize_export`
- `can_see_ground_truth(role, run_id)`
- `project_signal(signal, role, run_id)` — drops unauthorized classes/fields

### MetricsRegistry / observability
- `record_tick(run_id, duration_s, missed_deadline)`
- `health()` — per-run status; degraded vs failed-process distinction

### RetentionManager
- `export_package(run_id)`, `delete_run(run_id, confirmed=...)`, `cleanup(...)`, `storage_report()`

## Running tests

```bash
pip install -e ".[dev]"
python -m pytest tests/ -q
```

## Adding a domain pack
Implement `build_manifest()` returning a `CapabilityManifest` and a
`SimulatorAdapter` subclass (`step`, `apply_command`, `snapshot`, `restore`,
`schedule_fault`, `get_true_state`). Register signals, commands, faults and
parameters in the manifest.
