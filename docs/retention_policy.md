# SIM-70 — Data Retention, Archival and Cleanup

## Objective
Control storage growth from high-frequency telemetry and ensemble runs while
keeping archived runs exportable and readable.

## Retention policy (by run type)

| Run type | Retention | Behaviour |
|---|---|---|
| `reference` / golden | Indefinitely | Never purged; these are the verification baselines (SIM-59 golden trajectories) |
| `training` | 90 days | Routine training runs retained for a defined period |
| `failed` | 14 days | Failed runs purged sooner |
| `test` | 7 days | Test/scratch runs purged soonest |
| `ensemble` | 30 days | Raw high-frequency data downsampled after summarisation |

## Retention rules

1. **Reference/golden runs retained indefinitely.** These are the verification
   baselines used to detect physics model changes (see SIM-59).
2. **Raw high-frequency data downsampled after summarisation.** Ensemble runs
   keep summary KPIs longer than raw telemetry.
3. **Failed/test runs purged sooner** to bound storage growth.
4. **Archive/export of run-complete packages.** Each exported package is a
   self-describing, read-only record labelled `classification: simulation_training_only`
   so results are never mistaken for real operational evidence.
5. **Safe deletion with confirmation and audit.** Deletion requires an explicit
   confirmation; every export/delete/purge is written to an audit log with
   actor, run id, run type and timestamp.
6. **Storage reports** show usage by project, run, template and artifact type,
   so operators can spot growth before it exhausts storage.

## Long / ensemble testing guard

Long and ensemble test campaigns must not exhaust storage unexpectedly.
Ensemble raw data is retained for 30 days then purged; summaries/KPIs are kept
per the training retention period. Cleanup is run periodically and returns the
list of purged run ids for audit.

## Archived runs

Archived runs remain exportable and readable after upgrade. Each archived run
package reports the template version and simulator manifest hash that produced
it (see SIM-69), so an old run is never silently reinterpreted with a new model.
