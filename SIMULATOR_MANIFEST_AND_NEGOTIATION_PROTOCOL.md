# Simulator Manifest & Negotiation Protocol — Merged Expert Design

## 1. Verdict on the original idea

The user proposal — *the dynamic twin asks what is going to be twinned, what the simulator needs, at what scale; the simulator replies* — is adopted in formalised form. Free-form questions/answers are **not** a safe integration mechanism. The mechanism is:

> **Capability Advertisement + Subscription Negotiation + Calibration + Binding Contract**

The simulator advertises a structured, versioned, content-hashed **Capability Manifest**; the twin validates it and *proposes* a subscription (which signals, at which rates, in which units, under which budgets); the simulator accepts or counters per signal; the twin derives a draft template; a paused **calibration probe** proves the manifest true in practice; a **Binding Contract** (immutable while RUNNING) then governs live near-real-time sync. “What will be twinned” is therefore a *query answered by a proposal/counter-proposal*, not a one-shot reply — because a manifest describes capability, a scenario selects a subset, and negotiation agrees the rates/units/limits within budget.

### 1.1 The three artifacts (the main design trap is conflating them)

| Artifact | Lifetime | Owner | Purpose |
|---|---|---|---|
| **Simulator Capability Manifest** | Per simulator build/pack, immutable, `sha256(canonical JSON)` = `manifestHash` | Simulator (generated from its registries) | “This is what I am and what I *can* do” — static advertisement |
| **Twin Template** (SIM-09/31) | Versioned, published, reusable | Twin/domain engineer | “This is the twin-side shape for this asset type” — derived from manifest + ontology mapping, engineer-approved |
| **Binding Contract** (per run) | Per *run*, immutable once RUNNING; renegotiation only at PAUSED | Both parties | “For *this* run: these signals at these rates/units, these commands, this clock, these buffers” — hashed into run provenance (SIM-14) |

### 1.2 Onboarding flow (enforced for every simulator)

```text
Twin (registry/negotiator)                Simulator adapter
 1 CapabilityQuery ─────────────────────►  {pack archetype?, ontology versions,
                                            fidelity class (SIM-03), purpose,
                                            budgets: maxAggregateRate / bandwidth,
                                            required signal classes, checkpointRequired,
                                            transports[], canonicalUnits[]}
 2 ◄── ManifestAdvertisement              full manifest (§3) or registry ref+hash
 3 Validation (twin-side, field-level)    schema, ontology coverage, unit sanity,
    → ValidationReport                     required signals, limits vs budget,
                                            anti-alias warnings, role-forbidden checks
 4 SubscriptionProposal ────────────────►  selected signals, per-signal rate
                                            (integer decimation of native rate),
                                            unit mode, snapshot interval,
                                            command subset, buffer/backpressure policy
 5a ◄── CounterProposal  |  5b Accept     per-signal caps / unavailable signals
 6 Template auto-generation (draft)       twin-side; engineer review/publish (SIM-31)
 7 Calibration probe (paused) ◄────────►  init(seed), step K ticks, measure actual
                                            rates/ranges/units; zero-hold, step response,
                                            conservation soak, snapshot→restore
                                            equivalence, dry command round-trip
 8 BindingContract (both hashes)          bindingId = hash(manifestHash + plan)
 9 LIVE SYNC (§5)                         deltas + verified snapshots, commands/acks
10 Renegotiation (PAUSED only)            on ManifestChanged / overload / param change
```

Rules: negotiation state machine `DISCOVERED → MANIFEST_RECEIVED → VALIDATED → NEGOTIATING → PROVISIONAL_TEMPLATE → CALIBRATING → BOUND → RUNNING → (RENEGOTIATING → BOUND) → SUPERSEDED | FAILED`, inserted into SIM-16 between `CONFIGURED` and `READY`; reaching `READY` requires `BOUND` + passing calibration. A RUNNING binding is immutable; a simulator may push a *new* manifest on reconnect/version change — **never silently mid-run** (applies to the next run). Mismatch at any pre-live step = reject/quarantine with field-level errors, or explicit waiver — never silent coercion.

---

## 2. What “scale” must answer (all three meanings)

1. **Quantity scale** — per signal: UCUM unit, native unit + declared conversion, range, resolution/quantisation. Unit mismatch without a declared conversion = hard validation error.
2. **Rate scale** — per signal: simulator-native production rate anchored to tick (the ceiling; negotiation can only decimate by integer factors or use a declared resampler/averaging kernel), negotiated publish rate, pipeline delay in ticks, `staleAfter`.
3. **Fleet scale** — topology patterns × cardinalities × max instances × aggregate bandwidth ceiling (`Σ instances × signals × rate × bytes ≤ budget` and `≤ simulator ceiling`), checked arithmetically at negotiation step 4.

---

## 3. Consolidated Capability Manifest schema

Merged from all five experts. Integration owns the skeleton; Multiphysics adds `physicsModel`/`numerics`; DevOps adds deployment fields (`imageDigest`, resources, licence, determinism class); Frontend consumes per-signal display/quality hints.

```jsonc
{
  "manifestSchemaVersion": "1.0.0",
  "protocol": { "adapterApi": "2.1.0", "discoveryApi": "1.0.0" },
  "simulator": { /* §3.1 identity */ },
  "physicsModel": { /* §3.2 per-component equations, omissions, envelope, coupling */ },
  "numerics": { /* §3.3 solver, dt limits, algebraic loops, events, conservation */ },
  "timeModel": { /* tick, multi-rate table, speed factors */ },
  "determinism": { /* RNG algorithm + named streams, reproducibility class */ },
  "topology": { /* §3.4 node patterns, typed edges, scale-out rules */ },
  "signals": [ /* §3.5 signal catalogue — the heart */ ],
  "commands": [ /* §3.6 actuators: ranges, dynamics, interlocks, ack semantics */ ],
  "parameters": [ /* §3.7 mutability: preRunOnly|livePaused|liveRunning */ ],
  "environmentInputs": [ /* §3.7 boundary ownership: simulator|scenario|twin supplies */ ],
  "faults": [ /* §3.8 physically parameterised faults; signatures only, never truth */ ],
  "checkpoint": { /* §3.9 snapshot support/format/completeness/compat */ },
  "limits": { /* §3.10 maxInstances, maxAggregateRateHz, CPU/mem/GPU, licence */ },
  "capabilities": { /* §3.10 feature flags; unsupported = declared, never crash */ },
  "extensions": { "x-<vendor>": "..." }  // namespaced, ignorable
}
```

### 3.1 Identity / version (four independent version axes — do not collapse)

`simulatorId`, `packId` (e.g. `wind-turbine`, `dam-hydro`), `simulatorVersion` (semver), `buildHash`/`imageDigest` (exact build; snapshot restore requires same build), `manifestSchemaVersion`, `adapterProtocolVersion`, `ontologyVersion` (SIM-08), `unitSystem`, `supportedManifestSchemaVersions[]`, `author`, `licence` (`none|file|server|dongle`), `fidelityLevels[]` per subsystem (SIM-03 L0–L3), `manifestHash` (mandatory), `signature?` (recommended for third-party packs).

### 3.2 Physics model (Multiphysics)

Per component: governing form (ODE/DAE/discrete-event), lumped vs spatially discretised (segment counts), retained vs discarded modes with cut-off frequencies, **explicit omission list**, empirical-curve provenance (source, interpolation method, grid resolution, extrapolation policy = clamp-with-warning | fail — never silent), **validity/operating envelope** with edge behaviour, modelled nonlinearities/discontinuities/hysteresis (each is a declared solver event), coupling graph (direction + physical carrier), and conserved quantities with closure tolerances. Examples the declaration must resolve: wind rigid vs 2-mass drivetrain vs blade/tower flexibility (first tower mode ~0.2–0.4 Hz, drivetrain torsion 1–3 Hz); dam rigid-column penstock vs elastic water-hammer (`2L/a`, a≈1000–1400 m/s) vs lumped surge; Saint-Venant vs Muskingum/lag vs pure-delay routing. Omitting water hammer at L1 is legitimate; omitting it while claiming transient-pressure KPIs is not.

### 3.3 Numerics (Multiphysics)

Integrator (Euler/RK4/implicit/BDF/DAE), fixed vs variable vs adaptive-substep, per-state-class `rtol/atol` (a single global atol across rotor speed ~1 rad/s and reservoir volume ~10⁸ m³ is a defect), stiffness rationale, **`dt_max` for stability and `dt` for accuracy** (≥20 steps per period of highest retained mode; e.g. wind rigid-rotor 10–50 ms, flexible 5–10 ms; dam hydro-mechanical 0.1–1 s, routing 1–60 s), algebraic-loop registry (existence, iteration tolerance/max-iterations, or declared delay-breaking delay as a physical parameter), event localisation policy (zero-crossing-located vs step-endpoint) and within-tick ordering, invalid-state detection (negative volume, NaN/Inf, solver non-convergence → diagnostic codes, last-valid-state preservation), master/co-sim algorithm if coupled (`H`, Jacobi vs Gauss-Seidel, extrapolation order, FMI version/type, `canGetAndSetFMUstate`, `canRejectTimestep`, causality, clocks). **Conservation:** mass/energy/momentum residuals published as signals with per-step closure tolerance (targets: ≤10⁻⁶ relative L2, ≤10⁻³ L1 with warning); limiter/clamp actions must be accounted in the balance — clamped inflow that vanishes is a top pitfall.

### 3.4 Topology

Node *patterns* with stable type IDs and cardinalities (`turbine.rotor` ×N, `dam.gate[]` ×G) — patterns + max cardinality, not 50 enumerated turbines; expansion at instantiation (SIM-31), verified in dry-run. Typed edges from the canonical ontology (`contains`, `drives`, `measures`, `flowsInto`, `connectedTo`, `supplies`, `dependsOn` + declared extensions). Scale-out/aggregation rules (farm export, cascade downstream). Dynamic topology only as declared *events* (breaker switching), never silent graph mutation (SIM-35). Transport delays in coupling (wake advection `x/U`, cascade routing) declared as delays; shared-boundary ownership declared (who integrates shared downstream level — double integration is a classic cascade bug).

### 3.5 Signal catalogue (mandatory per signal pattern)

| Field | Content |
|---|---|
| `signalId` | Stable, never reused, namespaced pattern, e.g. `wind.turbine.{id}.bearing.temp` |
| `path` / `componentRef` | Owning node pattern + `measures` link |
| `displayName`, `description` | Human label |
| `quantityKind` + `ontologyClass` | Canonical semantics (`temperature`, `power`, `level`, `flowRate`…) — lets KPIs bind generically |
| `unit` (UCUM) + `nativeUnit` + `conversion?` | Twin canonical SI vs simulator native; affine `scale+offset` or lookup ref; mismatch without conversion = hard error. **Angle/datum conventions mandatory:** wind-direction meteorological (*from*) vs mathematical, pitch sign, gate % vs m vs rad, reservoir level datum (m a.s.l. / depth / freeboard) **and the datum elevation value** |
| `valueType` | `float64|int64|bool|enum{…}|string`; float32 integration over long cumulative runs accumulates visible error — cumulative quantities float64 |
| `classification` | SIM-10 enum extended: `true|observed|calculated|commanded|feedback|environment|event|static` + `visibilityByRole[]`. True-state/fault-truth declared but gated; negotiating them into an operator subscription = validation error |
| `range{min,max}` + `hardLimits` | Sensor/valid range distinguished from physical impossibility; sensor saturation ≠ process saturation — declare both |
| `resolution` / `quantisationStep` | Twin must not display more precision than this |
| `nativeRate{periodSimTimeNs\|tickDivisor, phase}` | Production rate anchored to tick; negotiation ceiling |
| `minRateForFidelity?` + `aggregation?` | Anti-aliasing guidance (decimation below this needs simulator-side averaging/min-max envelope with declared kernel); roll-up rule (sum/mean/max) for farm/cascade KPIs |
| `sensorModelRef?` | For `observed`: noise/bias/drift/lag/bandwidth definition (values stay simulator-side) |
| `qualitySemantics` | Flags this signal can carry (SIM-32), `staleAfter` multiplier of negotiated period |
| `pipelineLatencyTicks?` | Honest timestamping |
| `interpolation` hint | Frontend consumption: `step|linear|circular|cumulative|none-by-class` (see §5.4) |
| `derivativeAvailable?`, monotonic/cumulative flag | Cumulative integrals are simulator states, not twin-side re-integration (SIM-37) |

### 3.6 Commands / actuators

Per command: `commandId`, target pattern, `commandType` (absolute setpoint | incremental | rate | mode), unit + range + resolution + enum values, `feedbackSignalId` (proof of physical effect), dynamics (`rateLimit`, `travelTime` — pitch 5–10 °/s, gate hoist minutes end-to-end — `deadTimeTicks`, saturation/clamp behaviour, stiction/backlash), **interlocks** (preconditions the simulator enforces regardless of UI, plus priority vs local auto-controllers: overspeed protection overrides pitch setpoint; min-level environmental release overrides generation target), ack semantics (`accepted/rejected/applied/completed` + reason codes incl. `BUSY/QUEUE_FULL`, `idempotencyKey` support, expiry), applied-value readback (SIM-34 needs actual-applied, not requested), fail-safe state on timeout/fault (hold | spring-to-safe | brake), `mutableWhileRunning`, permitted roles.

### 3.7 Parameters & environment inputs

Parameters: `parameterId`, unit, range, default, `mutability: preRunOnly|livePaused|liveRunning`, group (geometry/sensor/controller/scenario), `affectsDeterminism`, authorised roles. A parameter that cannot change live must say so — renegotiation, not silent ignore. Environment inputs: boundary list (wind field, inflow hydrograph, grid V/f, ambient T, rainfall) each with `source: simulatorGenerated|scenarioDriven|twinSupplied`, unit/range/rate, profile format, stochastic-model declaration (Kaimal/Mann + IEC class, spatial coherence, gust models; hydrograph shape/return period), boundary correlations, and the archiving rule (**realised series** archived when the generator is versioned separately — required for SIM-41 re-simulation). One owner per boundary, declared — this answers “what do you need from me?” honestly.

### 3.8 Faults

Per fault: `faultId`, class (process/sensor/actuator/environment), target patterns, **physical parameter modified** (bearing friction ×3, gate Cd −40%, pitch rate →0, seepage conductance ×5 — never a single-channel signal hack, so coupled signals respond consistently), severity→physical mapping (normalised 0–1 must map to declared physical ranges), onset profile (step/ramp/exponential + τ), duration/recovery, propagation path, observable signature signal IDs, minimum detectable severity, `groundTruthVisibility` (instructor/engineer only). The manifest advertises the *signature*, never the secret.

### 3.9 Time, determinism, checkpoint

- **Time:** `tickDurationNs` or variable-step policy+tolerance; time-origin semantics; supported `speedFactors[]`; pause/step/fast-forward; multi-rate table {physics substep, sensor period, twin telemetry, KPI tick} with integer ratios or explicit resampling rule (decimation needs anti-aliasing — average/low-pass then sample, never point-pick vibration content into false drift). Primary timestamp on every record: `(runId, tick:int64, simTimeNs:int64, seq)` — **integer tick × dt, never accumulated float seconds, never wall-clock**. Command application boundary specified to the substep (“next tick” must say *which* tick).
- **Determinism:** RNG algorithm (PCG64/MT…) + stream topology `streamID = hash(masterSeed, subsystem)` (adding a sensor must not reseed the wind — test it), stream-forking rule for branches/ensembles (identical inputs ⇒ identical futures, but noise realisations must not masquerade as independent ensemble evidence), reproducibility class (bit-identical same arch/build vs tolerance-identical cross-machine; variable-step/GPU/parallel-reduction caveats declared), every randomness consumer listed.
- **Checkpoint:** `snapshotSupport: none|full` (an FMU that cannot roll back must fail SIM-23/44 onboarding here), format version, completeness checklist (dynamic+discrete states, algebraic-lag, controller integrators/anti-windup, actuator positions, RNG stream *positions*, disturbance phase/series index, scheduled-future-events queue, pending-command queue, solver internals, cumulative integrals), estimated size, restore compatibility matrix (same `buildHash` required; cross-dt restore allowed? parameter mutation post-restore — which parameters are legal vs require re-initialisation, e.g. changing rotor inertia mid-run invalidates stored KE).

### 3.10 Limits & capabilities (DevOps)

`limits`: `maxInstances`, `maxRunsConcurrent`, `maxAggregateRateHz`, `maxSignalCountExpanded`, resource requirements (cpu/mem/gpu/ephemeral-disk defaults+maxima, `gpu: 0|1`), licence type. `capabilities`: flags with introduction version — `supportsStep, supportsSpeedFactors, supportsDynamicDecimation, supportsDryRunCommands, supportsTrueStateDebug, supportsBranching, snapshot/restore, faultScheduleInjection, transports[]`. Unsupported operation = declared flag checked before calling, never exception-by-surprise. Measured cost model: wall-clock per step on reference hardware, sustainable real-time factor at declared dt, scaling law (farm wakes O(N²) naive vs truncated — declare truncation), memory/run-hour, explicit degradation contract.

### 3.11 Worked examples (abridged)

```jsonc
// Wind — observed temperature (true counterpart exists, engineer/instructor only)
{ "signalId": "wind.turbine.{id}.gearbox.oilTemp", "componentRef": "turbine.gearbox",
  "quantityKind": "temperature", "unit": "K", "nativeUnit": "degC",
  "conversion": {"scale": 1.0, "offset": 273.15}, "valueType": "float64",
  "classification": "observed", "visibilityByRole": ["operator","engineer","instructor"],
  "range": {"min": 233.15, "max": 453.15}, "quantisationStep": 0.1,
  "nativeRate": {"tickDivisor": 10}, "sensorModelRef": "sensor.temp.pt100",
  "minRateForFidelity": "0.2 Hz (thermal, anti-alias by averaging)",
  "interpolation": "linear" }

// Dam — reservoir level: the datum IS the semantics
{ "signalId": "dam.reservoir.level", "componentRef": "dam.reservoir",
  "quantityKind": "level", "unit": "m", "valueType": "float64",
  "classification": "observed", "visibilityByRole": ["operator","engineer","instructor"],
  "datum": {"kind": "elevation_m_a.s.l.", "datumElevation_m": 412.50},
  "range": {"min": 380.0, "max": 428.0}, "resolution": 0.001,
  "nativeRate": {"periodSimTimeNs": 1000000000},
  "quality": {"staleAfterPeriods": 3}, "interpolation": "linear" }
```

---

## 4. Negotiation details

- **Message catalogue** (fold into SIM-15): `CapabilityQuery, ManifestAdvertisement, ValidationReport, SubscriptionProposal, CounterProposal, NegotiationResult, TemplateDraftRef, CalibrationReport, BindingContract, ManifestChanged, RenegotiationRequest, NegotiationError{code, field, detail}` — all carrying `protocolMajor/Minor, manifestHash?, bindingId?, correlationId, runId?`.
- **Validation (twin-side, field-level):** schema conformance; ontology coverage; unit-without-conversion; `true`-state requested for operator role; expanded count × rate exceeding `maxAggregateRate`/budget; command subset vs role. Warnings (decimation below anti-alias guidance, quantisation display) recorded in the ValidationReport and surfaced in the binding, never swallowed.
- **Negotiation arithmetic:** requested rate = `nativeRate / integerDecimation`, phase-aligned to tick (non-integer resampling only via a simulator-declared resampler with stated kernel). Unit mode `canonical` (declared affine conversion) or `native` (twin stores native+unit) — never silently assumed. Counter-proposals are per-signal, degrading gracefully.
- **Calibration probes (mandatory, paused):** zero-input hold; step response; conservation soak (mass/energy closure vs declared tolerance); range sweep; snapshot→step→restore→step equivalence; one dry command round-trip applied-then-rolled-back; measured-vs-declared rates/ranges/units. Mismatch = binding refused or signal quarantined + CalibrationReport. This is the defence against a manifest that lies; manifests are **generated** from simulator registries (same objects SIM-19/20 build), with a CI conformance diff — hand-written manifests drift on day one.
- **Preview (Frontend, SIM-46A):** before go-live, an isolated sandbox preview run shows live samples/sparklines at declared rates, measured-vs-declared rate, a forced dropout (stale/gap rendering), and role-projection previews (“view as operator/trainee/engineer”). No commands possible in preview unless explicitly confirmed as sandbox.
- **Error taxonomy:** `INCOMPATIBLE_PROTOCOL_MAJOR, INCOMPATIBLE_MANIFEST_SCHEMA, UNKNOWN_SIGNAL, UNIT_MISMATCH, RATE_EXCEEDS_BUDGET, ROLE_FORBIDDEN_SIGNAL, LIMIT_EXCEEDED, MANIFEST_DRIFT, CALIBRATION_FAILED, UNSUPPORTED_CAPABILITY, SNAPSHOT_INCOMPATIBLE` — machine-readable with offending field path.
- **Compatibility:** protocol/manifest-schema **major** = breaking (reject; fall back to registry-cached last-good manifest); **minor** = additive (ignore unknowns, honour `x-` extensions); simulator **patch** = no binding impact. Old runs always reference original `manifestHash + bindingId` (SIM-69 archival).
- **Graceful-degradation ladder:** drop optional signal → decimate further → reduce speed factor (§5.3) → pause run with explicit operator-facing reason. Never silently drift sim time.
- **Runtime drift:** a live signal absent from the binding is quarantined (`SUSPECT`, SIM-32), logged as a negotiation violation, counted in metrics — the twin does not invent template fields mid-run.
- **Scenarios** may declare *requested* subset/rates/fidelity class; validation runs steps 3–5 pre-run and fails field-level — never silent substitution (extends SIM-39).
- **Renegotiation triggers:** `ManifestChanged` (next run only), sustained overload, speed-factor change breaking budgets, live parameter change needing signals outside the plan, topology-switching event. Signal set may change only while PAUSED; both binding versions recorded in provenance.

---

## 5. Near-real-time sync, runtime and presentation design (merged)

### 5.1 Clock authority

The per-run shim/simulator is the **sole authority** for `tick/simTimeNs`. There is no twin-side clock estimation to sync; wall-clock exists only for lag health metrics and audit timestamps, never written into telemetry. Host NTP is irrelevant to correctness — stated explicitly in SIM-12 to kill a category of pseudo-problems. Speed factor is negotiated and recorded, so playback replay needs no wall-clock alignment. Pause/set-speed/commands take effect only at tick boundaries; a command's *recorded* application tick is what replay uses. If a tick overruns its budget, the scheduler **degrades the achieved real-time factor and emits `CLOCK_LAG`** — it must never skip/merge physics steps or let sim time drift from tick count (DEC-19).

### 5.2 Transport tiers (one Protobuf schema set everywhere)

| Link | Mechanism | Notes |
|---|---|---|
| Simulator ↔ Twin (server) | **gRPC bidi streaming** | One stream per run: step-synchronised batches, commands, acks. Typed schema evolution matches manifest versioning. |
| Simulator ↔ Twin (local/demo) | In-process calls (mock/MVP) and **subprocess + stdio length-prefixed Protobuf frames** | Identical messages/semantics; debuggable, no network stack. Shared-memory/FFI only as a later fast path behind the same interface. |
| Twin ↔ services/recorder (server profile only) | **NATS JetStream** subjects `run.{id}.telemetry\|events\|commands` | Recorder/KPI subscribe beside the twin; simulator never fans out. Deferred from MVP (DEC-11). |
| Twin ↔ Browser | **WebSocket**, snapshot-then-deltas | One multiplexed socket per session; clients never talk to simulators. MQTT rejected as primary (retain/last-will fight sim-time semantics; no rate negotiation). Kafka rejected for v1 (operational weight; revisit only if fleet-scale persistence becomes the product). |

Packaging: **one OCI image per simulator-pack version, one process/container per run** — never threads (a native crash/`abort()`/leak must not corrupt other runs). All native deps inside the image pinned by digest; thread/env pinning in the entrypoint (`OMP_NUM_THREADS=1`, `PYTHONHASHSEED=0`, `TZ=UTC`, `LC_ALL=C` — variance here is a leading cause of “same seed, different result”). Browser connects via the twin service only (one authZ/coalescing/backpressure point; pods may die/migrate without breaking URLs/deep links).

### 5.3 Batching, deltas, snapshots, backpressure

- **Batch per tick-window** (≤100 ms sim time), one **columnar batch** (dictionary signalId → value arrays). Per-sample string keys banned — they dominate bandwidth at farm scale. Every batch envelope: `runId, bindingId, manifestHash, streamSeq (monotonic/run), tick, simTimeNs, qualitySummary`. Twin applies idempotently on `(runId, streamSeq)`; `bindingId` prevents an old-binding replay contaminating a new one.
- **Deltas are the norm; snapshots reconcile:** full snapshot every N ticks/T seconds (negotiated) + on-demand; snapshot carries `asOfTick/asOfSeq` + checksum so the twin *verifies* delta application. **Events/alarms/acks are never coalesced away**; only superseded telemetry may be shed, and then only with an explicit gap marker (charts show gaps, never interpolated fiction).
- **Credit-window flow control** on the gRPC stream; bounded twin ring buffer per run (`bufferTicks` in the binding). Priority shedding under pressure: (1) never shed lifecycle/command-ack/alarm events; (2) shed oldest superseded samples (latest-wins per signal); (3) shed raw/debug streams first; (4) if still saturated, **slow the speed factor explicitly** and record it. Commands are never dropped silently — answered `REJECTED: BUSY/QUEUE_FULL` with idempotency key intact. Recorder never drops silently: spool lag beyond threshold → slow the clock (`CLOCK_LAG`) or fail the run loudly. Every hop's queue bounded in messages *and* time (UI path ~250 ms, twin-state path ~2 s as starting values).
- **At pause:** tick production freezes; in-flight batches ≤ current tick drain and are marked, so paused twin state is exact. Paused values carry quality `HELD_PAUSED` — **not** `STALE`; conflating them trains operators to ignore real staleness.

### 5.4 Frontend consumption rules (budgets provisional, to be validated by a SIM-25 mock stress spike, then locked in SIM-62)

Three rates, never conflated: physics tick (internal, never shipped raw), negotiated twin telemetry rate, browser render rate (`requestAnimationFrame`, dirty-only redraw — canvas trends, never 15k-point SVG paths). Server→browser coalescing ≤100 ms wall or ≤N ticks; numeric panels 4–5 Hz; trend append ≤10 Hz with **server-side min-max-preserving decimation per pixel bucket** (LTTB alone loses the gust peak that caused the alarm); schematic state 10–20 Hz via transforms; fleet overview 1 Hz aggregates + immediate alarm/quality exceptions; dynamic decimation negotiated server-side with the stated kernel (anti-aliasing is a negotiation output, not a browser trick).

- **Interpolation honesty:** live = step-hold last value, age growing visibly (age in *sim* time, so pause freezes age growth correctly). Replay cursor: linear between bracketing GOOD samples for continuous signals, flagged exact-vs-interpolated; **never** across gaps > `max(3×period, gapTolerance)`, across quality transitions, or beyond the last sample. Enum/state/setpoint = step only; angles = circular shortest-path; vibration = window aggregates (RMS/peak), never interpolated raw. Forecasts dashed and labelled.
- **Quality to the pixel:** path break + shaded hoverable gap band; last-good greyed with explicit sim-time age; KPIs with stale/missing inputs show “—” + reason, never 0; simulator-crash/socket-loss is a persistent banner distinct from process alarms; quality by icon+text+pattern, never colour alone. Frozen chart must never be mistakable for a stable process.
- **Single `TimelineController` per workspace session** owns `mode ∈ {LIVE_FOLLOW, PAUSED_LIVE, REPLAY_PLAY, REPLAY_SCRUB, DETACHED, COMPLETED}`, `cursorTsim`, speed, event index — every view subscribes by selector; no view keeps a local “now” (per-chart clocks are the classic desync bug). Scrub-while-live detaches to replay of the recorded range (DEC-12). Deep links encode `runId, mode, Tsim, tick, assetId, signalIds, view` and re-authorise on open.
- **Command UX as state machine:** `DRAFT → VALIDATING → QUEUED (applies at tick N+1) → ACCEPTED → APPLIED → COMPLETED | REJECTED(reason) | TIMED_OUT | SUPERSEDED`; timeouts in *sim ticks*; intent vs ACKed setpoint vs actuator feedback always distinct (optimistic setpoint display prohibited); rejection restores last ACKed value with reason; simulator clamping shown as clamped+reason, never silent.
- **Fleet/subscription profiles (server-enforced):** overview = farm aggregates + per-asset status rollup @1 Hz + exceptions; asset detail (selected) @5–10 Hz; engineer deep-dive (selected, time-boxed) up to declared max; compare ≤4 assets @5 Hz. The browser never subscribes to the cartesian product (50 turbines × ~30 signals), never aggregates 1,500 series client-side. Drill-in subscribes; leaving unsubscribes.
- **Role projection is server-side allowlist** (DEC-10): trainee sockets never *receive* true-state/fault-truth fields — verified by payload inspection. Leak vectors explicitly tested: picker/autocomplete enumeration, search indexing, timeline markers, alarm/diagnostic text naming the injected fault, KPI formulas referencing true values, manifests in replay payloads, error messages, subscription acks, exports, deep links.
- **Accessibility (DEC-15, WCAG 2.2 AA designed-in):** keyboard-focusable chart cursor + text/table alternative; `aria-live` only for alarms/mode changes (numeric ticking `aria-live=off`); no colour-only meaning; colour-blind-safe palette, contrast ≥4.5:1; `prefers-reduced-motion` replaces rotor/water/3D animation with static state + numeric rate.

### 5.5 Runtime topology, scheduling, storage (DevOps)

```text
LOCAL / DEMO / WORKSTATION                    SERVER (team scale, K3s)
Browser ──WS──► Twin Core (modular              Browser ──HTTPS/WS──► Twin Core replicas
                  monolith)                       │  Postgres (registry/manifests/audit/
  ├─ Supervisor ─stdio/gRPC─► Simulator proc/     │   segment index) · NATS JetStream
  │   container (per run)                         │  · WS fan-out coalesced ≤10 Hz
  ├─ Recorder ─► local FS segments+snapshots      ▼ submit job
  └─ SQLite/Postgres (metadata)             Job = Simulator container + shim (owns clock)
                                                + Recorder sidecar ─► MinIO/S3 segments
                                          GPU packs → labelled node pool only
```

- **Run = job**, not a long-lived service: one container/process per run + recorder sidecar (recorder survives a simulator crash to flush partial data; separate cgroup limits). Local profile: supervisor process doing the identical lifecycle. **v1: one simulator process owns every coupled asset in a run** (DEC-05) — farm wakes/cascade delays are internal physics; distributed barrier-step co-simulation is a later phase. Admission control pre-start: per-project/user quotas (concurrent runs, ensemble parallelism, wall/sim/output caps), priority classes (interactive > ensemble > optimisation > nightly), per-job cgroup/pids/ephemeral limits from the manifest, hard wall timeout = f(sim duration, minimum speed); a cost/output estimate shown before submitting a 500-member sweep. Exceeding quota *queues* — never silently unthrottled, never OOM-kills a neighbour.
- **Storage, three tiers (never one DB row per sample):** (1) Postgres — registry, run manifests (persisted *before* the simulator starts, so a crash leaves a truthful `FAILED` run), lifecycle, command/audit log, segment index `(run_id, signal_id, tick_range, object_key)`; (2) append-only columnar segment files (Parquet-class, ~1–5 min sim-time each, atomic temp+rename, SHA-256 in manifest) on local FS or S3/MinIO; (3) downsampled/compaction tiers per retention. Twin current-state is a *cache* rebuilt from last snapshot + deltas after restart, never truth. Snapshots: content-addressed objects + manifest (tick, sim-time, pack+format versions, RNG positions, pending queues, hash, size); triggers on pause/SIGTERM-drain/periodic sim-time; corrupt/incompatible → specific refusal, never best-effort load. Sizing rule: snapshot size × frequency budgeted into the per-run output quota.
- **Batch/ensembles (SIM-43):** immutable batch manifest, idempotent submission `(batch_id, member_index)`, per-member seed `hash(master_seed, member_index)` on independent streams, max-parallelism/priority/quota, infra-failure retry ≤1 with lineage (physics/scenario failures never auto-retried), cancellation → SIGTERM drain → checkpoint, incremental aggregation labelling statistics valid at n<total.
- **Model registry (extends SIM-31):** immutable record `{name, semver, image_digest, adapter_range, template/manifest/snapshot versions, determinism_class, licence, SBOM, signature, resource_profile, status: dev|validated|released|yanked}`; promotion requires SIM-59/60 gates; yanked ≠ deleted — GC must consult run manifests or old runs become un-replayable.
- **Observability:** structured logs `{run_id, tick?, correlation_id, pack, pack_version}`; simulator stdout capped/rate-limited by the shim; metrics `tick_duration, realtime_factor requested-vs-achieved, deadline_misses, telemetry_lag, queue depths, recorder_lag_bytes, snapshot_duration/size/failures, gap_total`, cardinality-safe labels (per-run detail via logs/traces, not Prometheus labels); traces = one span per lifecycle + per command, tick spans head-sampled ≤1%. Watchdog distinguishes **hung** (no tick progress > timeout → `STALE/DISCONNECTED` + alert), **slow** (ticks advancing, factor < requested → warn), **crashed**.
- **Security:** simulator code is untrusted by design (DEC-04): non-root, read-only rootfs, `cap_drop: ALL`, seccomp/AppArmor, no network egress (private gRPC to shim only), no host mounts/docker socket, cpu/mem/pids/disk limits, signature+SBOM+scan at admission. **Scenarios are data, never code** — no expression evaluation in scenario files (a scenario that runs Python is an RCE feature; feeds SIM-39 validation). Ground-truth topics ACL-separated at the broker/API layer from day one; recorder may capture all planes, authorisation decides read-back.
- **Recovery guarantees:** RPO = last verified checkpoint tick; resume only from checksum-valid snapshot + input-log tail, carrying `RESUMED_FROM_CHECKPOINT` lineage — otherwise truthful `ABORTED/FAILED` with readable partial data (gaps marked). Twin restart rebuilds state from snapshot+deltas; lost simulator contact → `UNKNOWN/SIMULATOR_DISCONNECTED`, never frozen-GOOD.
- **Deterministic replay in CI:** three promises verbatim (DEC-06). Headless harness (no UI, no broker wall-timing): pinned image digest + env, recorded input log, N ticks, per-signal golden diffs. PR gate: mock pack + shortened (60 s) reference scenarios, both transports (stdio + gRPC container). Nightly: full scenarios, snapshot/restore + branch equivalence, soak/leak. Golden updates require reviewed model-change records.

---

## 6. Expert Q&A record (condensed, by discipline)

Status key: **DECIDED** = panel consensus adopted above; **DEF** = recommended default pending owner confirmation (see DEC register in the methodology document).

### 6.1 Multiphysics — questions the twin must ask; what a good simulator must declare

(“Not modelled” is an acceptable answer; silence is not.)

| # | Question | Expert answer / required declaration | Tasks |
|---|---|---|---|
| MP-1.1 | Governing equations per component — lumped/distributed, ODE/DAE/events, omissions? | Per component: equation form, discretisation, retained/discarded modes + cut-offs, omission list. Wind: rigid vs 2-mass vs flexible (tower 0.2–0.4 Hz, torsion 1–3 Hz). Dam: rigid-column vs water-hammer vs surge; routing method. → §§3.2 | SIM-17,18,26,28 |
| MP-1.2 | Empirical-curve provenance; behaviour outside calibration range? | Source/form (Cp(λ,β), Ct, hill-chart η(H,Q), gate Cd·A·√2gH, V(h)), interpolation (cubic can overshoot → negative efficiency), extrapolation = clamp-with-warning \| fail, never silent. Density/yaw/shear corrections; V(h) monotone; correct head datum. | SIM-26,28 |
| MP-1.3 | Validity envelope; behaviour at edges? | Quantified envelope per component + cut-in/rated/cut-out, end-stops, cavitation/dry-run onset; `invalid-region` as first-class quality propagated to twin. | SIM-06,26,28 |
| MP-1.4 | Nonlinearities/discontinuities/hysteresis modelled? | Saturation, dead-zone, backlash, stiction, operating-band hysteresis (cut-out/restart — else chattering at 25 m/s), stall. Each discontinuity = declared solver event. | SIM-17,24 |
| MP-1.5 | Bidirectional coupling or one-way chains? | Coupling graph with direction + carrier. Wind pitch→aero→rotor→generator loop closed; thermal usually one-way (declare if feedback). Dam level→head→flow inside mass balance; downstream submergence feedback. | SIM-18,26,28,30 |
| MP-2.1 | Full state inventory — continuous, discrete, algebraic, integrator-internal? | Complete state vector incl. controller integrators/anti-windup + solver internals. Missing entries = the classic snapshot/branch-divergence bug. | SIM-18,23 |
| MP-2.2 | Signal kind per export? | SIM-10 taxonomy per signal + `dx/dt` availability, cumulative-vs-instantaneous, frame/datum/convention. | SIM-09,10 |
| MP-2.3 | Observable vs must-be-inferred? | Observability statement: which true states have no sensor; recommended residual pairs for diagnostics. Twin must not diagnose from unobservables. | SIM-38,54 |
| MP-3.1 | Units — canonical and display? | UCUM per signal + permitted display conversion. Angle/datum conventions are highest-risk fields (wind direction *from*, pitch sign, gate %/m/rad, level datum + value). | SIM-06,09 |
| MP-3.2 | Range/resolution/saturation/accuracy class? | Physical vs sensor range (saturate independently), quantisation, SIM-03 accuracy target per fidelity class (e.g. L2 steady power ±2%, L1 ±10% plausible). | SIM-03 |
| MP-3.3 | Datatypes/precision? | float32 vs float64 declared; cumulative quantities float64; integration method for integrals (SIM-37 mismatch often traces here). | SIM-14,37 |
| MP-4.1 | Solver — method, order, error control, why? | Declared integrator + per-class tolerances + stiffness rationale. Multi-timescale stiffness (ms electrical → days reservoir) ⇒ fixed-step RK4/semi-implicit with multi-rate subcycling, or implicit stiff branches. | SIM-12,17 |
| MP-4.2 | Stability limit & required step — derived? | Publish `τ_min/τ_max`, stiffness ratio, `dt_stability`, `dt_accuracy` (≥20 steps/period). Wind rigid 10–50 ms, flexible 5–10 ms; dam 0.1–1 s / routing 1–60 s. Variable-step: min/max step + rejection behaviour. | SIM-12,17,62 |
| MP-4.3 | Algebraic loops — existence, method, tolerance? | Registry of loops + iteration tol/max, or declared delay-breaking (inserted delay is a physical parameter — visible to engineers; undeclared loops solved by code-order are non-reproducible). | SIM-17 |
| MP-4.4 | Discontinuities/events inside a step? | Zero-crossing localisation vs step-endpoint; within-tick ordering incl. physics events; chatter behaviour. | SIM-17,24 |
| MP-4.5 | Multi-rate structure? | Rate table {dt_p, dt_s, dt_t, dt_k} + anti-alias rule on decimation; command boundary specified to substep. | SIM-12,19,33 |
| MP-4.6 | Conservation — what balances, to what tolerance? | Published residual signals + closure tolerances; limiter actions accounted in balance. | SIM-28,59 |
| MP-5.1 | Monolithic or co-simulated? Master algorithm? | Declaration of `H`, Jacobi vs Gauss-Seidel, extrapolation order, interface conservation error. Gauss-Seidel at large H can be unstable. | SIM-30 |
| MP-5.2 | FMI/FMU if used? | Version/type, `canGetAndSetFMUstate` (required for checkpoint/branch), `canRejectTimestep`, causality, units, clocks, derivative availability, state size. External engines (OpenFAST/Simulink/Modelica/CFD) are integration projects, not adapter trivialities. | SIM-11,23,30 |
| MP-5.3 | Multi-asset coupling? | Wake model class + advection delay `x/U` as transport delay; cascade routing delay; shared-boundary ownership. | SIM-30 |
| MP-6.1 | Boundary-input ownership — simulator or twin/scenario? | One owner per boundary, declared; double generation/seed desync otherwise. | SIM-21 |
| MP-6.2 | Stochastic process models? | Spectral model + params (Kaimal/Mann, IEC TI class, coherence, gusts; hydrograph/return periods), boundary correlations, realised-series archiving rule. | SIM-21,41 |
| MP-7.1 | Sensor chain per measured variable? | Lag τ, delay, anti-alias filter, noise σ+spectrum (coloured options), bias/drift, quantisation, dropout/stuck/spike, saturation, **effective bandwidth** (alarm logic must not differentiate a 0.01 Hz sensor unfiltered). Anemometer distance-constant averaging declared. | SIM-19,37,38 |
| MP-7.2 | Quality info per sample? | Flag semantics + who computes staleness; timestamp = sample instant in sim time, incl. declared jitter. | SIM-19,32 |
| MP-8.1 | Command semantics per actuator? | Type/unit/range/rate/travel/dead-time/saturation/stiction; applied-vs-clamped-vs-rejected **with applied readback**; local-controller architecture + interlock priority table. | SIM-20,34 |
| MP-8.2 | Fail-safe behaviour? | State on command loss/timeout and on fault — declared per actuator (physics+procedural decision, DEC-13). | SIM-20 |
| MP-9.1 | Fault taxonomy & physical parameterisation? | Physical parameter modified + severity→physical mapping + onset/ramp/recovery + propagation path. Process faults affect physics (coupled response); signal hacks do not. | SIM-22,27,29 |
| MP-9.2 | Detectability statement? | Expected signature + minimum detectable severity per fault (feeds SIM-61 targets). | SIM-38,61 |
| MP-10.1 | RNG algorithm/stream topology/reproducibility class? | PCG64/MT…, `hash(masterSeed, subsystem)` streams, bit- vs tolerance-identical class, parallel-reduction determinism declaration. | SIM-13,41,60 |
| MP-10.2 | Deterministic vs live mode deltas? | What differs (seed source only vs solver path); every randomness consumer. | SIM-13 |
| MP-11.1 | Snapshot contents & versioning? | Completeness checklist signed against manifest state inventory; size/format/hash; compat matrix (same build? cross-dt? legal post-restore parameter mutations?). | SIM-23 |
| MP-11.2 | Branching semantics? | RNG inheritance identity (SIM-44 acceptance) + stream-forking so branches are not fake-independent ensemble evidence. | SIM-23,43,44 |
| MP-12.1 | Cost model? | Wall-clock/step on reference HW, sustainable real-time factor, scaling law + truncation, memory/run-hour, max assets/runs, degradation contract. | SIM-43,62 |
| MP-12.2 | Failure behaviour? | Invalid-state codes; NaN must never enter telemetry unflagged (poisons SIM-36 history permanently). | SIM-16,32 |

### 6.2 Twin integration — short answers (defaults marked DEF, see DEC register)

1. **Manifest authorship:** *generated* from simulator registries; CI conformance diff vs live probe. Hand-written drifts day one. (SIM-11/19/20 → SIM-33A)
2. **In- vs out-of-process:** both behind one interface — in-process MVP/mock, gRPC bridge before the second pack (DEF, DEC-11). Negotiation layer is transport-independent.
3. **Third-party pack language:** irrelevant — Protobuf wire contract is the answer; physics kernels stay pack-internal.
4. **Unit governance:** UCUM, SI canonical, conversions declared; `native` mode only by explicit binding choice (DEF, DEC-09).
5. **Rates the twin actually needs:** operator ~1–5 Hz feels live; engineering raw 10–100 Hz only per-signal (vibration, pitch loop), time-boxed; physics substeps stay internal unless a debug subscription negotiates them (DEF, DEC-07).
6. **Ontology ownership of new terms:** pack declares `x-` extensions + proposed canonical mapping; twin domain engineer approves into SIM-08. Unmapped signals twin as opaque values but cannot feed KPIs/alarms until mapped.
7. **Scenario demanding unavailable signal/rate:** pre-run validation fails field-level, or a counter-proposed binding requiring explicit user acceptance. Never silent substitution.
8. **True-state signals:** negotiable only into engineer/instructor bindings; true-vs-observed comparison is an explicitly negotiated, recorded debug subscription.
9. **Multiple runs, one build:** independent negotiation/binding/stream/buffers per run; manifest shared/cached, bindings never.
10. **Restore across re-negotiated rates:** compatibility keys on `buildHash + snapshotFormat`, not rate plan; decimation phase counters are bridge-side, reset on restore, declared in binding.

Key risks recorded: manifest drift (generation + calibration + quarantine), combinatorial explosion (patterns + columnar batching + budget arithmetic; SIM-62 must benchmark *through negotiated plans*), decimation aliasing (`minRateForFidelity` + averaging envelopes), determinism erosion (tick-aligned integer rates, frozen while RUNNING), fault-truth leakage (role-gated visibility + negotiation-API permission tests), untrusted simulators (twin-side sanity enforcement — simulator is authoritative for physics, **not** for twin well-formedness), version skew (compat matrix + last-good fallback).

### 6.3 DevOps — questions and answers (condensed)

| # | Question | Answer |
|---|---|---|
| DO-1 | Packaging/isolation unit? | One OCI image per pack version; **one process/container per run**. Threads only for first-party mock in demo profile. |
| DO-2 | Heterogeneous simulator plug-in? | Same Protobuf schemas, two tiers: stdio frames locally, gRPC on server. No shared-memory/FFI in v1. |
| DO-3 | Native deps/licences/threading variance? | All deps in image by digest; pin `OMP/MKL=1, PYTHONHASHSEED=0, TZ=UTC`; licence type in manifest; dongle/host-locked needs waiver host profile. |
| DO-4 | GPU? | Opt-in, manifest-declared; non-deterministic kernels ⇒ pack classified `NONDETERMINISTIC`; labelled node pool. |
| DO-5 | Manifest beyond version? | EXEC: digest, adapter range, capability flags, determinism class, resources, licence, tick model — fail-closed, negotiated set pinned in run manifest. |
| DO-6 | Several simulators lockstep in one run? | **v1: no** — one simulator process owns all coupled assets (`sync_domain: single`). |
| DO-7 | Scheduling? | Run = job (K8s/K3s Job server-side; supervisor locally). One durable-queue abstraction for batches/ensembles/optimisation. |
| DO-8 | Quotas/starvation? | Admission control: quotas, priority classes, manifest-derived cgroup limits, cost estimate pre-submit. Over-quota queues visibly. |
| DO-9 | Interactive vs batch path? | Same job+recorder; browser via twin WS only, never to pods. |
| DO-10 | Broker or direct? | Control plane durable (NATS JetStream proportionate; Kafka heavy); telemetry direct per run; UI fan-out coalesced ≤10 Hz/client by twin. |
| DO-11 | Backpressure/drop policy? | Per-consumer (§5.3): UI coalesce freely; twin latest-wins + gap flags; recorder never silent (slow clock/fail loudly); commands answered, never dropped. |
| DO-12 | Ground-truth ACLs? | Separate topics + ACLs from day one; recorder captures all, authorisation governs read-back. |
| DO-13 | Who owns sim time? | The per-run shim. `(run_id, tick:int64, sim_time_ns:int64, seq)` on every message; integer tick×dt only. |
| DO-14 | Pause/speed/branch under load? | Tick-boundary effects only; overrun ⇒ degrade factor + `CLOCK_LAG` event, never skip steps; recorded *application tick* is replay truth. |
| DO-15 | Where do samples live? | 3 tiers (§5.5): Postgres index/manifests + columnar segments + downsampled tiers. Twin state = cache. |
| DO-16 | Snapshots? | Content-addressed + manifest, atomic write, checksum-verified reads, pause/SIGTERM/periodic triggers; corrupt ⇒ refusal with specific error. |
| DO-17 | Recorder placement/disk-full? | Sidecar container, capped spool, flush-on-crash; lag ⇒ slow clock or loud fail. |
| DO-18 | “Deterministic” promise? | Three promises (DEC-06): re-simulation (bit-exact same arch / tolerant cross-arch), playback (exact), live human runs (explicitly not bit-reproducible). |
| DO-19 | CI enforcement? | Headless replay harness; PR gate = mock + 60 s references on both transports; nightly = full + equivalence + soak; goldens versioned, changes need model-change record. |
| DO-20 | Registry design? | Model registry record (§5.5); promotion gated; yanked digests stay pullable while referenced by run manifests. |
| DO-21 | Observability granularity? | §5.5: mandatory log fields, capped simulator output, cardinality-safe metrics, lifecycle/command traces, per-run dashboard variables. |
| DO-22 | Health semantics? | Liveness ≠ readiness ≠ progress; no tick advance >2× telemetry period ⇒ **hung** (distinct from slow). Supervisor watchdog per run. |
| DO-23 | Demo vs server profiles? | Same images/schemas/config; composition differs (SQLite/in-process → Postgres/NATS/MinIO+OIDC). Real simulator still a subprocess/container in demo — demos must exercise the production isolation path. |
| DO-24 | Threat model for packs? | Untrusted by design (§5.5 baseline); scenarios are data, never code. |
| DO-25 | Recovery guarantees? | Manifest-before-start; RPO = last verified checkpoint; resume only with valid snapshot+log tail and lineage; else truthful terminal state with readable partials. |

### 6.4 Frontend — questions and answers (condensed)

| # | Question | Answer |
|---|---|---|
| FE-1 | What is “near-real-time” at 1–100 ms ticks, 0.1–60×? | Never render physics ticks. Three rates (§5.4); authoritative ts = sim-time+tick+seq; wall-clock only for lag/playback advance. Batching bounded in wall time *and* ticks; peaks preserved by min-max decimation. |
| FE-2 | Update rates/batching? | Budgets table in §5.4. Single multiplexed WS; events lossless; lag>~2 s sim ⇒ drop intermediate numerics, banner, snapshot resync. Unbounded client queue = defect. |
| FE-3 | Interpolation legitimacy? | Live step-hold; replay linear for continuous signals flagged exact-vs-interpolated; never across gaps>max(3×period, tolerance)/quality changes/past last sample; class rules (§5.4); forecasts dashed. Driven by manifest `interpolation` hint. |
| FE-4 | Honest gap/stale display? | Quality to the pixel: greyed last-good + sim-time age, chart gap bands, KPI “—” never 0, crash/socket banner ≠ process alarm, never colour-alone. |
| FE-5 | Multi-rate charting? | Canvas; sim-time axis; per-series native sampling; server viewport queries with min-max-preserving decimation; typed-array ring buffers; global-cursor values table; role-filtered signal picker (no enumeration of hidden signals via autocomplete). |
| FE-6 | Operator vs engineering signals? | Manifest describes all; packs curate role projections (~10–20 operator signals). Curation is config, not hard-coded tags — makes wind/dam share one shell. |
| FE-7 | One cursor, no drift? | Single `TimelineController` (§5.4); modes incl. DETACHED; keyboard transport (Space, `,`/`.`, J/K/L). |
| FE-8 | Scrub recorded range of a *live* run? | Detach-to-replay, live continues, banner + return-to-live; never pauses/commands simulator (DEC-12). |
| FE-9 | Live/replay/branch/compare unmistakable? | Persistent text banner (never colour-only); commands *absent* (not disabled) in replay/compare + server-side rejection. Compare: linkable/independent cursors, divergence marker, seed-mismatch warning. |
| FE-10 | Deep-link contents? | `runId, mode, Tsim, tick, assetId, signalIds, view` — sim time only, no secrets; re-authorise on open; trainee opening instructor link gets refusal, not redaction. |
| FE-11 | 2D vs 3D/GIS? | 2D schematic = core operator deliverable; GIS for fleet/flood; 3D optional gated spike (DEC-14, SIM-53B). 3D never owns state/clock. |
| FE-12 | Spatial perf envelope? | ≤10 Hz commits, dirty-only, instanced/clustered symbols, measured on reference HW at 50 turbines. |
| FE-13 | UI hiding enough for ground truth? | **No — most important correction.** Server allowlist projection; fields absent, not hidden; payload-inspection tests; leak-vector list (§5.4); per-session entitlements rechecked per action; instructor private topic + explicit debrief release. |
| FE-14 | Different apps per role? | One shell, role projections/task surfaces; same cursor/alarm deep-links everywhere. |
| FE-15 | Command feel end-to-end? | Lifecycle state machine (§5.4); intent/ACKed/feedback distinct; manifest-bounded widgets; confirm policy by class (DEC-13); duplicate protection; rejection restores ACKed state; clamping shown. |
| FE-16 | Onboarding UX before go-live? | New SIM-46A wizard: discover/validate → inspect → map (never silent unit coercion) → sandbox preview (samples, forced dropout, role previews) → commit versioned mapping with rollback. Acceptance in amendments file. |
| FE-17 | Accessibility for a ticking canvas UI? | WCAG 2.2 AA designed-in (DEC-15): keyboard cursor + text alternative, `aria-live` alarms-only, no colour-only meaning, reduced-motion handling, zoom/reflow. |
| FE-18 | 50+ turbines? | Server-enforced subscription profiles (§5.4); virtualised tree, worst-offender list, server rollups; new SIM-48A fleet overview. |
| FE-19 | Multiple runs/ensembles in shell? | One run per workspace session; compare = two sessions; no global singleton clock/connection/cursor in client — architectural constraint. |
| FE-20 | Demo vs deployed frontend? | Identical transport/auth code path over localhost; seeded demo role allowed, bypass never. |

Frontend architecture (layering is the recommendation, framework interchangeable): server authoritative; browser holds SessionStore + columnar FrameStore (typed-array ring buffers, *never* in React/framework state for telemetry) + TimelineController + ephemeral UIStore; views subscribe by narrow selectors (panels ≤5 Hz, canvas dirty-only, schematic transforms, map/3D instanced from the same store). One WS per session (batched columnar delta frames; binary formats only if SIM-62 measurements demand); REST for snapshot-on-join/history windows/registry. Rendering budgets (frame ≤8 ms avg on reference HW with 50-turbine overview + detail open; zero unbounded queues; memory bounded by ring sizing) become SIM-62 pass/fail criteria. All labels/units/ranges/limits generated from manifest/template; packs supply curation only.
