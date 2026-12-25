# SIM-07 — Logical and deployment architecture

**GitHub issue:** #60 — https://github.com/FarzadAzima/digital-twin-simulation/issues/60  
**SIM task:** SIM-07 — Design the logical and deployment architecture  
**Status:** To do (per GitHub issue body)  
**Depends on:** SIM-01–SIM-05  
**Complexity:** M (4–6 days)  
**Source evidence:** GitHub issue #60 body; `SIMULATION_DIGITAL_TWIN_TASKS.md` §2 "SIM-07"; `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-07; `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` DEC-05, DEC-11, Session S8, Categories M/N/O; `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §1.1 (three artifacts), §5.2 (transport tiers), §5.5 (runtime topology, scheduling, storage).

---

## 1. Objective

Define the components and communications needed between simulator, twin, storage, scenario services and applications (issue #60).

---

## 2. Deliverables

Per issue #60, the deliverables are:

1. **Architecture description**
2. **Component diagram**
3. **Deployment profiles for local/demo and multi-run server use**

---

## 3. Components to show (issue #60 detailed work)

Produce logical and deployment diagrams showing:

- Simulation runtime
- Twin runtime
- Template registry
- Scenario service
- Event/message layer
- Time-series/event storage
- Alarm/KPI services
- User interfaces
- Optional 3D/GIS clients

Define which components run in the same process for a lightweight local demo and which are separable services for parallel runs.

---

## 4. Failure boundaries (issue #60 detailed work)

Include failure boundaries: a crashed simulation instance must not corrupt another run or the twin registry.

Per `CLARIFIED_TASK_AMENDMENTS.md` GR-6: each run SHALL be one simulator process/container owning all coupled assets (v1, DEC-05), with the negotiated manifest+binding hashes pinned in its run manifest.

Per DEC-05 (`EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` §5): **v1: one simulator process per run owns all coupled assets.** Multi-simulator distributed barrier-step is a later phase; manifest declares `sync_domain: single`.

---

## 5. Deployment profiles

Per issue #60: define deployment profiles for local/demo and multi-run server use.

Per `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-07, architecture SHALL record:

- **DEC-05** (one simulator per run owns coupling)
- **The three deployment profiles**
- **Recorder-sidecar placement**
- **The three transport tiers** (protocol §5.2)

Per `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §5.2, the three transport tiers are:

| Link | Mechanism | Notes |
|---|---|---|
| Simulator ↔ Twin (server) | gRPC bidi streaming | One stream per run |
| Simulator ↔ Twin (local/demo) | In-process calls and subprocess + stdio length-prefixed Protobuf frames | Identical messages/semantics |
| Twin ↔ services/recorder (server profile only) | NATS JetStream subjects `run.{id}.telemetry\|events\|commands` | Deferred from MVP (DEC-11) |

Per DEC-11 (`EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` §5): one Protobuf schema set for all tiers. MVP: in-process + stdio-Protobuf locally; gRPC bridge mandatory before the second real pack. NATS JetStream only in server profile. Same images; composition-differ-only profiles (Compose demo → K3s server). Columnar segment files + Postgres index.

Per `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §5.5 (three tiers of storage):

1. **Postgres** — registry, run manifests (persisted *before* simulator starts), lifecycle, command/audit log, segment index
2. **Append-only columnar segment files** (Parquet-class, ~1–5 min sim-time each, atomic temp+rename, SHA-256) on local FS or S3/MinIO
3. **Downsampled/compaction tiers** per retention

Recorder-sidecar placement: recorder survives a simulator crash to flush partial data; separate cgroup limits (§5.5).

---

## 6. Three artifacts (protocol §1.1)

| Artifact | Lifetime | Owner | Purpose |
|---|---|---|---|
| Simulator Capability Manifest | Per simulator build/pack, immutable, `sha256` = manifestHash | Simulator | "This is what I am and what I can do" |
| Twin Template | Versioned, published, reusable | Twin/domain engineer | "This is the twin-side shape for this asset type" |
| Binding Contract | Per run, immutable once RUNNING | Both parties | "For this run: these signals at these rates/units..." |

---

## 7. Measurable acceptance criteria

Per issue #60, plus the clarified amendment:

| # | Acceptance criterion | Traceability |
|---|---|---|
| AC-1 | A developer can identify where physics, twin state, history and presentation logic belong without circular dependencies | Issue #60 acceptance criteria |
| AC-2 | Logical and deployment diagrams show simulation runtime, twin runtime, template registry, scenario service, event/message layer, time-series/event storage, alarm/KPI services, user interfaces, optional 3D/GIS clients | Issue #60 detailed work |
| AC-3 | Components that run in the same process (local demo) vs separable services (parallel runs) defined | Issue #60 detailed work |
| AC-4 | Failure boundaries: crashed simulation instance does not corrupt another run or the twin registry | Issue #60 detailed work |
| AC-5 | Architecture records DEC-05 (one simulator per run owns coupling), three deployment profiles, recorder-sidecar placement, three transport tiers | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-07 amendment |
| AC-6 | Each run is one simulator process/container owning all coupled assets (v1) | `CLARIFIED_TASK_AMENDMENTS.md` GR-6 + DEC-05 |

**Gate G5 (cross-task consistency):** dependencies verified against amended neighbours; terminology/units match SIM-06/SIM-08 (`CLARIFIED_TASK_AMENDMENTS.md` §4 G5).

---

## 8. Dependencies

- Depends on: SIM-01–SIM-05 (issue #60)

---