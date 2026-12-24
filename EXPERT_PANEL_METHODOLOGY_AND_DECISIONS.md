# Expert Panel Review — Methodology, Roles and Decisions

## 0. Provenance

- **Baseline reviewed:** `SIMULATION_DIGITAL_TWIN_TASKS.md`, tasks SIM-01–SIM-72, phases 0–9, milestones M0–M7.
- **Panel:** five independent expert reviews were commissioned in parallel — Multiphysics/Simulation Modelling, Digital Twin Architecture & Simulator Integration, DevOps/Platform/SRE, Frontend/Visualisation/UX, and Facilitator/Systems-Engineering Methodologist.
- **Companion documents:** `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` (the merged manifest schema, handshake, near-real-time sync design, and the full expert Q&A record) and `CLARIFIED_TASK_AMENDMENTS.md` (new tasks SIM-11A/31A/33A/46A/48A/53A/53B plus normative amendments to existing SIM tasks). This file owns *how the discussion is run and decided*; the other two own the technical content.

### Headline verdicts of the panel

1. The 72-task baseline is strong on twin mechanics but under-specifies **how the twin knows what a simulator is**. SIM-09 templates assert signals/units; nothing forces a simulator to declare its physics, solver, timescales, coupling topology, validity envelope, or checkpoint completeness. Silent unit errors, unstable integration, mass/energy leaks and false-precision KPIs enter exactly there.
2. The user's interrogation idea is adopted, formalised: **Capability Advertisement + Subscription Negotiation + Calibration + Binding Contract**. Free-form Q&A is replaced by a structured, versioned, hashed **Simulator Capability Manifest** (Section 2 of the protocol document), a proposal/counter-proposal negotiation, a calibration probe that proves the manifest true, and a per-run binding contract.
3. Executable-platform gaps (DevOps): one container per run, shim-owned integer-tick clock, explicit speed degradation instead of step-skipping, per-consumer backpressure, three-tier storage. A 50-turbine farm at 200 signals × 10 Hz recording is ~360M samples/sim-hour (~0.5–6 GB/h) — class-based rates are a feasibility requirement, not an optimisation.
4. Frontend gaps: no rendering/subscription budgets, no single timeline-cursor contract, no fleet view, no simulator-onboarding task, accessibility retrofitted too late, and SIM-47 must be enforced as **server-side allowlist projection**, never UI hiding.
5. Process: every clarified clause must trace `Question → Decision (ADR/log) → SIM requirement → Test`. Two definitions of done (clarified vs implemented) are never conflated.

---

## 1. Discussion methodology

### 1.1 Roles (RACI) and veto rights

One person may not silently hold two Accountable roles in the same decision; if they do, they declare which hat they are wearing. *Veto = written rationale required; overridable only by the Sponsor as recorded risk acceptance, which must downgrade the affected claim (e.g. “quantitatively defensible” → “plausible for demo”).*

| Role | Owns (Accountable) | May veto |
|---|---|---|
| Facilitator / Methodologist (FAC) | Agenda, timeboxes, decision process, quorum — never technical content | Process only |
| Scribe / Configuration Manager (CM) | Question Register, ADR Log, amended-task redlines, baseline versions, traceability matrix | Baseline integrity |
| Sponsor / Product Owner (SPO) | Scope, use-case priority, cost/fidelity trade-offs, final baseline sign-off | Scope and spend |
| Systems / Twin Architect (ARC) | Architecture (SIM-07), ontology (SIM-08), cross-cutting consistency | Cross-task consistency |
| Twin Integration Lead (INT) | Adapter (SIM-11), time (SIM-12), APIs (SIM-15), sync/command (SIM-32–34), manifest negotiation | Determinism and sync semantics |
| Multiphysics Lead (MPH) | Physics kernel (SIM-17), components (SIM-18), fidelity method (SIM-03), numerical validity | Numerical/physics validity claims |
| Wind SME (WND) | Wind pack (SIM-26/27), wind fidelity/KPIs/alarms | Wind fidelity/validity claims |
| Dam/Hydro SME (HYD) | Dam pack (SIM-28/29), hydro fidelity, safety-KPI labelling | Dam fidelity/validity and safety-wording claims |
| Simulation Runtime Lead (SIM) | Runtime (SIM-16), actuators/sensors/faults/snapshots (SIM-20–24) | Runtime lifecycle correctness |
| Data / Provenance Architect (DAT) | Data model (SIM-14), history/replay/lineage/retention (SIM-36/41/42) | Provenance/replay correctness |
| Frontend / UX Lead (FE) | Role views (SIM-46–53), live-vs-replay distinction, command UX | Any design permitting live/replay or ground-truth leakage confusion |
| DevOps / Operations Lead (OPS) | Deployment/performance/security/observability (SIM-62/63/66–68) | Performance/deployment claims; with ARC, ground-truth leakage |
| Verification & Validation (V&V) | Testability and acceptance gates (SIM-59–65) | Untestable acceptance criteria |

Artefact accountability (abridged): scope SIM-01 → SPO; fidelity SIM-03 → MPH (WND/HYD per domain); ontology/template SIM-08/09 → ARC; **manifest + interrogation protocol SIM-11/15 → INT with ARC concurrence**; time/RNG/sync/command SIM-12/13/33/34 → INT; physics packs SIM-26–30 → WND/HYD; storage/history/replay SIM-14/36/41 → DAT; scenarios/experiments SIM-39–45 → ARC; UX SIM-46–53 → FE (data semantics INT); performance/deployment/security SIM-62/63/66–68 → OPS; tests SIM-59–65 → V&V; Question Register/ADR/baseline integrity → CM; final baseline release → SPO.

### 1.2 Pre-reads and evidence spikes

- Issued **T−3 working days**, hard cap ~15 pages/session: (i) 1-page decision brief per blocking question (options A/B/C, recommendation, cost/risk); (ii) exact task excerpts in scope; (iii) artefact under review as a *diff*; (iv) evidence/spike results; (v) Question Register extract for the session.
- Written annotations due **T−1 noon**; unannotated = assumed read. New documents are never tabled in-meeting — they go to async review.
- FAC opens with a 5-minute cold-read check (“state the decision you were asked to make”); failure defers the item.
- Between sessions S2–S4, three time-boxed spikes (≤3 days each, named owner, written result): **SP-1** manifest skeleton interrogated by the twin against the mock simulator; **SP-2** time/tick + command-queue sequence diagram; **SP-3** sync throughput/lag budget estimate. A decision taken without evidence is marked *Provisional* (see ADR rules).

### 1.3 Question lifecycle — the Question Register

The Question Register is the single intake; verbal/chat comments are converted by CM within 24h or they do not exist.

Register fields (one row per question):
`Q-ID | Category (A–P, §3) | Task IDs | Question (single, testable, one decision) | Why blocking — what forks if unanswered | Severity (Blocking/Major/Minor) | Asked by | Owner expert | Consulted | Options A/B/C + recommendation | Evidence/spike needed | Needed-by session | Status | Decision (ADR/log ID) | Amended task clause(s) | Verification test ID | Residual risk + revisit trigger`

Rules: one question = one decision; compound questions are split by CM. “What rate?” is invalid — the valid form is: *“What is the publish rate, decimation rule, and lag budget (ticks and wall-clock) for Signal X at speed factors 0.1×–60×?”*

Lifecycle: `RAISED → TRIAGED → CLARIFYING → IN-DISCUSSION → DECIDED | DEFERRED(with trigger+date) | REJECTED(out-of-scope, sponsor-agreed) → TRACED → VERIFIED-CLOSED`.

1. **Triaged** (CM+FAC, ≤48h): severity, owner, session assignment, duplicate merge.
2. **Clarifying**: owner investigates/prototypes async; no meeting time is spent gathering facts.
3. **In-discussion** (§1.4): decision, or deferral with spike + date.
4. **Decided**: CM drafts ADR/log entry + exact amended task wording; scribe reads it back verbatim in-session.
5. **Traced**: CM applies the redline, notifies every downstream task owner; consulted owners have a 48h async objection window.
6. **Verified-closed**: V&V confirms the amended clause has a test/acceptance check. Decisions without traceable task text are *not* closed.

### 1.4 Session discussion protocol (per item, timeboxed)

1. Owner briefs options (≤10 min) — evidence first, advocacy last.
2. Clarification questions only (meaning, not preference).
3. Opposing expert presents the strongest counter-case.
4. Score options against fixed criteria: interoperability/easy simulator onboarding; near-real-time feasibility; determinism/replayability; implementation cost; reversibility; security / ground-truth separation.
5. Decision by the Accountable role (§1.1), after quorum check. Dissent is recorded verbatim in the ADR.
6. CM readback of exact normative wording → amended task clause.
7. Session exit check (§2).

Quorum: FAC + CM + Accountable owner + owners of every task ID affected. Proxy only with written pre-read annotation.

### 1.5 Decision Log / ADR format

Major decisions (cross-cutting, costly to reverse, or schema/protocol-defining) → **ADR**. Minor, local, reversible → **Decision Log** entry (5 fields).

```
ADR-NNN: Title
Status: Proposed | Accepted | Provisional-until <date/trigger> | Superseded-by ADR-NNN | Rejected
Date / Session / Deciders / Dissenters
Context & decision drivers
Options considered (option | pros | cons | cost | risk | reversibility)
Decision (normative: system SHALL …)
Consequences (positive / negative / new obligations)
Compliance: tasks, schemas, manifests that must conform (IDs)
Verification: how conformance is tested (test IDs SIM-59–65)
Revisit trigger / expiry (for Provisional)
```

Seeded ADR candidates: **ADR-001** Simulator interrogation & manifest protocol; ADR-002 simulation-time/tick model; ADR-003 ontology & template versioning; ADR-004 sync transport & snapshot/delta reconciliation; ADR-005 command lifecycle & idempotency; ADR-006 run provenance/manifest & retention; ADR-007 ground-truth segregation & role projection.

### 1.6 Escalation for disagreements

- **L0 Owner pair:** affected owners resolve async, ≤48h.
- **L1 Session:** timebox expires → item parked, spike assigned with date; session continues.
- **L2 Architecture Board** (ARC + INT + MPH + DAT + FE + OPS; convened by FAC ≤5 working days): decides cross-cutting disputes; domain vetoes apply here.
- **L3 Sponsor:** scope, cost, fidelity-vs-schedule only. SPO may accept risk in writing but may **not** overrule a physics-validity, determinism, or leakage veto — must instead downgrade the claim.
- **Deadlock default:** choose the least irreversible, mock-compatible option; record revisit trigger. No silent majority vote on veto domains.
- Any item escalated twice goes to L3 with a forced decision date; “defer indefinitely” is prohibited — deferral requires trigger + owner + date.

### 1.7 Two definitions of done — never conflated

- **(a) Clarified-DoD** (this review; gates in §4): task text amended with numbered normative requirements, closed/deferred questions traced, quantitative acceptance tests referenced.
- **(b) Implementation-DoD** (preserved from the original task): its stated Deliverables + Acceptance Criteria, *plus* the clarified clauses. A task is only “done” when both pass. The clarified baseline restates (b) explicitly per task so implementers need only one document.

### 1.8 Producing and versioning the final clarified baseline

CM assembles, in order: **(1)** amended task list v1.0 (each requirement numbered `SIM-xx-Rnn`, tagged Q-ID/ADR-ID); **(2)** Question Register (closed/deferred); **(3)** ADR + Decision Log; **(4)** normative annexes (manifest schema + worked mock/wind/dam examples, signal/KPI/alarm tables, scenario schema fields); **(5)** Traceability Matrix `Q → ADR → SIM requirement → test (SIM-59–65)`; **(6)** residual-risk/spike register; **(7)** revised M0–M7 order & MVP; **(8)** sign-off sheet (SPO + all A-roles).

Versioning: `v0.9` = S9 pre-read; **`v1.0` = signed freeze** (hash/archived snapshot + changelog + original→clarified diff annex). Post-freeze: `v1.0.x` errata only (no semantics); `v1.1` clarifications, no behaviour change; `v2.0` semantic/schema change — requires new ADR, impact analysis on affected Q/requirements/tests, migration note per SIM-69. All post-freeze changes via `CR-NNN` (Impact → Approve → Trace → Retest).

---

## 2. Session plan (9 sessions, 2–3 h each, plus spikes)

| # | Title / Tasks | Objective | Required outputs (exit criteria) | Must attend |
|---|---|---|---|---|
| S0 | Kickoff & M0 charter — SIM-01,02,04,06 | Adopt methodology; rank use-cases; agree exclusions & decision calendar | Signed RACI; ranked use-cases; exclusions; seeded ADR list; Register Categories A+P opened | All |
| S1 | Scope, boundaries & fidelity — SIM-02,03,05,06 | Two developers must derive the same first model: boundaries, L0–L3 per subsystem, golden scenarios quantified | Boundary matrix; fidelity matrix *draft with per-signal tolerance method*; reference scenarios with pass/fail outcomes | SPO, ARC, MPH, WND, HYD, V&V |
| S2 | **Canonical model & simulator interrogation** — SIM-08,09,10,11,25,31,35 | Decide ADR-001/003: ontology, template, property taxonomy, manifest contents + negotiation handshake, conformance levels | Manifest schema v0 (§3C of protocol doc); handshake sequence; generated-draft-template rule (engineer-approved, never auto-trusted); mock-adapter obligations | ARC, INT, MPH, SIM, DAT, FE, V&V |
| S3 | Time, determinism, data & APIs — SIM-12,13,14,15,32,33,36,37,58 | ADR-002/004/006: clock/tick/multi-rate, RNG streams, provenance, message catalogue, lag budgets | Clock spec; RNG stream map; run-manifest fields; `StatePatch/Command/Alarm/Lifecycle` + negotiation schemas; per-signal-class rate+lag budget table | INT, DAT, MPH, OPS, SIM |
| S4 | Runtime & closed loop — SIM-16–24,33,34 | Lifecycle, kernel/component contracts, sensor/actuator/command semantics, snapshot content, failure modes | State machine incl. NEGOTIATING/CALIBRATING; command ack lifecycle (idempotent, tick-boundary); snapshot field list incl. RNG/queue/future events; error taxonomy | SIM, MPH, INT, OPS, V&V |
| S5 | Domain packs deep-dive — SIM-25–30 (+17–22 applied) | Per-signal tables for wind & dam; pack conformance to manifest; quantified faults/KPIs/alarms | Complete signal tables per pack; fault catalogue with signature + detection-delay targets; farm/cascade topology rules | MPH, WND, HYD, INT, V&V |
| S6 | Scenarios, replay, experiments — SIM-39–45,36,41 | Recorded vs re-simulated; branching/lineage; instructor ground-truth segregation | Scenario schema field list; replay-manifest contents; branch divergence rules (incl. seed-mismatch warning); leakage test cases | DAT, INT, SIM, FE, SPO |
| S7 | UX, roles & visualisation — SIM-04,46–53,54–58 | Role projections, live/replay distinction, staleness/gap honesty, command confirmation, API surface | Permission×projection matrix; mode-confusion rules; chart gap/staleness rules; SIM-54–58 scoped or deferred-with-trigger | FE, INT, SPO, WND, HYD, OPS |
| S8 | Non-functionals, V&V, deployment — SIM-59–72,07,62,63,66–70 | Reference-hardware scale targets, resilience matrix, security/audit, versioning/migration/retention, pilot script | Perf budget table (1 turbine, 50-turbine farm, cascade, 20-run ensemble — as *test* targets); failure-mode matrix; release/versioning rules; SIM-72 pilot pass/fail script | OPS, V&V, ARC, INT, MPH |
| S9 | **Baseline freeze gate** | Burn down Blocking questions; apply §4 gates; sign v1.0 or conditional freeze | Zero Blocking Qs (or sponsor risk-acceptances with triggers); signed baseline v1.0; revised implementation order & MVP; spike backlog with dates | All A-roles + SPO |

Interspersed: SP-1 after S2, SP-2 after S3, SP-3 after S3/S4. Async 48h objection window after each session for downstream owners.

---

## 3. Master question categories A–P (owners and tasks clarified)

> Answer **per signal / per component / per task**, in tables — not prose. A category is cleared only when every applicable task ID has a traced answer. Full expert Q&A per category is recorded in `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §6.

| Cat | Must-clear questions (ask verbatim, per item) | Owner | Clarifies |
|---|---|---|---|
| A. Purpose, scope, prohibited claims | Primary use-case per feature? Actor + decision supported? Excluded: real SCADA/PLC, control of physical kit, safety certification — restated where shown to users? Max acceptable run time per use-case? Evidence of usefulness? | SPO/ARC | SIM-01,05,64,71,72 |
| B. Boundaries, ontology, identity | In/out per subsystem (rotor→grid? reservoir→downstream?)? Physical vs signal-only vs metadata vs excluded? Entity/relationship types sufficient for *both* domains unchanged? ID stability across clone/instantiate/branch? Topology change at runtime — allowed events only? | ARC (+WND/HYD) | SIM-02,08,09,31,35 |
| C. Simulator interrogation — manifest & negotiation | Manifest fields: identity+version+hash? Capabilities/ops supported & unsupported behaviour? Full entity graph (“what is twinned”)? Signal catalogue: direction, SIM-10 classification? Per-signal: unit (SI form), range, resolution, native rate, publish rate, fidelity L0–L3, validity envelope? Commands: ranges, rate limits, interlocks, ack/reject semantics? Time model: tick, step, multi-rate map, speed factors? RNG streams? Snapshot/restore capability+format? Limits: max entities/runs, throughput, latency? Health/error catalogue? Negotiation: schema-version compatibility, mismatch → reject vs degrade, pinning, re-interrogation triggers? Conformance suite for a *new* simulator? | **INT** (+MPH,SIM) | SIM-09,10,11,12,15,25,31,32,33 |
| D. Signal semantics | Per signal: true/observed/commanded/calculated? Unit+scale+range+resolution? Sample period, jitter, quantisation? Quality flags & staleness threshold (ticks *and* wall-clock)? Acceptable error vs reference, and where (demo-plausible vs defensible)? Gap/dropout rendering — never interpolated as valid? | MPH/WND/HYD + INT | SIM-03,10,19,32,33,36,37,49 |
| E. Time, ticks, determinism, RNG | Sim-time vs tick vs wall-clock separation? Command-to-tick-boundary rule? Multi-rate ratios fixed or negotiated? Speed-factor degradation rule if 1× unsustainable? Master/stream seeds, recording of user-consumed randomness? Bit-identical vs tolerance equivalence, across machines? | INT+MPH | SIM-12,13,16,23,41,60 |
| F. Physics & numerics | Equations/assumptions per component; fixed vs variable step, tolerances, algebraic loops, invalid-state detection? Conservation checks (mass/energy balance closure tolerance)? Operating-state machines? Validity envelope + out-of-envelope behaviour/display? | MPH/WND/HYD | SIM-17,18,21,26,27,28,29,30,59,64 |
| G. Sensors, actuators, faults | Sensor params (bias/gain/noise σ/drift/lag/delay/dropout) + independent RNG stream? Actuator: travel time, dead time, saturation, stiction, partial failure, feedback? Local controllers inside simulator — boundary vs twin commands? Fault: target, severity, ramp, duration, recovery, trigger; signature, detection-delay + false-alarm targets? Audit of inject/remove? | MPH/WND/HYD + SIM | SIM-19,20,22,24,27,29,38,61 |
| H. Sync, storage, history, provenance | Delta vs snapshot cadence; late-joiner reconciliation; duplicate/out-of-order/drop handling? Near-real-time budget: lag in ticks + ms at each speed factor, per signal class? Decimation decided by whom (manifest default vs twin policy)? Raw vs downsampled retention windows? Every record: run/asset/signal IDs, sim-time, tick, seq, unit, quality? KPI formula versioning live vs replay? | INT/DAT | SIM-14,32,33,36,37,41,42,70 |
| I. Commands & closed loop | Authorised roles × run-states × targets matrix? Validation (unit/range/expiry/idempotency-key TTL)? Reject vs clamp — per command, stated? Feedback signals proving physical effect? Loop prevention? Confirmation UX for significant commands? | INT (+FE,ARC) | SIM-20,34,47,48,66 |
| J. Scenarios, experiments, instructor mode | Scenario fields, defaults, validation errors (field-level)? No credentials/absolute paths? Recorded inputs sufficient for identical re-simulation? Branch lineage + first-divergence; seed-mismatch comparison warning? Ensemble aggregation? Ground-truth visibility per role — API-level tests, not UI-only? | DAT/INT + SPO | SIM-39,40,41,42,43,44,45,56 |
| K. UX & visualisation | Live/paused/replay/branch/completed — unmistakable at all times? Deep-link context (run+asset+sim-time) preserved? True-vs-observed only in authorised views? 3D binding = same twin state at same cursor; 2D fallback complete? Accessibility/keyboard basics? | FE | SIM-46,47,48,49,50,51,52,53,65 |
| L. Prediction, optimisation, data, external API | Predictor: horizon, window, version, uncertainty, scored-vs-actual? Optimiser: infeasible candidates reported, never silently clamped? Dataset: leakage-safe splits by run, fault labels, quality report? External API: role-scoped keys, no direct history writes? | INT/DAT/MPH | SIM-54,55,56,57,58 |
| M. Performance & scale (near-real-time) | Reference hardware? Targets: tick duration, telemetry msg/s, storage MB/s, UI latency, concurrent runs — for 1 turbine / 50-turbine farm / cascade / 20-run ensemble / long run? Degradation: explicit speed reduction, never silent time drift? Bottleneck instrumentation? | OPS+INT+MPH | SIM-16,30,33,43,62,68 |
| N. Resilience, security, audit | Each failure (crash, broker loss, restart, disconnect, corrupt snapshot, invalid scenario/command): twin shows stale/disconnected — never frozen-GOOD? Resume only from complete checkpoint? Audit: actor+sim-time for command/fault/scenario/export/admin? Ground-truth least-privilege? “Simulation-only” labelling on exports/reports? | OPS (+ARC) | SIM-47,48,63,66 |
| O. Deployment, versioning, retention | Profiles (demo/workstation/server): components, ports, startup order, offline? What is versioned (template/scenario/adapter/model/KPI/snapshot) + compatibility/migration per artefact? Archived run still interpretable after upgrade? Retention per run class + archive package format + safe deletion? | OPS/CM | SIM-07,67,68,69,70,71 |
| P. Verification & acceptance | Golden scenarios executable pass/fail without subjective judgement? Analytical/reference cases + tolerance rationale? Determinism/replay/sync test matrix incl. injected loss/delay? Sensor/fault/alarm statistical tests? SME sign-off or known-deviation note per domain behaviour? Pilot (SIM-72) script roles+evidence? | V&V | SIM-05,59,60,61,62,63,64,65,72 |

---

## 4. Quality gates — a clarified task must pass all applicable checks

Gate verdict per task: **Pass / Conditional** (risk accepted, trigger+date recorded) **/ Fail**. Baseline freeze (S9) requires zero Fail, zero open Blocking questions.

- **G1 Unambiguity (“two-developer” test, SIM-02):** objective restated as outcome; in-scope/out-of-scope explicit; every verb-object pair implementable without asking; no undefined terms (glossary SIM-06 cited); assumptions/limitations listed.
- **G2 Normative contract completeness:** numbered SHALL-requirements; inputs/outputs with direction; for simulator-facing tasks, manifest fields answered per Category C; schema version + compatibility/error behaviour; unsupported-operation behaviour defined.
- **G3 Quantitatively testable:** acceptance criteria numeric (tolerances, rates, lag budgets, detection delays); pass/fail observable without subjective judgement; test ID(s) assigned (SIM-59–65); golden/reference case named where applicable.
- **G4 Data/time/determinism:** units, scale, range, resolution per signal; sim-time/tick/sequence on every record; true/observed/commanded/calculated classification; quality/staleness semantics; RNG stream + reproducibility rule; idempotency where commands/messages involved.
- **G5 Cross-task consistency & traceability:** dependencies verified against amended neighbours; `Q-ID → ADR/Decision → requirement → test` chain complete; no orphan decisions or requirements; terminology/units match SIM-06/SIM-08.
- **G6 Failure, security, honesty:** failure modes + user-visible state (never false-GOOD); role/permission rule + ground-truth leakage check; audit fields (actor, sim-time, wall-time, correlation ID); “simulation-only” caveat where outputs presented; observability hook named.
- **G7 Baseline readiness:** owner + Accountable sign-off; downstream 48h objection window cleared; residual risks/deferrals have owner+trigger+date; version/changelog updated by CM.

**Session exit gate (S1–S8):** decisions read back and minuted; amended wording drafted same-day; Blocking Qs for next session issued as pre-reads; spikes assigned with dates. **Freeze gate (S9):** G1–G7 pass rate reported per task (72/72 table), manifest conformance suite defined, MVP/M0–M7 order re-approved — then SPO signs baseline v1.0.

---

## 5. Consolidated human-decision register

Decisions were merged across the five experts. “Recommended default” is the panel's position to adopt unless the Sponsor/owner rules otherwise at the cited session. No decision may remain undecided-by-default past its needed-by gate.

| # | Decision | Recommended default | Owner | Needed by |
|---|---|---|---|---|
| DEC-01 | Scale targets + reference hardware (concurrent runs, ensemble size, signals×rate, longest run; named machines/browsers) | Set quantified targets before SIM-62 can be written; budgets in protocol §5 are provisional until a SIM-25 mock stress spike measures them | SPO + OPS/MPH | S1/S8; spike SP-3 |
| DEC-02 | Fidelity scope per subsystem (flexible modes? water hammer? grid dynamics? structural dam response?) — L3 co-simulation via FMI is a programme, not a task | Assign L0–L3 per component *and per signal* (SIM-03); declare omissions in manifest; never claim transient KPIs a lumped model cannot produce | WND/HYD + MPH, SPO gate | S1/S5 |
| DEC-03 | Solver strategy: fixed vs variable vs multi-rate subcycling | Multi-rate fixed-step (physics substeps inside macro-steps) as default; variable-step only with declared determinism-class downgrade; publish `dt_stability`/`dt_accuracy` and the rate table in the manifest | MPH + INT (ADR-002) | S3/S4, spike SP-2 |
| DEC-04 | Simulator provenance & licensing: first-party only or third-party packs? Licence-locked/dongle tools? | Untrusted-container baseline mandatory for any non-first-party pack; licence type declared in manifest; dongle/host-locked = explicit waiver profile on a designated host | SPO + OPS | Before SIM-16/25 |
| DEC-05 | Co-simulation scope (FMI, multi-simulator lockstep) | **v1: one simulator process per run owns all coupled assets.** Multi-simulator distributed barrier-step is a later, separately designed phase; manifest declares `sync_domain: single` | ARC/INT + MPH | S2 (ADR-001) |
| DEC-06 | Determinism promise & tolerance policy | Three promises stated verbatim: headless re-simulation bit-exact on same arch/build, tolerant cross-arch; playback exact; live human runs explicitly *not* bit-reproducible. Tolerance changes need signed model-change record | INT + V&V | S3/S8 |
| DEC-07 | Rate budgets per fidelity class | Demo ≤5 Hz operator signals; engineering ≤10–50 Hz selected signals; debug bursts negotiated & time-boxed. Per-signal `minRateForFidelity` anti-aliasing guidance in manifest | INT + MPH/FE | S3, validated S8 |
| DEC-08 | Auto-published generated templates without engineer review? | First-of-pack: human approval mandatory. Minor regenerations from hash-identical manifest: auto-publish allowed, logged | ARC + INT | S2 |
| DEC-09 | Canonical units policy | SI canonical (UCUM codes); conversions declared per signal in manifest; `native` unit mode only by explicit binding choice. Angle/datum conventions (wind direction *from*, pitch sign, reservoir level datum value) are mandatory manifest fields | ARC/INT + MPH | S2/S5 |
| DEC-10 | True-state & fault-truth visibility | Engineer/instructor only. Operator/trainee binding requesting them = hard validation error. Enforced server-side (allowlist projection + topic ACLs), verified by payload inspection — never UI hiding | ARC/FE/OPS (ADR-007) | S2/S6/S7 |
| DEC-11 | Transport/platform tiering: in-process vs stdio vs gRPC; NATS; K3s vs VM/Compose; Parquet segments vs Timescale/QuestDB | One Protobuf schema set for all tiers. MVP: in-process + stdio-Protobuf locally; gRPC bridge mandatory before the second real pack. NATS JetStream only in server profile. Same images/composition-differ-only profiles (Compose demo → K3s server). Columnar segment files + Postgres index (see protocol §5) | OPS + INT | S3/S8 |
| DEC-12 | Scrub-while-live semantics | Detach-to-replay of recorded range while live run continues; persistent DETACHED banner; one-click return-to-live; scrubbing never pauses/commands the simulator. Branching is the explicit divergence mechanism | FE + INT | S7 |
| DEC-13 | Command confirmation classes & emergency-stop semantics; actuator fail-safe states | Significant commands confirm; continuous setpoints debounce-commit; e-stop immediate and unmistakable. Fail-safe (hold/spring/brake) declared per actuator in manifest — training teaches whatever is declared, so SMEs own it | FE + WND/HYD | S5/S7 |
| DEC-14 | 3D scope | 2D SVG schematics + GIS map are the core deliverable (SIM-53A). 3D (SIM-53B) only via gated spike after SIM-62 budgets are met by 53A and a named spatial question 2D cannot answer exists | FE + SPO | S7/S8 |
| DEC-15 | Accessibility target | WCAG 2.2 AA designed-in during Phase 6 (requirements in SIM-46–53 acceptance), SIM-65 remains final audit. SI canonical display; display-unit preference only | FE | SIM-46 start |
| DEC-16 | GPU packs | CPU-only default. GPU opt-in per pack, declared in manifest; non-deterministic kernels classify the pack `NONDETERMINISTIC` in the run manifest | OPS + MPH | S8 |
| DEC-17 | Retention & cost ownership | Raw window + ensemble output caps budgeted per project (GB/sim-hour from DEC-01 arithmetic); golden/reference runs exempt from purge | DAT + SPO | S8 |
| DEC-18 | Offline / air-gapped demo requirement | If required: signed bundled image tarball + mini model registry; affects SIM-67 update story materially | SPO + OPS | Before SIM-67 |
| DEC-19 | “Never slow down” pressure vs determinism | Explicit speed degradation (`CLOCK_LAG` event) is a hard rule; the only alternatives (skip physics steps, drop recording) silently destroy determinism/replay and are prohibited. Needs product sign-off | SPO + INT | S3/S8 |
| DEC-20 | Alarm/KPI honesty labelling | Every safety-flavoured or fidelity-dependent output carries its fidelity class + “simulation/training aid” labelling in every view, export and report; L0/L1 outputs never presented with L2 precision | HYD/WND + FE | S5/S7 |

### Top consolidated risks (register extract)

- **R-Units:** angle/datum/unit conventions are the single highest-probability silent-corruption source; errors pass all type checks. Mitigated by UCUM + declared conversions + conformance/calibration probes (DEC-09).
- **R-Drift:** hand-written manifests lie/drift. Mitigated by generation-from-registry + dry-run calibration + runtime quarantine.
- **R-Leakage:** ground truth leaking via UI/API payloads, picker enumeration, alarm text, or manifests destroys training integrity. Server allowlist + ACLs + payload tests (DEC-10).
- **R-Perf:** O(N²) farm wakes + ms physics + 60× speed factors are mutually incompatible; tiered fidelity (detailed asset + aggregated farm) may be required (DEC-01/02/07).
- **R-FMI:** an FMU that cannot checkpoint (`canGetAndSetFMUstate=false`) silently breaks SIM-23/44 branching — discover at onboarding, not at M5 (DEC-05).
- **R-Clock:** silent time drift under overload destroys replay. Hard rule DEC-19.

---

## 6. How to use the three documents

1. **This file** — run the discussion (roles, lifecycle, sessions, gates, decisions DEC-01–20).
2. **`SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md`** — the technical agreement the discussion must ratify: merged manifest schema, handshake sequence, near-real-time sync/runtime/storage design, worked wind/dam examples, and the full expert Q&A record (§6, organised by the five disciplines).
3. **`CLARIFIED_TASK_AMENDMENTS.md`** — the resulting baseline delta: new tasks (SIM-11A, 31A, 33A, 46A, 48A, 53A, 53B) in full detail, normative amendments per existing SIM task, coverage status for all 72 tasks, revised implementation order and MVP.
