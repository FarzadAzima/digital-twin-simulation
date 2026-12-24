# Clarified Task Amendments — Delta to SIM-01…SIM-72 Baseline

## How to read this document

This is a **supplement to** `SIMULATION_DIGITAL_TWIN_TASKS.md`, not a replacement. The original task text stands; the clauses below are **additional normative requirements** (read “SHALL” as mandatory) that make each task unambiguous and testable, per the expert panel review in `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` and `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md`. §1 defines new tasks in full. §2 gives per-task amendments. §3 is the coverage status of all 72 original tasks. §4 is the revised implementation order/MVP. Decisions referenced as DEC-xx are in the methodology document §5; ADRs as seeded there.

**Global rules applying to every simulator-facing task (SIM-03, 06, 09–20, 22–33, 59–62):**

- **GR-1** No simulator SHALL be onboarded without a Capability Manifest (§3 of protocol doc) that passes validation, calibration, and preview. “Not modelled” is an acceptable declaration; silence is not.
- **GR-2** Every signal/record SHALL carry `(runId, tick:int64, simTimeNs:int64, seq, unit, quality)`; sim time is integer tick×dt, never accumulated float, never wall-clock.
- **GR-3** Rates SHALL be tick-aligned integer decimations of simulator-native rates (or a declared resampler/averaging kernel); anti-aliasing on decimation is mandatory.
- **GR-4** True-state and fault-truth SHALL be role-gated at the server/broker layer (absent, not hidden); operator/trainee subscriptions including them SHALL fail validation.
- **GR-5** Under overload the system SHALL degrade the real-time factor explicitly (`CLOCK_LAG` event) — it SHALL NOT skip physics steps, silently drop events/commands, or let sim time drift from tick count (DEC-19).
- **GR-6** Each run SHALL be one simulator process/container owning all coupled assets (v1, DEC-05), with the negotiated manifest+binding hashes pinned in its run manifest.

---

## 1. New tasks (full descriptions)

### SIM-11A — Simulator discovery, negotiation service and conformance kit *(new; fills the gap between SIM-11 and SIM-31; implements ADR-001)*

**Objective:** Give the twin a single, transport-independent way to interrogate any simulator, agree what will be twinned, and prove conformance before any user run.

**Detailed work:** Implement Layer A (discovery, pre-run) of the two-layer adapter: `describeCapabilities(CapabilityQuery) → Manifest`, `negotiate(SubscriptionProposal) → Binding | CounterProposal`, `onManifestChanged` handling, with the negotiation state machine `DISCOVERED → MANIFEST_RECEIVED → VALIDATED → NEGOTIATING → PROVISIONAL_TEMPLATE → CALIBRATING → BOUND`. Twin-side validation SHALL be field-level (schema, ontology coverage, UCUM unit + conversion presence, role-forbidden signals, expanded-signal×rate budget vs both twin budget and simulator `maxAggregateRateHz`, anti-alias warnings) producing a `ValidationReport`. Negotiation SHALL support per-signal counter-proposals (rate caps, unavailable signals, decimation via integer divisor or declared averaging kernel), unit modes (`canonical`|`native`), and produce a `BindingContract` with `bindingId = hash(manifestHash + plan)`. Ship a **conformance kit** every pack must pass: manifest-schema validation, handshake, signal round-trip, command round-trip (incl. rejection cases), snapshot/restore equivalence, deterministic seeded rerun, drift injection mode. The SIM-25 mock SHALL be the reference implementation of both layers.

**Deliverables:** Discovery/negotiation service, manifest schema validator, conformance-kit test suite, mock reference implementation.

**Acceptance criteria:** An unfamiliar mock-with-intentional-defects simulator is rejected or quarantined with field-level errors for each of: unit without conversion, true-state in operator subscription, rate over budget, unsupported capability invoked, manifest drift at runtime. A conforming simulator reaches `BOUND` with no manual wiring code.

**Depends on:** SIM-09 (as amended), SIM-15 (as amended). **Complexity:** L (6–10 days).

---

### SIM-31A — Manifest ingestion, registry and template auto-generation *(new; extends SIM-31)*

**Objective:** Turn a published manifest into a reviewed twin template without hand-authoring signal lists.

**Detailed work:** Registry SHALL ingest simulator packs by immutable `manifestHash`: store manifest, validate (SIM-11A), generate a **draft** template (SIM-09 as amended: `sourceManifestHash`, per-signal declared-vs-negotiated rate, unit mode, mapping status `mapped|extension|unmapped`), run the role-projection preview checks, then route to approval. First-of-pack templates SHALL require domain-engineer approval; minor regenerations from a hash-identical manifest MAY auto-publish under logged policy (DEC-08). Instantiation SHALL validate expansion against manifest cardinalities/limits (count × rate × bytes vs budget). Archived manifests SHALL be retained for old-run interpretation. The registry record SHALL also carry the DevOps model-registry fields: image digest, determinism class, licence, resource profile, signature/SBOM, status (`dev|validated|released|yanked`); GC of digests SHALL consult run manifests.

**Deliverables:** Manifest ingestion pipeline, template auto-generator, approval workflow, model-registry record.

**Acceptance criteria:** Publishing a conforming manifest produces a correct draft template for both wind and dam packs with zero hand-typed signal entries; an unapproved first-of-pack template cannot be instantiated; a yanked digest referenced by an existing run remains pullable.

**Depends on:** SIM-11A, SIM-31. **Complexity:** L (6–9 days).

---

### SIM-33A — Calibration probe harness *(new; the proof step of the handshake)*

**Objective:** Prove, per simulator + binding, that the manifest is true in practice before go-live — the defence against lying/drifting manifests.

**Detailed work:** Implement a paused probe runner: initialise with scenario seed, step a bounded K ticks, measure actual-vs-declared rates/ranges/units/quantisation; zero-input hold; step response on a declared-safe test actuator; conservation soak (mass/energy residuals vs declared tolerance); snapshot→step→restore→step equivalence; dry command round-trip (apply then roll back via checkpoint). Output a `CalibrationReport` (per-signal pass/warn/fail, measured values, probe scenario/seed). Support a drift-injection mode in the mock (manifest deliberately wrong on one field) for testing. Calibration SHALL also validate tick-alignment/decimation phase and snapshot portability across re-negotiated rate plans.

**Deliverables:** Probe harness, probe-scenario definitions (wind + dam), CalibrationReport format.

**Acceptance criteria:** The drift-injected mock fails calibration on exactly the lied-about field and is refused/quarantined at binding; a conforming simulator passes including snapshot/restore equivalence; calibration duration and failure rate are emitted as metrics (SIM-68).

**Depends on:** SIM-11A, SIM-23. **Complexity:** M (4–7 days).

---

### SIM-46A — Simulator onboarding wizard: manifest inspection, mapping and preview *(new; Frontend; blocks go-live for SIM-48)*

**Objective:** Give engineers a safe, visible path from “new simulator” to “approved twin binding,” with no silent coercion anywhere.

**Detailed work:** Five-step wizard: (1) **Discover & validate** — load manifest (file/endpoint), verify adapter/schema version + checksum, diff vs target template version, field-level incompatibility errors; (2) **Inspect** — searchable component/signal/actuator/capability tree (unit, range, nominal rate, SIM-10 class, quality, interpolation hint, ACK/travel support), with sanity flags (unit anomalies, rate ≫ template expectation → aliasing warning); (3) **Map** — auto-proposed mapping by signal ID/unit/component path, user confirms/remaps; conflicts and unmapped-required block progress; unmapped-optional warn with stated consequence (“vibration RMS will show NO_DATA”); **units SHALL never be silently coerced**; (4) **Preview** — isolated sandbox/preview run (no commands unless explicitly confirmed): live samples + sparklines at declared rates, measured-vs-declared rate, forced dropout showing stale/gap rendering, and role-projection previews (operator/trainee/engineer) proving what will/will not be exposed; (5) **Commit** — mapping saved as versioned artifact bound to template+adapter versions, rollback to previous mapping, audit entry, go-live checklist of unresolved warnings.

**Deliverables:** Onboarding wizard UI + APIs, mapping artifact store, preview-run support.

**Acceptance criteria:** A simulator cannot enter the registry with an incomplete required mapping; preview demonstrably renders gaps/stale and all role projections before activation; a unit mismatch (m vs mm) blocks commit with an explicit conversion decision.

**Depends on:** SIM-11, SIM-31, SIM-39. **Complexity:** L (6–9 days).

---

### SIM-48A — Fleet overview for 50+ assets *(new; Frontend; depends on SIM-30 farm/cascade physics)*

**Objective:** Make large simulated fleets operable without subscribing the browser to the cartesian product of assets × signals.

**Detailed work:** Virtualised asset table/tree (windowed rendering), GIS/cluster entry point, worst-offender (status/alarm-sorted) list, server-computed rollups (per-asset status, farm aggregate KPIs), search/filter by status/alarm. Subscription profiles enforced **server-side** (SIM-33): overview = aggregates + per-asset rollup @1 Hz + immediate alarm/quality exceptions; asset detail (selected) full curated set @5–10 Hz; engineer deep-dive (selected, time-boxed) up to negotiated max; compare ≤4 assets @5 Hz. Drill-in subscribes; leaving drill-in unsubscribes. Sparklines come from server-decimated series.

**Deliverables:** Fleet overview surface, rollup APIs, subscription-profile enforcement hooks.

**Acceptance criteria:** 50-turbine overview sustains the §5.4 budgets (protocol doc) on reference hardware — 1 Hz aggregates + immediate exceptions, frame budget met — with one asset detail open; measured subscription stays within the active profile.

**Depends on:** SIM-30, SIM-33, SIM-46. **Complexity:** L (6–9 days).

---

### SIM-53A — 2D schematics and GIS map (core spatial deliverable) *(split from SIM-53)*

**Objective:** Provide the operator-grade spatial views as the core deliverable, fully functional without 3D.

**Detailed work:** 2D SVG process schematics per pack (turbine single-line/mimic with pitch/brake/power state; dam cross-section with reservoir level vs crest, gate travel, discharge) — static topology, dynamics via transform/opacity only, printable and screen-reader describable. GIS fleet map (clustered symbols, state icon/colour from twin at cursor time; flood-extent layer for dam scenarios where modelled). Every spatial object binds by `componentId` to the *same* twin store and `TimelineController` cursor as all other views; selection opens the identical component detail/alarm panel. Data commits ≤10 Hz, dirty-only redraw; rotation/water animation is symbolic, slowed, and paused under reduced-motion.

**Deliverables:** Schematic + GIS views for wind and dam packs, component-binding contract.

**Acceptance criteria:** Spatial state matches twin state at cursor T in live, paused, replay and detached modes; disabling models/WebGL loses no function; 50-turbine map meets SIM-62 frame budgets.

**Depends on:** SIM-35, SIM-52. **Complexity:** M–L (5–8 days).

---

### SIM-53B — Optional 3D viewer (gated spike) *(split from SIM-53)*

**Objective:** Add 3D only where a named spatial question cannot be answered in 2D/GIS, and only after budgets are proven.

**Entry criteria (all required):** SIM-53A budgets met on reference hardware (SIM-62); a written spatial question (e.g. reservoir rise against dam crest, cascade arrangement) that 2D cannot answer; lazy-loaded chunk with LOD and `InstancedMesh` for repeated assets (per-rotor matrix updates throttled, pixel ratio capped); rendering paused offscreen/hidden; objects bind by `componentId` to the same store/cursor — 3D SHALL NOT maintain its own state or clock.

**Deliverables:** Spike report, then viewer if the gate passes.

**Acceptance criteria:** Gate checklist signed before build; if built, identical state/cursor behaviour and full SIM-53A fallback on WebGL failure.

**Depends on:** SIM-53A, SIM-62. **Complexity:** Spike S (2–3 days) + L if approved.

---

## 2. Amendments to existing tasks (normative additions)

### Phase 0–1 — Scope, model, architecture

- **SIM-01:** SHALL restate prohibited claims with every use case (no real SCADA/PLC, no control of physical kit, no safety certification); each use case SHALL name actor, decision supported, fidelity needed, max acceptable run time.
- **SIM-02:** Boundary matrix SHALL classify every subsystem as physical | signal-only | metadata | excluded, for wind (rotor→grid?) and dam (reservoir→downstream?) explicitly.
- **SIM-03:** Fidelity matrix SHALL be keyed **per signal** as well as per component: {fidelity class, twin rate budget (DEC-07), accuracy vs reference, `minRateForFidelity`}; extrapolation policy per empirical curve declared.
- **SIM-04:** Role matrix SHALL add per-signal-class entitlements (true-state/fault-truth visibility) and per-command confirmation classes (DEC-10/13).
- **SIM-05:** Reference scenarios SHALL have quantified pass/fail outcomes (expected signals, alarm times, KPI values) usable as golden tests.
- **SIM-06:** Assumptions register SHALL quantify validity envelopes and conservation tolerances; invalid-region flag semantics defined; angle/datum/unit conventions normative (DEC-09).
- **SIM-07:** Architecture SHALL record DEC-05 (one simulator per run owns coupling), the three deployment profiles, recorder-sidecar placement, and the three transport tiers (protocol §5.2).
- **SIM-08:** Ontology SHALL gain a normative manifest-mapping section: every signal pattern declares `quantityKind/ontologyClass`; extension-term approval workflow (pack proposes, domain engineer approves).
- **SIM-09:** **Split in two.** (a) *Capability Manifest schema* — validation, hashing, versioning, deprecation (protocol §3). (b) *Twin template* becomes **derived**: adds `sourceManifestHash`, declared-vs-negotiated rate, unit mode, mapping status. Template validation SHALL include manifest-conformance checks (unit/range/rate/causality mismatches rejected or waived explicitly).
- **SIM-10:** Classification enum SHALL be the manifest's mandatory field, extended with `environment` + per-signal `visibilityByRole` + frontend hints (nominal rate, gap tolerance, interpolation class). Conformance test: every live signal's class matches its manifest entry.
- **SIM-11:** **Two-layer adapter** (Layer A discovery per SIM-11A; Layer B bound-run ops gated by manifest capability flags — unsupported = declared, never surprise exceptions). Transport tiers per DEC-11 with identical Protobuf schemas; mock implements both layers + conformance kit.
- **SIM-12:** SHALL codify: `(tick, simTimeNs:int64)` sole time authority (wall-clock/NTP health-only, stated explicitly); tick-aligned integer decimation + anti-alias rule; declared rate table {physics, sensor, twin, KPI}; command boundary specified to substep; speed factor negotiated+recorded; `HELD_PAUSED ≠ STALE`; degradation-with-event, never step-skipping (GR-5).
- **SIM-13:** Manifest SHALL declare RNG algorithm + named streams; binding records streams consumed; snapshot header includes RNG stream-set hash; branch/ensemble stream-forking rule (identical inputs ⇒ identical futures; no fake-independent noise); reproducibility class declared (bit vs tolerance, cross-machine caveats).
- **SIM-14:** Run manifest SHALL gain `manifestHash, bindingId/bindingHash, negotiatedPlan (per-signal rate/unitMode), validationReportRef, calibrationReportRef`, and SHALL be persisted *before* simulator start. Adopt three-tier storage (protocol §5.5); every record carries GR-2 fields.
- **SIM-15:** SHALL add the negotiation message catalogue + error taxonomy (protocol §4), Protobuf schema registry with CI compat checks, `bindingId` on every telemetry envelope, per-consumer drop/coalesce policies and queue bounds (protocol §5.3), ground-truth topic ACLs.
- **SIM-16:** Lifecycle SHALL insert `NEGOTIATING, CALIBRATING, UNKNOWN, RECOVERING` and require `BOUND`+calibration for `READY`; launch unit = one container/process per run with manifest-derived resource limits, admission/quota check, no-progress watchdog (hung vs slow vs crashed), log capture caps, deterministic env pinning, headless CI mode. Renegotiation only via `PAUSED`.

### Phase 2–3 — Simulation engine and domain packs

- **SIM-17:** SHALL add: stiffness assessment, published `dt_stability`/`dt_accuracy`, algebraic-loop registry (tol/max-iterations or declared delay), event localisation + within-tick ordering incl. physics events, invalid-state behaviour per component, convergence-order testability (halve-dt error ratio) for SIM-59.
- **SIM-18:** Each generic component SHALL declare: equations, timescales, conserved quantities + tolerances, complete snapshot state list (signed against manifest inventory), coupling directions/carriers. Reuse across packs only if timescale-agnostic.
- **SIM-19:** Sensor definitions SHALL add effective bandwidth + anti-alias filter, coloured-noise option, independent RNG stream, and SHALL become the *source* of manifest signal entries (manifest generated from registries — no hand-maintained duplicates).
- **SIM-20:** SHALL add interlock-priority table (simulator vs local controllers vs twin commands), applied-value readback, fail-safe state per actuator (DEC-13), and manifest-form command descriptors (rate/travel/dead-time/stiction) as the source for SIM-34 pre-validation.
- **SIM-21:** Boundary ownership SHALL be declared per input (simulator|scenario|twin); spectral/coherence models declared; realised boundary series archived for replay when generator is separately versioned.
- **SIM-22:** Faults SHALL be physically parameterised (parameter modified + severity→physical mapping + onset/ramp/recovery + propagation + signature signals + detectability), with `groundTruthVisibility` in manifest form; injection API checks role vs visibility.
- **SIM-23:** Snapshot SHALL carry `buildHash, snapshotFormatVersion, bindingId (informational)`; completeness checklist signed vs manifest; compat matrix (same-build restore; cross-rate-plan restore reproduces identical physics; illegal post-restore parameter mutations refused); corrupt/incompatible ⇒ specific refusal.
- **SIM-24:** Event ordering SHALL extend to physics discontinuity events within a tick.
- **SIM-25:** Mock pack re-scoped as **reference manifest + conformance implementation**: full manifest, negotiation, calibration probe, drift-injection test mode. This is the M1 deliverable de-risking all packs.
- **SIM-26:** SHALL specify Cp/Ct map source + extrapolation policy, density/yaw/shear corrections, drivetrain mass model, pitch controller + overspeed logic, cut-in/out hysteresis, wake model class (links SIM-30), and publish its manifest + pass SIM-33A calibration.
- **SIM-27:** Wind faults SHALL be physically parameterised with detectability statements (feeds SIM-61); KPI inputs SHALL respect sensor bandwidth/quality.
- **SIM-28:** SHALL specify V(h) monotonicity, discharge relations + Cd ranges, head datum (value declared), rigid-vs-elastic penstock decision, routing method + delay, and **limiter accounting in mass balance** (published residual, closure tolerance).
- **SIM-29:** Dam safety-flavoured outputs SHALL carry fidelity class + “training aid” labelling everywhere (DEC-20); faults physically parameterised as SIM-27.
- **SIM-30:** SHALL declare master-coupling (sequencing, transport delays for wake advection/cascade routing, shared-boundary ownership), pattern-expansion + aggregate-budget negotiation at target scale, and manifest `sync_domain: single` (v1).

### Phase 4 — Twin core

- **SIM-31:** Registry SHALL gain manifest ingestion per SIM-31A (hash-addressed manifests, draft-template generation, approval, archived manifests, model-registry fields + GC-consults-manifests rule).
- **SIM-32:** Staleness SHALL be computed from *binding* rates (`staleAfter` per signal); add `HELD_PAUSED` and manifest-drift quarantine states; snapshot reconciliation SHALL verify checksum/`asOfSeq`, not merely overwrite.
- **SIM-33:** Rewritten as **negotiation executor**: applies binding decimation/unit-conversion/snapshot plan, credit-window backpressure + priority shedding, actual-vs-negotiated rate/lag measurement, renegotiation triggers. Acceptance SHALL add: aggregate throughput ≤ negotiated budget at farm scale; injected drift quarantined; overload degrades speed factor explicitly and recorded.
- **SIM-34:** Commands SHALL be valid only if in the binding's command subset; pre-validation SHALL use manifest ranges/interlocks/units before tick-boundary queueing; lifecycle enum + reject-reason catalogue published as UI contract; ACK-before-setpoint-display rule.
- **SIM-35:** Runtime topology change SHALL occur only via declared events; graph versioned per template/run.
- **SIM-36:** History keys SHALL gain `bindingId`; charts annotate negotiated decimation; queries SHALL support viewport windows `[T0,T1] × maxPoints/bucket × aggregation` with gap/quality metadata and min-max-preserving decimation; raw-window retention per DEC-17.
- **SIM-37:** KPI inputs SHALL respect signal bandwidth/quality (no unfiltered differentiation of slow sensors); cumulative KPIs SHALL come from simulator cumulative states, not twin re-integration; formula version pinned per run, replay may recompute with newer version labelled as such.
- **SIM-38:** Alarm/diagnostic text SHALL NOT name injected faults (inference + confidence + evidence links only); ground-truth access gated by role at API level; diagnostic evidence click-through sets global cursor (with SIM-50).

### Phase 5 — Scenarios, replay, experiments

- **SIM-39:** Scenario MAY declare requested signal subset/rates/fidelity class; validation SHALL run negotiation steps 3–5 pre-run, field-level errors, never silent substitution; no credentials/absolute paths; **scenarios are data, never code** (no expression evaluation).
- **SIM-40:** Builder SHALL reuse SIM-46A role-projection preview and manifest-aware validation (dock with SIM-31A/46A versions).
- **SIM-41:** Playback replay SHALL use the recorded binding verbatim; re-simulation SHALL go through fresh negotiation+calibration (manifest may have changed — that is the point); tolerance class tied to solver determinism class; realised boundary series archived.
- **SIM-42:** Lineage SHALL include `manifestHash/bindingId` per run/branch; seeded-branch divergence SHALL mark first-divergence time; seed-mismatch comparisons SHALL warn.
- **SIM-43:** SHALL add immutable batch manifest, idempotent `(batch_id, member_index)`, seed derivation `hash(master_seed, member_index)`, quotas/priority/cost-estimate admission, retry policy (infra ≤1, physics never), SIGTERM-drain cancellation, partial-ensemble statistics labelling.
- **SIM-44:** Comparison SHALL surface seed-mismatch warning and fidelity-class caveats; identical-input branches from one checkpoint SHALL be identical (acceptance retained).
- **SIM-45:** Instructor injection SHALL use a private topic; trainees observe effects only; debrief ground-truth release is an explicit separate step/session — never a mid-run toggle; API-level leakage tests mandatory.

### Phase 6 — Applications

- **SIM-46:** SHALL implement the *RunWorkspace session* (one runId + entitlements + TimelineController mode; compare = two sessions; no global singleton clock/connection/cursor — architectural constraint), persistent mode banner + sim clock + lag/resync header in every live view, deep links with re-authorisation on open.
- **SIM-47:** **Rewrite:** server-side allowlist projection per signal-class × role × run (fields absent, not hidden/disabled), per-session entitlements rechecked on every command/fault/export (UI and API/SDK), payload-inspection leak tests (picker/search/timeline/diagnostic text/manifests/errors/acks/exports/deep-links). UI hiding alone SHALL fail acceptance.
- **SIM-48:** SHALL add curated SVG mimic (transform-only dynamics), quality/staleness-to-pixel rules, full command-lifecycle widgets (intent/ACKed/feedback distinct; tick-boundary apply preview; rejection restores ACKed state with reason; queued-while-paused visibility; keyboard-complete operation). No command capability in replay sessions (UI absent + API reject).
- **SIM-49:** Canvas trend engine per protocol §5.4 (sim-time axis, per-series rates, server min-max decimation, gap breaks, global-cursor values table with exact-vs-interpolated flag, manifest-driven axes/units, role-filtered picker, true-vs-observed only under negotiated debug subscription with banner + session logging).
- **SIM-50:** Every inference SHALL click through to cursor+signal+asset evidence; symptom vs inference (confidence+evidence) vs ground truth visually/structurally distinct per role; trainee payload test mandatory.
- **SIM-51:** Low-frequency (≤1 Hz/on-demand) data policy; “SIMULATION ONLY” + scenario/seed/model-version caveats on every card/chart/export/print; ensemble-vs-single-run distinction; no live-ticking values in print.
- **SIM-52:** Single TimelineController incl. DETACHED mode (DEC-12), role-filtered event index, keyboard transport, compare cursors (linked/independent + divergence marker + seed warning). Scrubbing SHALL never pause or command the live simulator.
- **SIM-53:** Split into SIM-53A (core 2D/GIS) and SIM-53B (gated 3D) per §1 above.
- **SIM-54:** Predictions SHALL state horizon/window/model-version/uncertainty, be scored vs actual simulated outcomes on replay, and carry fidelity-class caveats (ML on L1 physics learns limiter artefacts — label it).
- **SIM-55:** Optimiser SHALL report infeasible candidates with reasons — never silently clamp into apparently-valid results; clamping by the simulator shown as clamped+reason in UI (with SIM-48/34).
- **SIM-56:** Datasets SHALL be split by run/scenario (no leakage), labelled with fault truth per authorisation, fidelity class per signal, manifest/binding provenance, and data-quality report.
- **SIM-57:** Reports SHALL include manifest/binding hashes, scenario/seed/model versions, and simulation-only labelling; regeneration from stored data SHALL reproduce KPIs/events exactly.
- **SIM-58:** External APIs SHALL be role-scoped, SHALL NOT bypass negotiation authorisation (no raw-API true-state subscription for trainees), and SHALL NOT write history directly — results recorded as runs/artifacts.

### Phase 8 — V&V, deployment, operations

- **SIM-59:** SHALL add convergence-order tests (halve dt ⇒ error ratio), conservation soak tests vs declared tolerances, algebraic-loop convergence tests, golden trajectories **per fidelity class**; golden updates require model-change record enforced by harness.
- **SIM-60:** SHALL add the negotiation test suite: compat-matrix cases (major/minor), unit-mismatch rejection, budget-exceeded counter-proposal, role-forbidden signal rejection, calibration drift detection, mid-run manifest-change deferral — plus existing determinism/replay/sync tests run against **both** transports (stdio/in-process and gRPC container).
- **SIM-61:** Sensor/fault tests SHALL check statistical specs (noise σ, drift) and per-fault detection-delay/false-alarm targets from manifest detectability statements.
- **SIM-62:** SHALL replace generic benchmarking with a quantified SLO table (DEC-01 inputs): reference hardware + browser matrix; per-archetype tick p95 vs dt budget, sustained/max real-time factor, telemetry msg/s + MB/s at recorder, UI latency/frame budgets (protocol §5.4), snapshot duration/size, cold start, ensemble throughput, GB/sim-hour per sampling class; benchmarks run **through negotiated plans**; oversubscription proves explicit degradation with zero skipped steps; ≥4 h headless soak (leaks, recorder lag). Deliverable: sizing table per profile feeding SIM-67.
- **SIM-63:** SHALL become an enumerated fault-injection matrix with expected user-visible state + RPO/RTO per failure: simulator crash/hang/OOM/invalid-state, shim death, recorder disk-full/spool lag, Postgres/JetStream/object-store outage, twin restart mid-run, browser disconnect/reconnect, node/pod loss, corrupt/truncated/incompatible snapshots, duplicate/out-of-order/delayed messages, manifest drift, stale-manifest fallback, negotiation timeout. Chaos tooling (kill -9, partition, disk-fill). No case SHALL present stale data as `GOOD`.
- **SIM-64:** SME sign-off SHALL cover the *manifest envelope + calibration/probe results + published known-deviations*, not equations alone; deviations SHALL be surfaced in UI/report caveats (SIM-51/57).
- **SIM-65:** Accessibility **requirements** move into SIM-46–53 acceptance now (DEC-15); SIM-65 remains final audit (keyboard-only role tasks, screen-reader alarm/mode announcements, reduced-motion, 200% zoom).
- **SIM-66:** SHALL add the untrusted-pack baseline (protocol §5.5), “scenarios are data, never code” constraint (feeds SIM-39), signature/SBOM admission, and negotiation-API authorisation tests.
- **SIM-67:** SHALL specify the three profiles as a table (components, datastores, auth posture, offline capability, min resources from SIM-62); images by **digest** only; single externalised config schema validated at startup; health/readiness + documented startup order/shutdown drain (checkpoint-on-SIGTERM); bundled offline tarball + mini registry + examples for demo (DEC-18); tested joint DB+object-store backup/restore (segment-index checksums detect partial restore); upgrade/rollback rehearsal preserving archived runs.
- **SIM-68:** SHALL add the normative catalogue: log schema + simulator-output caps, cardinality-safe metric list (protocol §5.5), lifecycle/command tracing rules, hung-vs-slow-vs-crashed alerts/watchdog, per-run dashboard variables, negotiation metrics (actual-vs-negotiated rate error, counter-proposal rate, calibration duration/failures, shed counts per priority class).
- **SIM-69:** Versioning SHALL be the four-axis matrix (protocol §2/§4 compat rules) with published compat matrix artifact; release checklist includes manifest-diff review per pack; GC rule per SIM-31A.
- **SIM-70:** Retention SHALL be expressed per sampling class with GB/sim-hour budgets per archetype (DEC-17); archive package SHALL include manifest+binding+scenario+seed+versions (self-describing run package).
- **SIM-71:** Documentation SHALL add manifest-authoring, onboarding-wizard, calibration-troubleshooting, and role-projection guides; worked wind+dam negotiation examples.
- **SIM-72:** Pilot script SHALL include, for both domains: onboarding a simulator via manifest → validation → negotiation → calibration → preview → go-live; live run with fault + command loop; pause/checkpoint/branch/compare; replay; role/leakage checks (trainee payload inspection); report regeneration. Pass/fail per step, no manual DB intervention.

---

## 3. Coverage status for all 72 original tasks

`A` = amended in §2 · `N` = new task defined in §1 · `•` = clarified only via global rules GR-1…GR-6 / DEC register (no bespoke clause needed).

| SIM | Status | SIM | Status | SIM | Status |
|---|---|---|---|---|---|
| 01 | A | 25 | A (+ref impl) | 49 | A |
| 02 | A | 26 | A | 50 | A |
| 03 | A | 27 | A | 51 | A |
| 04 | A | 28 | A | 52 | A (TimelineController) |
| 05 | A | 29 | A | 53 | N → 53A/53B |
| 06 | A | 30 | A | 54 | A |
| 07 | A | 31 | A (+31A) | 55 | A |
| 08 | A | 32 | A | 56 | A |
| 09 | A (split) | 33 | A (+33A) | 57 | A |
| 10 | A | 34 | A | 58 | A |
| 11 | A (+11A) | 35 | A | 59 | A |
| 12 | A | 36 | A | 60 | A |
| 13 | A | 37 | A | 61 | A |
| 14 | A | 38 | A | 62 | A |
| 15 | A | 39 | A | 63 | A |
| 16 | A | 40 | A | 64 | A |
| 17 | A | 41 | A | 65 | A |
| 18 | A | 42 | A | 66 | A |
| 19 | A | 43 | A | 67 | A |
| 20 | A | 44 | A | 68 | A |
| 21 | A | 45 | A | 69 | A |
| 22 | A | 46 | A (+46A) | 70 | A |
| 23 | A | 47 | A (rewrite) | 71 | A |
| 24 | A | 48 | A (+48A) | 72 | A |

New tasks: **SIM-11A** discovery/negotiation + conformance kit · **SIM-31A** manifest ingestion + template auto-generation · **SIM-33A** calibration probe harness · **SIM-46A** onboarding wizard · **SIM-48A** fleet overview · **SIM-53A** 2D/GIS core · **SIM-53B** gated 3D spike.

Every amended task SHALL pass gates G1–G7 (methodology doc §4) before baseline freeze; requirements from these amendments SHALL be numbered `SIM-xx-Rnn` in the v1.0 baseline with Q/ADR/test traceability.

---

## 4. Revised implementation order and MVP

The panel's changes reorder the *front* of the programme: the manifest/negotiation/calibration contract against the mock simulator comes before real physics packs, and the cursor/projection contracts come before console views. Everything else keeps the original order.

1. **SIM-01→06 gates:** purpose, boundaries, DEC-01/02/05/09 decisions (S0–S1).
2. **Contract core:** SIM-08/09/10/15 schemas + **SIM-11A + SIM-25 (mock as reference manifest/conformance implementation) + SIM-31A draft generation + SIM-33A calibration probes** — spike SP-1 proves a simulator can be interrogated, negotiated, calibrated and bound with zero hand-wiring. (S2)
3. **Time/data:** SIM-12/13/14 as amended (integer-tick authority, RNG streams, run manifest with hashes, three-tier storage design) — spikes SP-2/SP-3. (S3)
4. **Runtime:** SIM-16–24 as amended (container-per-run supervisor, sensors/actuators/faults as manifest sources, snapshot completeness). (S4)
5. **Domain packs:** SIM-26–30, each publishing its manifest and passing calibration before any UI is built against it. (S5)
6. **History/scenarios:** SIM-36–45 as amended. (S6)
7. **Applications:** **SIM-46 + SIM-47 (server projection) + SIM-52 (TimelineController) contracts first**, then SIM-46A onboarding, SIM-48/48A, SIM-49, SIM-50, SIM-51, SIM-53A. (S7)
8. **Hardening:** SIM-59–72 as amended, with SIM-62 budgets measured through negotiated plans on named reference hardware. (S8–S9 freeze)

**Revised MVP (smallest credible first release):** generic registry + manifest schema; mock simulator implementing the full handshake (negotiate → calibrate → bind → live sync → command loop); deterministic integer-tick clock with pause/speed; observed-vs-true separation with role-gated bindings; recording + playback replay; checkpoint branching; basic alarms/KPIs; operator + engineer views behind server-side projection with single TimelineController; ONE domain pack (wind *or* dam at L1/L2) onboarding end-to-end with zero per-signal hand-wiring; seeded reproducibility + calibration-drift tests in CI. The second domain pack (SIM-53A GIS/schematics, gRPC bridge hardening, NATS tier) follows immediately after — proving the extensibility claim is the MVP's real acceptance test.
