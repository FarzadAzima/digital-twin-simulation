# Troubleshooting Guide

## Symptom: turbine produces no power above cut-in wind
- Cause: wind is between cut-in (3 m/s) and rated (11 m/s), so the turbine is
  in the `STARTING` state and power is zero until it reaches rated.
- Fix: this is expected behaviour; power appears at/above rated wind (see
  physics guide).

## Symptom: turbine cuts out at high wind and does not restart immediately
- Cause: cut-out at 25 m/s; restart only below 23 m/s (hysteresis band).
- Fix: wait for wind to fall below 23 m/s; this prevents chattering.

## Symptom: power exceeds rated 3 MW
- Cause: should not happen — power is clamped at `rated_power_w`.
- Fix: if observed, check that `rated_power_w` matches the template version
  (SIM-69 versioning).

## Symptom: dam level rises above the crest
- Cause: level is clamped at `dam_crest_m` (428 m).
- Fix: expected; verify spillway/gate are open to discharge.

## Symptom: alarm does not fire when value exceeds threshold
- Cause: alarm has `duration_ticks` — the value must exceed the threshold for
  N consecutive ticks; or the viewer role is not permitted (`permitted_roles`).
- Fix: wait for persistence or check role entitlement.

## Symptom: restored snapshot differs from simulator state
- Cause: only snapshot payload fields are restored (rotor speed, power,
  bearing temp, etc.); derived fields such as generator speed are recomputed
  on the next step.
- Fix: step the restored adapter once to re-derive dependent state.

## Symptom: restore rejects a snapshot (`SNAPSHOT_INCOMPATIBLE`)
- Cause: snapshot `build_hash` differs from the simulator build (model was
  upgraded). Old runs are never silently reinterpreted (SIM-69).
- Fix: run the archived scenario with the original manifest version, or
  migrate explicitly.

## Symptom: storage growing without bound
- Cause: raw high-frequency telemetry from ensemble runs.
- Fix: run retention cleanup (`RetentionManager.cleanup`); ensemble raw data
  is purged after 30 days (see retention policy).

## Symptom: operator sees fault names in alarms
- Cause: should not happen — diagnostics never name injected faults.
- Fix: check projection/role-gating; ground truth is engineer/instructor only.

## Symptom: `python -m pytest tests/ -q` fails after a model change
- Cause: golden trajectories changed (SIM-59).
- Fix: update `tests/golden/*.json` through a reviewed change record and
  re-run the suite.
