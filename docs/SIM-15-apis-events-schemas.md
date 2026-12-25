# SIM-15 — APIs, events and schemas

**GitHub issue:** #11 — https://github.com/FarzardAzima/digital-twin-simulation/issues/11  
**SIM task:** SIM-15 — Design APIs, events and schemas  
**Status:** To do (per GitHub issue body)  
**Depends on:** SIM-11, SIM-14  
**Complexity:** M (4–6 days)  
**Source evidence:** GitHub issue #11 body; `SIMULATION_DIGITAL_TWIN_TASKS.md` §2 "SIM-15"; `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-15; `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` Session S3, Categories H/I; `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §4 (Negotiation details), §5.2 (Transport tiers), §5.3 (Batching, deltas, snapshots, backpressure).

---

## 1. Objective

Define stable communication between simulator, twin core, services and interfaces (issue #11).

---

## 2. Deliverables

Per issue #11, the deliverables are:

1. **API specification**
2. **Message/event catalogue**
3. **Schema registry and examples**

---

## 3. APIs and transport

Per issue #11, specify REST/WebSocket or equivalent APIs and publish/subscribe topics for:

- State deltas
- Full snapshots
- Alarms
- Commands
- Acknowledgements
- Lifecycle changes
- Simulation-clock updates

Per `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §5.2, transport tiers (one Protobuf schema set everywhere):

| Link | Mechanism | Notes |
|---|---|---|
| Simulator ↔ Twin (server) | gRPC bidi streaming | One stream per run: step-synchronised batches, commands, acks |
| Simulator ↔ Twin (local/demo) | In-process calls and subprocess + stdio length-prefixed Protobuf frames | Identical messages/semantics; debuggable |
| Twin ↔ services/recorder (server profile only) | NATS JetStream subjects `run.{id}.telemetry\|events\|commands` | Deferred from MVP (DEC-11) |
| Twin ↔ Browser | WebSocket, snapshot-then-deltas | One multiplexed socket per session; clients never talk to simulators |

MQTT rejected as primary (retain/last-will fight sim-time semantics; no rate negotiation). Kafka rejected for v1 (operational weight).

Per `CLARIFIED_TASK_AMENDMENTS.md` GR-2: every signal/record SHALL carry `(runId, tick:int64, simTimeNs:int64, seq, unit, quality)`.

Per `CLARIFIED_TASK_AMENDMENTS.md` GR-3: rates SHALL be tick-aligned integer decimations of simulator-native rates (or a declared resampler/averaging kernel); anti-aliasing on decimation mandatory.

---

## 4. Schemas

Per issue #11, define schemas for:

| Schema | Purpose |
|---|---|
| `StatePatch` | Incremental state updates |
| `CommandRequest` | Command submission |
| `CommandResult` | Command acknowledgement/result |
| `AlarmEvent` | Alarm notifications |
| `RunLifecycleEvent` | Run lifecycle transitions |
| `ScenarioDefinition` | Scenario declaration |

Per issue #11, include in every message:

- Run ID
- Asset ID
- Simulation timestamp
- Tick
- Sequence number
- Schema version
- Correlation ID

Per issue #11, define **idempotency keys** so a duplicated command cannot be applied twice.

Per `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-15:

- Add the **negotiation message catalogue** + error taxonomy (protocol §4)
- **Protobuf schema registry** with CI compat checks
- **`bindingId` on every telemetry envelope**
- Per-consumer drop/coalesce policies and queue bounds (protocol §5.3)
- Ground-truth topic ACLs

Per `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §4, message catalogue: `CapabilityQuery, ManifestAdvertisement, ValidationReport, SubscriptionProposal, CounterProposal, NegotiationResult, TemplateDraftRef, CalibrationReport, BindingContract, ManifestChanged, RenegotiationRequest, NegotiationError{code, field, detail}` — all carrying `protocolMajor/Minor, manifestHash?, bindingId?, correlationId, runId?`.

Per protocol §5.3: every batch envelope: `runId, bindingId, manifestHash, streamSeq (monotonic/run), tick, simTimeNs, qualitySummary`. Twin applies idempotently on `(runId, streamSeq)`; `bindingId` prevents an old-binding replay contaminating a new one.

---

## 5. Error taxonomy

Per protocol §4, error taxonomy (machine-readable with offending field path):

| Error code | Meaning |
|---|---|
| INCOMPATIBLE_PROTOCOL_MAJOR | Protocol major version mismatch |
| INCOMPATIBLE_MANIFEST_SCHEMA | Manifest schema mismatch |
| UNKNOWN_SIGNAL | Signal not known |
| UNIT_MISMATCH | Unit mismatch without conversion |
| RATE_EXCEEDS_BUDGET | Rate over budget |
| ROLE_FORBIDDEN_SIGNAL | Signal not allowed for role |
| LIMIT_EXCEEDED | Limit exceeded |
| MANIFEST_DRIFT | Manifest drift detected |
| CALIBRATION_FAILED | Calibration did not pass |
| UNSUPPORTED_CAPABILITY | Capability not supported |
| SNAPSHOT_INCOMPATIBLE | Snapshot incompatible |

---

## 6. Idempotency and message ordering

Per issue #11: define idempotency keys so a duplicated command cannot be applied twice. Acceptance criterion: duplicate, delayed or out-of-order simulated messages are detectable and do not corrupt twin state.

Per protocol §5.3: twin applies idempotently on `(runId, streamSeq)`; `bindingId` prevents old-binding replay contamination. Events/alarms/acks are never coalesced away; only superseded telemetry may be shed, with explicit gap marker.

---

## 7. Measurable acceptance criteria

Per issue #11, plus the clarified amendment:

| # | Acceptance criterion | Traceability |
|---|---|---|
| AC-1 | Duplicate, delayed or out-of-order simulated messages are detectable and do not corrupt twin state | Issue #11 acceptance criteria |
| AC-2 | APIs and pub/sub topics specified for state deltas, full snapshots, alarms, commands, acknowledgements, lifecycle changes, simulation-clock updates | Issue #11 detailed work |
| AC-3 | Schemas defined: StatePatch, CommandRequest, CommandResult, AlarmEvent, RunLifecycleEvent, ScenarioDefinition | Issue #11 detailed work |
| AC-4 | Every message includes: run ID, asset ID, simulation timestamp, tick, sequence number, schema version, correlation ID | Issue #11 detailed work |
| AC-5 | Idempotency keys defined so duplicated command cannot be applied twice | Issue #11 detailed work |
| AC-6 | Negotiation message catalogue + error taxonomy added | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-15 amendment |
| AC-7 | Protobuf schema registry with CI compat checks | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-15 amendment |
| AC-8 | `bindingId` on every telemetry envelope | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-15 amendment |
| AC-9 | Per-consumer drop/coalesce policies and queue bounds | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-15 amendment |
| AC-10 | Ground-truth topic ACLs | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-15 amendment |
| AC-11 | Every signal/record carries `(runId, tick:int64, simTimeNs:int64, seq, unit, quality)` | `CLARIFIED_TASK_AMENDMENTS.md` GR-2 |
| AC-12 | Rates tick-aligned integer decimations; anti-aliasing on decimation mandatory | `CLARIFIED_TASK_AMENDMENTS.md` GR-3 |

**Gate G4 (data/time/determinism):** sim-time/tick/sequence on every record; idempotency where commands/messages involved (`CLARIFIED_TASK_AMENDMENTS.md` §4 G4).

---

## 8. Dependencies

- Depends on: SIM-11, SIM-14 (issue #11)

---