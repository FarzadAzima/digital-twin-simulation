# Simulation-Based Digital Twin — Detailed Implementation Task List

## 1. Purpose and scope

Build a reusable **multi-domain digital twin platform for simulated assets**, not real assets.

There is no connection to physical turbines, dams, PLCs or SCADA systems. A physics/event simulator acts as the surrogate physical world. The digital twin mirrors the simulated asset in real time, receives synthetic measurements, sends simulated operator commands back to the simulator, records the complete run, and supports replay, what-if analysis, fault injection and role-based visualisation.

The same platform must support different asset domains through pluggable simulation/twin packs, for example:

- Wind farm / wind turbine
- Dam and hydroelectric plant
- Substation, pump, factory system or another asset added later

### Core principle

| Concept | Meaning in this project |
|---|---|
| Simulated physical asset | The simulator containing the physics, internal true state, environment and actuator behaviour |
| Digital twin | The versioned digital representation containing identity, structure, metadata, observed state, calculated state, history, events and commands |
| True state | Hidden simulator variables representing physical reality inside the simulation |
| Observed state | Sensor values after noise, bias, drift, delay, quantisation and dropouts |
| Commanded state | Operator/controller setpoints sent from the twin/application to the simulated actuators |
| Run | One executable simulation instance with a scenario, seed, configuration, start time, outputs and lifecycle |
| Scenario | Versioned declarative definition of initial conditions, inputs, disturbances, faults and events |
| Domain pack | Reusable combination of twin template, physics model, sensors, actuators, faults, KPIs, alarms and views for one asset type |

### Conceptual architecture

```text
                 ┌──────────────────────────────────────────────┐
                 │              Scenario / Experiment           │
                 │  Initial state • disturbances • faults       │
                 │  Seed • duration • speed • parameters        │
                 └──────────────────┬───────────────────────────┘
                                    │
┌───────────────────────────────────▼───────────────────────────────────┐
│                      SIMULATED PHYSICAL WORLD                         │
│                                                                       │
│ Environment ──► Physics model ──► True state ──► Sensor models ──┐    │
│      ▲                ▲                                            │    │
│      │                │ Actuators                                  ▼    │
│ Disturbances      Commands                              Synthetic telemetry
└──────▲────────────────┘                                            │
       │                                                             │
       │ commands / setpoints                               state deltas
       │                                                             │
┌──────┴─────────────────────────┐        ┌────────────────▼─────────┐
│ Twin application / operator    │        │       DIGITAL TWIN       │
│                                ├───────►│ Identity • topology      │
│ Role views • alarms • KPIs     │ events │ Observed/calculated      │
│ Scenario control • replay      │        │ state • history • graph  │
└────────────────────────────────┘        └──────────────────────────┘
                                    │
                         Recording / replay / reports
```

### Important design rules

1. **The simulator owns physics truth.** The twin must not confuse internal simulator variables with sensor observations.
2. **Every value carries simulation time**, not only wall-clock time. Runs may be paused, accelerated, replayed or branched.
3. **Every run is reproducible.** Seed, scenario version, model version, parameters and input events must be recorded.
4. **Domain behaviour is pluggable.** Wind, dam and future packs must not require changes to the twin core.
5. **Commands form a closed loop.** A twin command is validated, transmitted to a simulated actuator, acknowledged/rejected, and its physical effect becomes visible through telemetry.
6. **Ground truth and detected faults are separate.** Fault-injection truth is retained for evaluation but not automatically exposed as an operational alarm.
7. **Support multi-rate data.** Fast internal simulation may run at milliseconds while twin telemetry is sampled at slower operational rates.
8. **Multiple simultaneous runs** with the same template but different scenarios/seeds must be isolated.

### Suggested delivery milestones

| Milestone | Result |
|---|---|
| M0 | Scope, roles, fidelity targets and architecture approved |
| M1 | Mock simulator synchronised end-to-end with the twin |
| M2 | Generic simulation runtime, scenarios, recording and replay working |
| M3 | Wind turbine simulation/twin pack working |
| M4 | Dam/hydro simulation/twin pack working |
| M5 | Scenario branching, fault injection and experiment comparison working |
| M6 | Operator, engineering, maintenance and management views working |
| M7 | Validation, performance testing and pilot demonstration completed |

---

# 2. Detailed tasks

## Phase 0 — Scope, use cases and fidelity definition

### SIM-01 — Define the simulation-twin purpose and primary use cases

**Objective:** Establish why the simulation-based twin is being built and prevent it from becoming an unfocused collection of features.

**Detailed work:** Interview or workshop with the intended users. Separate the primary use cases: concept demonstration, operator training, engineering what-if studies, design verification, fault-response training, production forecasting research, synthetic-data generation and sales/demo scenarios. For each use case, define the actors, decisions supported, required fidelity, maximum acceptable run time and the evidence that the result is useful. Explicitly document excluded scope, especially real SCADA/PLC connectivity, real-time control of physical equipment, safety certification and guaranteed physical accuracy beyond the selected model assumptions.

**Deliverables:** Use-case catalogue, scope statement, assumptions and exclusions list.

**Acceptance criteria:** Every later feature traces to at least one approved use case; excluded real-asset functionality is clearly recorded.

**Depends on:** None. **Complexity:** M (3–5 days).

---

### SIM-02 — Define asset archetypes and simulation boundaries

**Objective:** Define which simulated assets and subsystems are included in the first release.

**Detailed work:** Define hierarchy templates for a generic site and the initial domain examples. For wind, decide whether the pack includes one turbine, a full farm, rotor/drivetrain/generator, pitch/yaw systems, electrical export and grid behaviour. For dams, decide whether it includes reservoir, dam structure, spillway, gates, penstock, hydro turbine, generator, downstream river and flood routing. Identify components represented physically, represented only as signals, represented as metadata, or excluded. Record environmental boundaries such as wind field, inflow hydrograph, grid voltage/frequency and ambient conditions.

**Deliverables:** Asset archetype catalogue, component boundary matrix, included/excluded subsystem list.

**Acceptance criteria:** Wind and dam boundaries are unambiguous enough for two developers to implement the same first model.

**Depends on:** SIM-01. **Complexity:** M (3–5 days).

---

### SIM-03 — Define simulation fidelity levels and accuracy targets

**Objective:** Prevent over-engineering by assigning each subsystem a justified fidelity level.

**Detailed work:** Define at least four levels: L0 scripted/kinematic animation, L1 reduced-order engineering model, L2 physics-based dynamic model, and L3 coupled/co-simulation model. Assign a level to each component and output. For each important signal, define expected unit, range, resolution, update rate and acceptable error against analytical or reference-model results. Identify which outputs only need plausible behaviour for demonstrations and which need quantitatively defensible behaviour for engineering studies.

**Deliverables:** Fidelity matrix, signal accuracy/range specification, model-assumption register.

**Acceptance criteria:** No component is implemented at high fidelity without a documented reason; all major signals have units, ranges and tolerances.

**Depends on:** SIM-02. **Complexity:** M (3–5 days).

---

### SIM-04 — Define user roles and role-specific tasks

**Objective:** Design one twin with different projections for different users rather than separate applications per role.

**Detailed work:** Define at least simulation operator/trainee, instructor, simulation engineer, domain engineer, maintenance/health specialist, manager/viewer and administrator. For each role, document permitted actions: start/pause/reset a run, edit a scenario, inject a fault, send a command, branch a checkpoint, export data or merely observe. Define the information each role needs first, secondary details available by drill-down, alarm acknowledgement rights and whether hidden ground-truth/fault information may be shown.

**Deliverables:** Role/persona catalogue, permission matrix, role task flows.

**Acceptance criteria:** Every screen and command in later tasks has an owning role and an authorisation rule.

**Depends on:** SIM-01. **Complexity:** S–M (2–4 days).

---

### SIM-05 — Create reference scenarios and golden demonstration cases

**Objective:** Create concrete end-to-end examples that drive architecture and testing.

**Detailed work:** Define a small set of mandatory scenarios, for example: normal wind-turbine operation in rising wind; turbine bearing degradation; pitch actuator stuck during a gust; loss of grid; normal dam operation following a rising inflow; spillway gate stuck; increased seepage; turbine cavitation risk; and a flood-level emergency. For each scenario, specify initial state, inputs over time, expected signals, expected alarms, expected operator decisions and final KPI outcomes. These become acceptance demos and regression tests.

**Deliverables:** Reference scenario catalogue with expected behaviour and KPI outcomes.

**Acceptance criteria:** Each reference scenario can be executed and judged pass/fail without relying on subjective visual inspection.

**Depends on:** SIM-02, SIM-03. **Complexity:** M (4–6 days).

---

### SIM-06 — Establish engineering assumptions, limitations and terminology

**Objective:** Make the limits of the simulated twin explicit and consistent across technical and user documentation.

**Detailed work:** Define standard terms for asset, component, signal, true state, observed state, command, scenario, run, snapshot, checkpoint, branch, fault, disturbance and experiment. Record modelling assumptions such as lumped rather than spatially distributed flow, rigid rather than flexible blades, simplified reservoir geometry, fixed-step integration, or omitted weather/grid effects. Define how uncertainty, simplification and invalid operating regions are displayed to users.

**Deliverables:** Glossary, assumptions/limitations register, naming and unit conventions.

**Acceptance criteria:** All templates, APIs, UI labels and reports use the same terminology and SI/unit conventions.

**Depends on:** SIM-01–SIM-03. **Complexity:** S (1–3 days).

---

## Phase 1 — Architecture and canonical twin/simulation model

### SIM-07 — Design the logical and deployment architecture

**Objective:** Define the components and communications needed between simulator, twin, storage, scenario services and applications.

**Detailed work:** Produce logical and deployment diagrams showing the simulation runtime, twin runtime, template registry, scenario service, event/message layer, time-series/event storage, alarm/KPI services, user interfaces and optional 3D/GIS clients. Define which components run in the same process for a lightweight local demo and which are separable services for parallel runs. Include failure boundaries: a crashed simulation instance must not corrupt another run or the twin registry.

**Deliverables:** Architecture description, component diagram, deployment profiles for local/demo and multi-run server use.

**Acceptance criteria:** A developer can identify where physics, twin state, history and presentation logic belong without circular dependencies.

**Depends on:** SIM-01–SIM-05. **Complexity:** M (4–6 days).

---

### SIM-08 — Define the canonical asset ontology and relationship model

**Objective:** Create one hierarchy/relationship language usable by wind, dam and future domains.

**Detailed work:** Define entity types such as Site, System, Asset, Subsystem, Component, Sensor, Actuator, Signal and Environment. Define relationship types including `contains`, `connectedTo`, `flowsInto`, `drives`, `measures`, `controls`, `supplies`, `locatedAt` and `dependsOn`. Allow a turbine electrical connection, a gearbox mechanical connection and a dam-to-downstream flow connection to use the same graph mechanism with domain-specific relationship types. Include spatial position where relevant.

**Deliverables:** Ontology specification, relationship catalogue, example wind and dam graphs.

**Acceptance criteria:** Both example assets can be represented without inventing incompatible structures.

**Depends on:** SIM-02. **Complexity:** M (4–6 days).

---

### SIM-09 — Define the versioned twin-template schema

**Objective:** Allow many simulated asset instances to be generated from reusable, versioned templates.

**Detailed work:** Specify the template schema for asset type, version, hierarchy, components, signals, actuators, relationships, units, valid ranges, default parameters and domain-pack references. Support template validation, publication, deprecation and cloning. A template change must create a new version rather than silently changing assets used by previous runs. Define how an instantiation overrides names, IDs, parameters and initial values while preserving the template structure.

**Deliverables:** Template schema, validation rules, versioning policy, example templates.

**Acceptance criteria:** An invalid template is rejected with specific errors; an old run remains reproducible after a new template version is published.

**Depends on:** SIM-08. **Complexity:** L (5–8 days).

---

### SIM-10 — Classify every property by data behaviour

**Objective:** Separate physical truth, measurements, commands and calculations so the twin does not create false precision.

**Detailed work:** Classify each property as static metadata, simulation parameter, hidden true state, observed sensor signal, actuator feedback, commanded setpoint, calculated KPI, event/alarm state or user annotation. For each property define source, unit, sampling behaviour, quality flag and whether it may be shown to each role. Example: true bearing temperature may exist in the simulator, while the twin normally shows the noisy temperature sensor used by the operator; the engineer view may optionally expose true state for model debugging.

**Deliverables:** Property taxonomy and complete signal classification for the first domain packs.

**Acceptance criteria:** No UI/API field is ambiguous about whether it is measured, simulated truth, commanded or calculated.

**Depends on:** SIM-03, SIM-09. **Complexity:** M (3–5 days).

---

### SIM-11 — Define the simulator-to-twin adapter contract

**Objective:** Decouple physics implementations from the twin so domain simulators can be replaced or mocked.

**Detailed work:** Specify a language-neutral adapter interface with operations such as `initialise(config)`, `step(dt)`, `setParameters()`, `applyCommand()`, `getObservedSignals()`, `getTrueState(debug)`, `snapshot()`, `restore(snapshot)`, `scheduleFault()` and `reset(seed)`. Define error behaviour, unsupported-operation handling and version negotiation. The adapter must expose simulation tick, simulation time, run ID and sequence numbers with every output. Provide a trivial scripted adapter for UI development before real physics exists.

**Deliverables:** Adapter API specification, interface skeleton, mock/scripted adapter.

**Acceptance criteria:** The twin can run against the mock adapter and later against a physics adapter without changing its public API.

**Depends on:** SIM-07, SIM-09. **Complexity:** L (5–8 days).

---

### SIM-12 — Design simulation-time management

**Objective:** Make time behaviour deterministic and understandable when runs are paused, accelerated, replayed or branched.

**Detailed work:** Define simulation time, tick index, fixed-step duration and wall-clock execution time as separate values. Specify speed factors such as 0.1×, 0.25×, 1×, 4×, 10× and 60×, pause, single-step, reset and fast-forward-to-end. Support multi-rate subsystems: fast physics substeps, slower sensor sampling and slower KPI aggregation. Define how scheduled faults/disturbances trigger by simulation time and how commands received between ticks are queued and applied at a defined tick boundary.

**Deliverables:** Simulation clock specification, tick/multi-rate design, command application timing rules.

**Acceptance criteria:** The same scenario, seed and commands produce the same tick sequence and outputs within the defined numerical tolerance.

**Depends on:** SIM-11. **Complexity:** L (5–8 days).

---

### SIM-13 — Design deterministic random-number handling

**Objective:** Make stochastic wind, inflow, sensor noise and random faults reproducible.

**Detailed work:** Use a seeded random-number generator with independent streams per run and subsystem so adding a sensor does not silently change the wind sequence. Record master seed, stream seeds, scenario seed overrides and any user actions that consume randomness. Define deterministic mode for regression tests and non-deterministic/live mode for exploratory demos. Document floating-point and parallel-execution effects that may prevent bit-identical results across machines.

**Deliverables:** RNG specification, seed record format, deterministic-test procedure.

**Acceptance criteria:** Repeating a run with the same configuration and command schedule reproduces stochastic inputs within tolerance.

**Depends on:** SIM-12. **Complexity:** M (3–5 days).

---

### SIM-14 — Design run-centric data architecture and provenance

**Objective:** Ensure telemetry, commands, scenarios and results can always be traced to the exact run that produced them.

**Detailed work:** Design storage entities for Template, Scenario, Run, Snapshot, SignalSample, Command, Event, Alarm, FaultInjection, Artifact and UserAction. Every telemetry record must include run ID, asset/component ID, signal ID, simulation time, tick, sequence, value, unit and quality. Store the complete run manifest: scenario version, template version, simulator/model version, parameters, seed, code/configuration hash and user actions. Support retaining raw samples, downsampled history and final result artifacts according to configurable retention rules.

**Deliverables:** Data model, storage design, run-manifest format, retention policy.

**Acceptance criteria:** Any chart or KPI can be traced to its run, model version, scenario and source signals.

**Depends on:** SIM-09–SIM-13. **Complexity:** L (5–8 days).

---

### SIM-15 — Design APIs, events and schemas

**Objective:** Define stable communication between simulator, twin core, services and interfaces.

**Detailed work:** Specify REST/WebSocket or equivalent APIs and publish/subscribe topics for state deltas, full snapshots, alarms, commands, acknowledgements, lifecycle changes and simulation-clock updates. Define schemas for `StatePatch`, `CommandRequest`, `CommandResult`, `AlarmEvent`, `RunLifecycleEvent` and `ScenarioDefinition`. Include run ID, asset ID, simulation timestamp, tick, sequence number, schema version and correlation ID in every message. Define idempotency keys so a duplicated command cannot be applied twice.

**Deliverables:** API specification, message/event catalogue, schema registry and examples.

**Acceptance criteria:** Duplicate, delayed or out-of-order simulated messages are detectable and do not corrupt twin state.

**Depends on:** SIM-11, SIM-14. **Complexity:** M (4–6 days).

---

## Phase 2 — Generic simulation engine

### SIM-16 — Build the simulation runtime and run lifecycle

**Objective:** Execute, control and isolate simulated asset instances.

**Detailed work:** Implement a runtime that creates instances from a template/scenario pair and manages lifecycle states: `CREATED`, `CONFIGURED`, `READY`, `RUNNING`, `PAUSED`, `COMPLETED`, `FAILED` and `ABORTED`. Support start, pause, resume, step, set speed, reset, abort and natural completion at scenario end. Enforce valid transitions, isolate instances in separate contexts/processes where required, and publish lifecycle events. Handle simulator exceptions by preserving the last valid state and recording the diagnostic instead of keeping the twin in a falsely running state.

**Deliverables:** Simulation runtime, lifecycle state machine, run-control API and UI controls.

**Acceptance criteria:** Multiple runs can operate concurrently; pausing or crashing one run does not affect the others.

**Depends on:** SIM-11, SIM-12, SIM-15. **Complexity:** L (6–10 days).

---

### SIM-17 — Implement the generic physics/kernel layer

**Objective:** Provide reusable numerical machinery so domain packs contain equations and parameters rather than unrelated solver code.

**Detailed work:** Select or implement support for fixed-step integration, variable-step integration where justified, algebraic calculations, discrete-event transitions and state-machine behaviour. Define solver tolerances, maximum step subdivision, algebraic-loop handling and failure detection for invalid states such as negative reservoir volume or impossible rotor speed. Include first-order lag, integrator, gain, limiter, dead zone, rate limiter, transport delay, lookup table and hysteresis blocks if a block-library approach is selected.

**Deliverables:** Physics kernel or validated modelling-library integration, solver configuration, invalid-state handling.

**Acceptance criteria:** Simple analytical test systems match known solutions within tolerance and fail safely outside valid ranges.

**Depends on:** SIM-12. **Complexity:** L (6–10 days).

---

### SIM-18 — Build reusable generic component models

**Objective:** Reduce duplication across wind, dam and future packs.

**Detailed work:** Implement generic component models such as tank/reservoir, valve/gate, pipe/channel, rotating inertia, motor/generator, thermal mass, electrical source/load, controller, switch/breaker and environment source. Each component must have parameters, inputs/outputs, initial state, valid ranges, snapshot/restore support and unit metadata. A component model should expose its internal state for checkpointing but only expose operationally appropriate signals through the twin.

**Deliverables:** Generic component library with documentation and unit tests.

**Acceptance criteria:** The same reservoir/valve or inertia/generator components can be reused in prototyping both a dam and a non-dam examples without code copying.

**Depends on:** SIM-17. **Complexity:** L (6–10 days).

---

### SIM-19 — Implement the sensor/measurement layer

**Objective:** Convert hidden simulated truth into realistic observed telemetry.

**Detailed work:** For each sensor define measured true variable, sample period, range, resolution, quantisation, bias, gain error, noise standard deviation, drift rate, first-order sensor lag, transport delay, timestamp jitter and dropout probability. Support stuck-at, out-of-range, spike and missing-value quality flags. Sensor models must use independent seeded RNG streams. Engineering/debug views may expose true values, but operator views must use observed values by default.

**Deliverables:** Sensor-model framework, sensor definitions for initial packs, quality-flag rules.

**Acceptance criteria:** With noise/drift disabled the observed value equals truth; with settings enabled its statistical error matches specification.

**Depends on:** SIM-13, SIM-17. **Complexity:** M (4–7 days).

---

### SIM-20 — Implement actuators, controllers and simulated command effects

**Objective:** Model how twin commands affect the simulated world realistically.

**Detailed work:** Define actuators such as pitch/yaw drives, brake, generator setpoint, breaker, spillway gate, turbine guide vane and discharge control. Model command acknowledgement, rejection, rate limits, travel time, dead time, saturation, stiction/backlash where relevant, partial failure and feedback signals. Add simple local controllers inside the simulator where appropriate — for example turbine speed/power control or reservoir-level control — so the twin is not manually issuing every low-level physics input. Enforce limits and interlocks inside the simulator even if the UI sends an invalid command.

**Deliverables:** Actuator/controller framework, command validation rules, feedback signals.

**Acceptance criteria:** An out-of-limit command is rejected or clamped predictably; an accepted command produces the expected delayed physical response and feedback.

**Depends on:** SIM-11, SIM-15. **Complexity:** L (6–10 days).

---

### SIM-21 — Implement environment and disturbance generators

**Objective:** Supply realistic time-varying inputs to simulated assets.

**Detailed work:** Implement generators for deterministic profiles and stochastic processes: time-series import, step/ramp/sine profiles, turbulence-like wind, gusts, inflow hydrographs, rainfall-driven inflow, ambient temperature, grid frequency/voltage variation and operational schedules. Each generator must be scenario-configurable, seedable and recordable. Support composition, such as base wind plus gust plus turbulence, and clipping to valid ranges. Generated boundary inputs used during a run must be stored so replay can reproduce them.

**Deliverables:** Disturbance-generator library, profile file format, example wind and inflow profiles.

**Acceptance criteria:** A recorded disturbance profile replays identically in a new run with the same seed/configuration.

**Depends on:** SIM-13, SIM-14. **Complexity:** M (4–7 days).

---

### SIM-22 — Implement fault and degradation injection

**Objective:** Allow controlled faults to be introduced into the simulation in a repeatable and measurable way.

**Detailed work:** Build a fault-plugin framework where a fault targets a component/signal, has severity, start simulation time or trigger condition, ramp behaviour, duration and recovery behaviour. Support generic faults such as bias, drift, stuck value, dropout, increased friction, reduced efficiency, leakage, overheating, actuator slowness and complete failure. Record fault truth separately from twin detection. Support scheduled faults in scenarios and manual instructor injection during a live run. Every injection, modification and removal must be audit-logged with simulation time and actor.

**Deliverables:** Fault-injection framework, initial generic fault catalogue, injection API/UI.

**Acceptance criteria:** The same fault schedule and seed produce the same physical effect; the twin alarm system does not receive hidden fault truth unless explicitly authorised.

**Depends on:** SIM-16, SIM-19, SIM-20. **Complexity:** L (6–10 days).

---

### SIM-23 — Implement snapshots, checkpoints, restore and branching

**Objective:** Enable pause-point save/load and what-if branching from an identical simulated state.

**Detailed work:** Serialise complete simulator state, including physics state, controller state, actuator position, RNG stream positions, disturbance-generator state, scheduled future faults/events, simulation tick/time and pending command queue. Define snapshot format/version and integrity checks. Restore must reproduce future evolution when given the same subsequent inputs. Branching copies a checkpoint into a new run lineage with a link to its parent and records parameter/command differences.

**Deliverables:** Snapshot/checkpoint service, branch creation API, snapshot compatibility rules.

**Acceptance criteria:** Run to time T, snapshot, continue with input A; restore and continue with input A again gives the same result. Restore and continue with input B creates a divergent branch.

**Depends on:** SIM-14, SIM-16. **Complexity:** L (6–10 days).

---

### SIM-24 — Implement event scheduling inside the simulation

**Objective:** Automate scenario events at exact simulation times or trigger conditions.

**Detailed work:** Support scheduled parameter changes, disturbance changes, fault start/end, maintenance actions, sensor failures, grid events, flood-wave arrival and operator prompts. Events may trigger by absolute simulation time, elapsed run time, threshold crossing or another event. Define ordering when multiple events occur on the same tick. Scenario events must be distinguishable from user commands in the audit/history record.

**Deliverables:** Simulation event scheduler, trigger-condition support, event audit log.

**Acceptance criteria:** All simultaneous events execute in deterministic documented order and are visible in run replay.

**Depends on:** SIM-12, SIM-22. **Complexity:** M (4–7 days).

---

## Phase 3 — Domain simulation packs

### SIM-25 — Implement the generic/mock simulator pack

**Objective:** Provide a lightweight simulated asset before detailed physics is available.

**Detailed work:** Build a scripted simulator that follows scenario profiles and simple relationships, such as level rising with inflow minus outflow or power following an approximate wind curve. It must implement the full adapter contract, sensors, commands, faults, snapshots and lifecycle. This pack supports early twin/UI development, demonstrations and regression tests without waiting for full physics models.

**Deliverables:** Mock/generic simulator adapter and example scenarios.

**Acceptance criteria:** The complete twin workflow works end-to-end using only the mock simulated asset.

**Depends on:** SIM-11, SIM-16. **Complexity:** M (3–6 days).

---

### SIM-26 — Implement the wind-turbine physics pack — core operating model

**Objective:** Simulate a wind turbine from wind input to electrical power with defensible steady and dynamic behaviour.

**Detailed work:** Model wind speed at rotor, air density, rotor radius, tip-speed ratio, power/coefficiency curve, rated/cut-in/cut-out regions, rotor inertia, drivetrain/generator losses, electrical power output and pitch control. Add yaw alignment error and its effect on captured power. Model operating state transitions such as parked, starting, generating, curtailed, fault-stop and emergency-stop. Include optional farm-level aggregation and simplified wake deficit where the scenario requires multiple turbines.

**Deliverables:** Wind-turbine physics model, parameter set, operating-state machine, reference test cases.

**Acceptance criteria:** Steady-state power matches the defined power curve; gusts produce plausible inertial/power transients; cut-out and restart behaviour follow specification.

**Depends on:** SIM-17–SIM-21. **Complexity:** L (8–12 days).

---

### SIM-27 — Implement wind-turbine sensors, actuators, faults and KPIs

**Objective:** Complete the operational wind pack beyond rotor physics.

**Detailed work:** Add sensors for wind speed/direction, rotor/generator speed, power, pitch/yaw position, nacelle vibration, gearbox/generator/bearing temperatures, brake state and grid status. Add pitch, yaw, brake and power-setpoint actuators. Implement faults including bearing degradation, gearbox overheating, blade imbalance/icing approximation, pitch actuator stuck/slow, yaw misalignment, anemometer drift, vibration-sensor dropout and grid loss. Calculate KPIs including power, capacity factor for the run, availability, energy produced, downtime by cause, alarm counts and health indicators.

**Deliverables:** Wind sensor/actuator definitions, fault catalogue, KPI definitions, alarm thresholds.

**Acceptance criteria:** Each injected fault creates a distinguishable signal pattern and the expected KPI/alarm behaviour.

**Depends on:** SIM-19, SIM-20, SIM-22, SIM-26. **Complexity:** L (7–10 days).

---

### SIM-28 — Implement the dam/hydro physics pack — water and energy model

**Objective:** Simulate reservoir level, discharge and hydro generation using mass balance.

**Detailed work:** Model reservoir storage/level relation, inflow, evaporation/seepage losses if selected, turbine discharge, spillway discharge, gate opening, penstock/head, turbine efficiency, generator output, downstream level and simplified routing delay. Implement gate discharge relations and turbine operating limits. Add wet/dry inflow profiles, flood hydrographs, downstream constraints and reservoir operating rules such as minimum/maximum level and environmental release. Ensure water balance closes: change in storage equals inflow minus all outflows and losses.

**Deliverables:** Dam/hydro physics model, reservoir parameter set, operating-rule definitions, mass-balance tests.

**Acceptance criteria:** A no-outflow test raises level at the analytically expected rate; generation responds plausibly to head, flow and efficiency.

**Depends on:** SIM-17, SIM-18, SIM-21. **Complexity:** L (8–12 days).

---

### SIM-29 — Implement dam sensors, actuators, faults, alarms and safety KPIs

**Objective:** Complete the operational dam pack beyond water balance.

**Detailed work:** Add sensors for reservoir/downstream level, inflow/outflow, gate position, turbine flow/power/vibration, pressure/piezometer level, seepage flow, displacement and rainfall. Add gate/spillway/turbine-unit actuators. Implement faults such as gate stuck/slow, leakage/seepage increase, sensor drift/dropout, turbine cavitation risk, sediment-related efficiency loss, excessive vibration and flood inflow exceeding discharge capacity. Implement safety-relevant threshold logic for high/low reservoir level, freeboard margin, discharge capacity, seepage trend and rate of level rise. Label all such outputs as simulation/training aids, not operational safety certification.

**Deliverables:** Dam sensor/actuator definitions, fault catalogue, safety KPI/alarm definitions.

**Acceptance criteria:** A rising-inflow scenario produces the correct level/discharge sequence; gate faults measurably reduce controllable discharge.

**Depends on:** SIM-19, SIM-20, SIM-22, SIM-28. **Complexity:** L (7–10 days).

---

### SIM-30 — Implement multi-asset and interconnected-system packs

**Objective:** Demonstrate that the twin core handles interacting simulated assets, not only isolated components.

**Detailed work:** Implement at least one interacting example per initial domain. For wind, simulate a farm of several turbines with shared wind field, optional wakes and aggregate export to a simplified grid. For hydro, simulate cascaded reservoirs/dams where upstream discharge becomes downstream inflow after a delay, plus shared downstream constraints. Generalise topology so electrical, mechanical, hydraulic and dependency links remain traversable in the twin graph.

**Deliverables:** Wind-farm pack, cascaded-dam pack, topology examples and aggregate KPIs.

**Acceptance criteria:** Changing an upstream asset/target changes downstream response; farm KPIs reconcile with individual turbine outputs.

**Depends on:** SIM-26–SIM-29. **Complexity:** L (7–12 days).

---

## Phase 4 — Digital twin core

### SIM-31 — Build the template and simulated-asset registry

**Objective:** Manage reusable templates and the actual simulated asset instances created from them.

**Detailed work:** Implement CRUD and lifecycle operations for templates and instances: create draft, validate, publish, instantiate, clone, rename, archive and retire. Instantiation generates stable IDs for the asset and all children/components/sensors/actuators. Support generating a single turbine and a fleet, or one dam and a cascade, from parameters. Registry data is separate from run data: the same registered simulated asset can participate in many runs over time.

**Deliverables:** Registry service/API, instance-generation tooling, published wind and dam templates.

**Acceptance criteria:** Cloning an instance creates independent IDs and parameters; archived templates cannot be used for new runs but remain available for old-run interpretation.

**Depends on:** SIM-09, SIM-14. **Complexity:** M (5–8 days).

---

### SIM-32 — Build the twin state/shadow service

**Objective:** Maintain the current twin view of each simulated asset during a run.

**Detailed work:** Store current observed signals, actuator feedback, commanded setpoints, calculated KPIs, operating mode, quality flags, last simulation tick/time and data staleness. Apply state patches idempotently using run ID, tick and sequence. Distinguish `NO_DATA`, `GOOD`, `SUSPECT`, `STALE`, `DROPPED_OUT`, `OUT_OF_RANGE` and `SIMULATOR_DISCONNECTED`. Full snapshots periodically reconcile deltas so a missed message does not permanently corrupt state.

**Deliverables:** Twin state service, state-patch handling, quality/staleness logic, current-state API.

**Acceptance criteria:** If a delta is dropped in testing, the next snapshot restores exact simulator-observed state; stale values are visibly flagged.

**Depends on:** SIM-15, SIM-31. **Complexity:** L (6–10 days).

---

### SIM-33 — Implement simulator-to-twin synchronisation

**Objective:** Continuously mirror simulated observed state into the twin without overwhelming storage or the UI.

**Detailed work:** Subscribe to simulator output and convert true/internal outputs into twin messages according to the template. Apply sampling/decimation rules per signal, batch high-frequency signals, preserve event timing, and include tick/sequence/timestamp/quality. Support delta updates for efficiency and full-state snapshots for joining/recovery. Measure synchronisation lag in both ticks and wall time. Ensure a late subscriber can receive the current snapshot and then continue with deltas.

**Deliverables:** Synchronisation service, sampling/decimation configuration, lag metrics.

**Acceptance criteria:** The twin state matches the simulator’s observed output at the same tick; a newly connected client receives a consistent snapshot.

**Depends on:** SIM-16, SIM-19, SIM-32. **Complexity:** L (6–10 days).

---

### SIM-34 — Implement twin-to-simulator command synchronisation

**Objective:** Implement the closed loop from user/controller action to simulated physical response.

**Detailed work:** Accept command requests only for authorised roles and valid run states. Validate asset/component, target setpoint, units, range, command expiry and idempotency key. Convert UI intent into actuator commands, queue them for the next defined tick boundary, publish request/accepted/rejected/applied/completed events, and update commanded state only after simulator acknowledgement. Prevent command loops by distinguishing operator commands from simulator-generated feedback. Record actor, rationale/note, simulation time and wall time for every command.

**Deliverables:** Command service, acknowledgement lifecycle, UI command tracking, audit trail.

**Acceptance criteria:** A duplicated command applies once; a rejected command does not change commanded state; an accepted gate/pitch command causes the modelled physical response.

**Depends on:** SIM-20, SIM-32. **Complexity:** L (6–10 days).

---

### SIM-35 — Implement the twin relationship/graph service

**Objective:** Let applications navigate simulated assets by hierarchy and functional relationships.

**Detailed work:** Store parent/child hierarchy and typed connections between components. Support queries such as children of a turbine, sensors measuring a bearing, upstream/downstream dams, components affected by a fault, and all assets contributing to a farm/site KPI. Graph changes are template-driven and versioned; runtime state does not rewrite topology unless a scenario explicitly models a switching/topology event.

**Deliverables:** Graph service/API, hierarchy and dependency queries, visual graph data endpoint.

**Acceptance criteria:** Wind and dam examples return correct hierarchy, measurement and flow/electrical dependency traversals.

**Depends on:** SIM-08, SIM-31. **Complexity:** M (4–7 days).

---

### SIM-36 — Implement historical twin and time-travel queries

**Objective:** Reconstruct what the twin showed at any simulation time.

**Detailed work:** Store time-series samples and event records keyed by run and simulation time. Support queries for the latest value, value at time T, interval series, state snapshot at T, events in interval and KPI at T. Implement timeline cursor semantics: selecting T returns the last known value at or before T plus its quality and age. For high-frequency signals, store raw data for a configurable window and downsampled data for long runs. Time-travel must work for completed runs and for the recorded portion of a live/paused run.

**Deliverables:** History/time-travel API, downsampling policy, playback data service.

**Acceptance criteria:** Querying a completed run at multiple times reproduces the same values that were displayed live at those times.

**Depends on:** SIM-14, SIM-32. **Complexity:** L (6–10 days).

---

### SIM-37 — Implement calculated properties, KPIs and derived alarms

**Objective:** Compute operational indicators consistently during live runs and replay.

**Detailed work:** Implement a formula/KPI engine over twin signals with units, window definitions, validity rules and handling of missing/stale input. Examples include wind energy/availability, drivetrain temperature rise, dam freeboard, net reservoir trend, discharge capacity margin, efficiency and run production totals. KPIs must specify whether they are instantaneous, rolling-window or cumulative-from-run-start. Version formulas so historical runs retain the definition used at execution, while replay can optionally recalculate with a newer definition for comparison.

**Deliverables:** KPI/formula service, initial wind and dam KPI catalogue, unit/quality propagation rules.

**Acceptance criteria:** KPI results from live execution and offline replay match when using the same formula version and input data.

**Depends on:** SIM-14, SIM-36. **Complexity:** M (5–8 days).

---

### SIM-38 — Implement alarm, event and diagnostic detection

**Objective:** Detect noteworthy simulated behaviour from observed twin data without exposing hidden fault truth to normal operators.

**Detailed work:** Implement rule-based alarms with threshold, rate-of-change, duration/dead time, hysteresis, suppression and acknowledgement state. Correlate alarms to asset/component and related signals. Distinguish simulator events, sensor-quality events, command events, KPI threshold events and diagnostic inferences. Diagnostic rules may infer likely causes — for example rising bearing temperature plus rising vibration — but must label inference confidence and supporting evidence. Ground-truth fault records are available only to authorised engineering/instructor/debrief views.

**Deliverables:** Alarm/event engine, rule definitions for wind and dam packs, acknowledgement workflow.

**Acceptance criteria:** A seeded fault triggers the expected alarm after the specified delay; removing the condition clears it after hysteresis without flapping.

**Depends on:** SIM-22, SIM-32, SIM-37. **Complexity:** L (6–10 days).

---

## Phase 5 — Scenario, recording/replay and experiment management

### SIM-39 — Define the declarative scenario format

**Objective:** Make simulations repeatable, reviewable and shareable as versioned files.

**Detailed work:** Define a YAML/JSON scenario schema containing template reference/version, instance parameters, initial conditions, simulation duration, tick/speed settings, seed, disturbance profiles, scheduled events, fault schedule, sensor settings, actuator/controller settings, KPI/alarm overrides and expected outputs. Include schema validation, defaults, import/export, diffing and migration between scenario-format versions. A scenario must not contain credentials or machine-specific absolute paths.

**Deliverables:** Scenario schema, validator, example baseline/fault/emergency scenarios.

**Acceptance criteria:** Invalid scenarios fail before execution with field-level errors; a valid exported scenario imports identically on another machine.

**Depends on:** SIM-09, SIM-14, SIM-21–SIM-24. **Complexity:** M (4–7 days).

---

### SIM-40 — Build the scenario catalogue and scenario builder

**Objective:** Let non-programmers create and reuse simulations safely.

**Detailed work:** Provide a catalogue of approved scenario presets and a builder/editor for parameters, initial states, disturbance profiles, events and faults. Show a timeline of scheduled events, validate ranges against the template, warn about contradictory settings and provide copy/duplicate from an existing scenario. Advanced users may edit declarative text directly; the builder must round-trip without losing fields. Scenario ownership, version and approval status should be visible.

**Deliverables:** Scenario catalogue, builder UI or API workflow, preset library.

**Acceptance criteria:** A domain engineer can create the reference wind and dam scenarios through the builder without editing code.

**Depends on:** SIM-39. **Complexity:** L (6–10 days).

---

### SIM-41 — Implement recording and faithful replay

**Objective:** Preserve a run so it can be inspected repeatedly and deterministically re-executed.

**Detailed work:** Record scenario, parameters, seed, all boundary inputs, user commands with tick timing, fault injections, alarms, observed telemetry, lifecycle transitions and final KPIs. Support two replay modes: playback-only, which streams recorded twin data without recomputing physics; and re-simulation, which reruns the simulator with recorded inputs/commands to verify determinism or test a changed model version. Store replay speed independent of original recording speed.

**Deliverables:** Run recorder, playback mode, re-simulation mode, replay manifest.

**Acceptance criteria:** Playback reproduces charts/alarms exactly; re-simulation with the same model/seed/commands matches recorded outputs within tolerance.

**Depends on:** SIM-14, SIM-23, SIM-36. **Complexity:** L (6–10 days).

---

### SIM-42 — Implement experiment/run registry and lineage

**Objective:** Manage potentially many simulation executions and their relationships.

**Detailed work:** Register every run with scenario and template versions, simulator/model version, seed, creator, parent run/checkpoint, status, start/end simulation and wall times, outputs and artifacts. Support naming, tags, notes, search/filter, duplication and comparison selection. Lineage must show baseline → checkpoint branch → parameter change → result. Prevent accidental deletion of runs referenced by reports or comparisons; use retention/archive states instead.

**Deliverables:** Experiment/run registry, lineage graph data, search and lifecycle management.

**Acceptance criteria:** Any result can be opened and its full derivation followed back to scenario, seed, model version and parent checkpoint.

**Depends on:** SIM-31, SIM-39, SIM-41. **Complexity:** M (4–7 days).

---

### SIM-43 — Implement parallel runs, ensembles and parameter sweeps

**Objective:** Run multiple scenarios/seeds efficiently for studies and demonstrations.

**Detailed work:** Support batch submission of scenario variants, seed ensembles and parameter sweeps. Queue runs according to available CPU/workers, enforce resource limits, and allow cancellation. Aggregate results statistically where meaningful, such as mean/power percentiles or reservoir-level exceedance probability. Keep each ensemble member’s raw run isolated and link it to the batch definition. Handle partial failure without losing successful members.

**Deliverables:** Batch/ensemble executor, sweep definition format, aggregate-result service.

**Acceptance criteria:** A 20-member wind ensemble and a multi-seed dam inflow ensemble complete with isolated results and a correct summary.

**Depends on:** SIM-16, SIM-42. **Complexity:** L (7–10 days).

---

### SIM-44 — Implement what-if branching and run comparison

**Objective:** Let engineers answer “what changes if…?” from the same starting point.

**Detailed work:** From any checkpoint or recorded time, create a branch, modify parameters/commands/faults and execute. Comparison views must align runs by simulation time, overlay selected signals/KPIs, show absolute and percentage differences, and identify first divergence time. For divergent stochastic runs, warn when different seeds make direct point-by-point comparison misleading. Comparisons must preserve the identity and configuration of both runs.

**Deliverables:** Branch-from-checkpoint workflow, comparison API/UI, difference calculations.

**Acceptance criteria:** Two branches from the same checkpoint with identical remaining inputs produce identical futures; changing one parameter highlights the resulting divergence.

**Depends on:** SIM-23, SIM-41, SIM-42. **Complexity:** M (5–8 days).

---

### SIM-45 — Implement instructor/training mode

**Objective:** Support operator training where faults are hidden and actions are assessed.

**Detailed work:** Allow an instructor to prepare or live-inject faults, disturbances and scenario events without trainees seeing ground truth. Trainees receive the operator view, alarms and controls. Record trainee commands, acknowledgements, response times and scenario progression. Provide a debrief view comparing decisions to ground truth, expected procedure milestones and final outcomes. Roles must be enforced so a trainee cannot inspect hidden fault schedules or branch the instructor’s checkpoint unless authorised.

**Deliverables:** Instructor controls, trainee mode, assessment/debrief report data.

**Acceptance criteria:** A trainee cannot access hidden fault truth through the UI or API; the debrief reconstructs fault timing and trainee actions.

**Depends on:** SIM-04, SIM-22, SIM-38. **Complexity:** M (5–8 days).

---

## Phase 6 — Multi-role applications and visualisation

### SIM-46 — Build the common application shell and navigation

**Objective:** Provide a consistent workspace for assets, live runs, scenarios, experiments and replay.

**Detailed work:** Implement application layout with project/site navigation, asset hierarchy, run list, scenario catalogue, live-run workspace, replay/compare workspace and administration. The shell must make clear whether the user is viewing a live simulated run, a paused run, a replay, a branch or a completed experiment. Simulation-time controls and run status must be visible in all live views. Support deep links to a specific run, asset, signal and simulation time.

**Deliverables:** Application shell, navigation, run/status indicators, deep-link support.

**Acceptance criteria:** A user can move from a run to the relevant asset, signal, alarm and scenario in a few clicks without losing run/time context.

**Depends on:** SIM-31, SIM-42. **Complexity:** M (4–7 days).

---

### SIM-47 — Implement role-based access and view projection

**Objective:** Show each role the appropriate simulated-twin information and actions.

**Detailed work:** Implement authentication/authorisation integration at the application level and enforce the same rules in APIs. Operator view emphasises observed state, alarms and controls. Engineer view can expose parameters, true state and model diagnostics. Instructor view exposes fault injection and ground truth. Manager view is primarily read-only KPIs. Hide forbidden controls rather than merely disabling them where disclosure itself would be inappropriate. Log significant actions such as command issue, scenario edit, fault injection and export.

**Deliverables:** RBAC implementation, projection rules per role, audit log.

**Acceptance criteria:** Role-permission tests prove unauthorised commands, scenario edits and ground-truth access are rejected.

**Depends on:** SIM-04, SIM-15. **Complexity:** M (4–7 days).

---

### SIM-48 — Build the live operator console

**Objective:** Give operators a realistic, safe training/operations picture of the simulated asset.

**Detailed work:** Provide mimic/process diagrams or structured asset panels, current operating mode, key observed signals, actuator positions, active alarms, command controls, simulation clock and speed controls. Wind console should show wind, rotor/generator state, power, pitch/yaw, temperatures/vibration and stop/curtail controls. Dam console should show reservoir/downstream levels, inflow/outflow, gate positions, unit output, freeboard and discharge controls. Commands require confirmation where operationally significant and display request → accepted/rejected → applied feedback.

**Deliverables:** Operator console for wind and dam packs, command widgets, alarm banner/list.

**Acceptance criteria:** An operator can start, control, respond to a fault and shut down/curtail the simulated asset without engineering tools.

**Depends on:** SIM-34, SIM-38. **Complexity:** L (7–10 days).

---

### SIM-49 — Build engineering trending and model-inspection tools

**Objective:** Let engineers inspect signals, physics behaviour and model parameters.

**Detailed work:** Provide multi-signal charts aligned by simulation time, cursor values, delta readouts, event/alarm markers, formula/KPI overlays and optional true-vs-observed comparison. Allow signal selection from the asset graph, interval zoom, export of visible data and annotation of observations. Engineering panels expose scenario parameters, simulator state variables authorised for debugging, solver/tick information and data-quality flags. Charting must handle gaps/dropouts explicitly instead of silently interpolating them as valid measurements.

**Deliverables:** Trend/chart workspace, true-vs-observed comparison, annotations and data export.

**Acceptance criteria:** An engineer can diagnose a sensor drift by comparing observed, true and related process signals on one timeline.

**Depends on:** SIM-36, SIM-37. **Complexity:** L (6–10 days).

---

### SIM-50 — Build maintenance/health and diagnostic views

**Objective:** Present simulated degradation and probable faults in a maintenance-oriented way.

**Detailed work:** Show component health indicators derived from observed data, alarm history, fault progression, run time in abnormal states, recommended inspection/action text and linked signals. Simulated maintenance actions may be represented as scenario events — for example remove bearing fault after simulated repair time — but must not imply that a real work order was executed. Distinguish detected symptoms, diagnostic inference and instructor/engineering ground truth.

**Deliverables:** Health/diagnostic dashboard, component detail pages, maintenance-action simulation hooks.

**Acceptance criteria:** A bearing-degradation scenario shows worsening health before failure and links the inference to supporting signals.

**Depends on:** SIM-27, SIM-29, SIM-38. **Complexity:** M (5–8 days).

---

### SIM-51 — Build management/reporting views

**Objective:** Summarise simulated outcomes for non-technical decision-makers.

**Detailed work:** Provide run-level and batch-level KPI cards and charts: energy generated, availability, downtime, reservoir safety margins, flood peak, spill volume, alarms, scenario objective attainment and comparison against baseline. Show assumptions, scenario name, seed/model version and whether values are from a single run or ensemble statistics. Avoid presenting simulated results as predictions for a real asset without the scenario context.

**Deliverables:** Executive/run summary dashboard, baseline comparison, printable summary.

**Acceptance criteria:** A manager can understand the outcome and caveats of a run without opening engineering trends.

**Depends on:** SIM-37, SIM-44. **Complexity:** M (4–6 days).

---

### SIM-52 — Implement timeline playback and event synchronisation

**Objective:** Make historical simulation behaviour explorable as a coherent story.

**Detailed work:** Provide a playback timeline showing simulation time, run speed, events, alarms, commands, fault injections (where authorised), checkpoints and annotations. Play/pause, scrub, step to next/previous event and set replay speed. All charts, asset panels, maps/3D views and KPI readouts must follow the same timeline cursor. Live mode and replay mode must be visually distinguishable; scrubbing a completed run must never accidentally issue commands to a simulator.

**Deliverables:** Unified playback controller, event timeline, synchronised views.

**Acceptance criteria:** Scrubbing to an alarm time displays the corresponding chart, state and event evidence consistently.

**Depends on:** SIM-36, SIM-41. **Complexity:** M (5–8 days).

---

### SIM-53 — Implement optional 2D/3D/GIS visualisation

**Objective:** Add spatial context without making 3D the core of the twin.

**Detailed work:** Visualise hierarchy and state using site maps, process schematics and/or 3D models where justified. Wind scenarios may show turbine positions, rotor state, wind direction and farm output. Dam scenarios may show reservoir level, dam/gates, downstream extent and flood area approximations. Colour/state must come from twin state at the selected simulation time. Selecting a 3D object must open the same component detail, signals and alarms used elsewhere. Keep a fully functional 2D/table/chart interface if 3D assets are unavailable.

**Deliverables:** Map/schematic views, optional 3D viewer integration, object-to-twin binding.

**Acceptance criteria:** Asset state in the spatial view matches the twin at the same simulation time during live run and replay.

**Depends on:** SIM-35, SIM-52. **Complexity:** L (7–12 days, depending on models).

---

## Phase 7 — Prediction, optimisation and synthetic-data services

### SIM-54 — Implement forecasting and anomaly-detection services

**Objective:** Use recorded and live simulated history to anticipate behaviour and detect abnormal patterns.

**Detailed work:** Implement initial services based on trends, thresholds, physics residuals and/or statistical/ML models. Examples include forecasting reservoir level under current inflow, predicting turbine power under forecast wind, detecting bearing-temperature residual growth and estimating time to alarm limit. Every prediction must state horizon, input window, model/version, uncertainty where available and compare predicted vs actual simulated outcome after the fact. Predictions are advisory simulation outputs, not real-asset guarantees.

**Deliverables:** Forecasting/anomaly service interfaces, initial wind and dam predictors, prediction-quality metrics.

**Acceptance criteria:** Replay can score a predictor against actual future simulated values and report error by horizon.

**Depends on:** SIM-37, SIM-38, SIM-41. **Complexity:** L (7–12 days).

---

### SIM-55 — Implement optimisation/what-if decision support

**Objective:** Search parameter/control choices under defined scenarios and constraints.

**Detailed work:** Allow users to define variable parameters or control policies, objective functions and constraints — for example maximise energy subject to vibration limits, or minimise flood peak subject to downstream discharge and generation targets. Execute candidate branches/ensembles, rank feasible results and explain trade-offs. Optimisation must respect simulator interlocks and identify infeasible candidates rather than silently clamping them into apparently valid results.

**Deliverables:** Optimisation job definition, candidate execution, ranked results and constraint reporting.

**Acceptance criteria:** The optimiser finds a better feasible gate schedule or turbine policy than the baseline on a defined reference scenario and shows why rejected candidates failed.

**Depends on:** SIM-43, SIM-44. **Complexity:** L (7–12 days).

---

### SIM-56 — Implement synthetic dataset generation and export

**Objective:** Produce labelled simulation datasets for research, training or ML development.

**Detailed work:** Generate datasets with documented signal definitions, units, sampling, scenario parameters, seeds, true state where authorised, observed state, fault labels with start/end/severity, commands and final outcomes. Support tabular time-series export and dataset manifests with splits by run/scenario to avoid leakage between training and test runs. Include data-quality reports covering missing values, dropouts, ranges and class balance for fault examples.

**Deliverables:** Dataset exporter, manifest generator, data-quality report.

**Acceptance criteria:** An exported dataset can be reproduced from its manifest and contains no unlabelled ambiguity between true and observed values.

**Depends on:** SIM-14, SIM-41, SIM-42. **Complexity:** M (5–8 days).

---

### SIM-57 — Implement automated run reports

**Objective:** Produce reproducible evidence documents for each important simulation.

**Detailed work:** Generate HTML/PDF reports containing purpose, scenario summary, model/template versions, seed, parameter table, timeline of events/commands/faults, key charts, KPI table, alarms, comparison to baseline where selected, assumptions/limitations and artifact links. Reports must be generated from stored run data so they can be regenerated after UI changes. Include a clear “simulation-only” notice and scenario identifier on every page/output.

**Deliverables:** Report generator, wind and dam report templates, export workflow.

**Acceptance criteria:** Regenerating a report for a completed run produces the same KPIs and event list as the original.

**Depends on:** SIM-42, SIM-49, SIM-51. **Complexity:** M (4–7 days).

---

### SIM-58 — Provide research/API integration points

**Objective:** Let external tools and notebooks interact with simulations without bypassing the twin.

**Detailed work:** Provide documented APIs/SDK examples for creating scenarios, running batches, subscribing to twin state, issuing authorised simulated commands, retrieving history and exporting datasets. Support notebook-style workflows for plotting and parameter studies. Sandbox API keys must be role-scoped and auditable. External code must not write directly into twin history; results must be recorded as runs/artifacts.

**Deliverables:** Public/internal API documentation, client examples, notebook examples.

**Acceptance criteria:** An external script can execute a reference scenario and retrieve matching KPIs using only the supported API.

**Depends on:** SIM-15, SIM-43, SIM-56. **Complexity:** M (4–7 days).

---

## Phase 8 — Verification, validation and testing

### SIM-59 — Verify physics models against analytical and reference cases

**Objective:** Prove the equations and numerical implementation behave as intended.

**Detailed work:** Write unit/integration tests for conservation laws, steady states, step responses and limiting cases. Wind tests include power-curve points, rated-power limiting and cut-out. Dam tests include storage balance, gate-flow relation, head/efficiency calculations and downstream routing. Test solver behaviour with small/large steps and near-invalid states. Store golden trajectories with tolerances and investigate changes when models are edited.

**Deliverables:** Model test suite, golden datasets, tolerance rationale.

**Acceptance criteria:** All reference cases pass within documented tolerances; intentional model changes update golden files through reviewed change records.

**Depends on:** SIM-17, SIM-26, SIM-28. **Complexity:** L (6–10 days, then ongoing).

---

### SIM-60 — Test twin synchronisation, determinism and replay

**Objective:** Verify that the digital representation faithfully follows the simulated world.

**Detailed work:** Test state-delta ordering, duplicate messages, dropped messages, snapshot recovery, command idempotency, tick-boundary application, pause/step/speed behaviour, snapshot/restore and branch equivalence. Repeat seeded runs and compare signal trajectories and event times. Test playback-only replay separately from re-simulation. Introduce deliberate message loss/delay in integration tests to prove quality/staleness flags behave correctly.

**Deliverables:** Synchronisation/replay test suite, determinism report.

**Acceptance criteria:** Seeded reruns match within tolerance; no duplicate command is applied twice; recovered twin state equals simulator observed state.

**Depends on:** SIM-23, SIM-33, SIM-34, SIM-41. **Complexity:** L (6–10 days).

---

### SIM-61 — Test sensors, faults, alarms and diagnostics

**Objective:** Verify that synthetic imperfections and faults produce realistic, detectable behaviour.

**Detailed work:** Statistically test sensor noise/bias/drift/dropout against specification. For each fault, verify physical effect, observed signature, alarm timing, diagnostic inference and KPI impact. Test false alarms under normal disturbance variation and missed-detection cases for small severities. Record detection delay and false-alarm rate per fault/rule pair so thresholds can be tuned transparently.

**Deliverables:** Sensor/fault/alarm test matrix, detection-performance report.

**Acceptance criteria:** Every catalogue fault has a test case demonstrating its intended signature and alarm/detection behaviour.

**Depends on:** SIM-19, SIM-22, SIM-38. **Complexity:** M (5–8 days).

---

### SIM-62 — Performance and scalability testing

**Objective:** Ensure interactive and batch simulations remain responsive at target scale.

**Detailed work:** Benchmark single-run latency, tick execution time, telemetry throughput, storage write rate, UI update latency and multi-instance/farm/cascade execution. Test representative loads such as one detailed turbine, a 50-turbine farm, one dam cascade, parallel ensembles and long-duration runs. Identify bottlenecks in solver, messaging, storage and browser rendering. Define accepted limits for real-time factor: if the machine cannot sustain 1× simulation speed, the system must degrade speed explicitly rather than silently drifting simulation time.

**Deliverables:** Performance test suite, benchmark report, sizing/configuration guidance.

**Acceptance criteria:** Target scenarios sustain their required simulation speed and UI responsiveness on the designated reference hardware.

**Depends on:** SIM-16, SIM-30, SIM-33. **Complexity:** M (4–7 days).

---

### SIM-63 — Resilience and failure-mode testing

**Objective:** Ensure simulation/twin failures are visible and recoverable.

**Detailed work:** Test simulator crash, twin-service restart, message broker interruption, storage failure, browser disconnect/reconnect, invalid scenario, invalid command, corrupted snapshot and clock/speed changes. Verify that twin state becomes stale/disconnected rather than frozen as “good”, runs can be safely aborted, and completed-run data remains readable. Define recovery procedures for in-progress runs: resume is allowed only if complete checkpointed state exists.

**Deliverables:** Failure-mode test cases, recovery runbooks, error-state UX.

**Acceptance criteria:** No tested failure silently presents stale simulated data as current good data.

**Depends on:** SIM-16, SIM-32, SIM-41. **Complexity:** M (4–7 days).

---

### SIM-64 — Domain validation and SME review

**Objective:** Obtain expert judgement on whether simulated behaviour is plausible and fit for the intended use.

**Detailed work:** Have wind/dam domain specialists review equations, parameters, operating states, fault signatures, alarm thresholds and scenario outcomes against engineering knowledge and reference material. Record accepted simplifications, known deviations, uncertainty and prohibited uses. Validation here does not mean validation against a specific real asset; it means checking the simulation is credible for its stated training/study purpose.

**Deliverables:** SME review report, limitations statement, approved parameter sets.

**Acceptance criteria:** Domain-significant behaviours have documented SME approval or an explicit known-deviation note.

**Depends on:** SIM-26–SIM-29, SIM-59–SIM-61. **Complexity:** M (4–6 days plus review time).

---

### SIM-65 — Usability and role acceptance testing

**Objective:** Confirm each role can complete its intended tasks.

**Detailed work:** Run scripted task tests: operator starts a scenario and responds to a fault; instructor injects a hidden fault; engineer branches a checkpoint and compares runs; maintenance specialist interprets health evidence; manager reads a summary report; administrator manages templates/roles. Measure completion, errors and confusion points. Test keyboard/accessibility basics and ensure simulation-time/role context is never ambiguous.

**Deliverables:** Usability test report, issue list, updated help/task guidance.

**Acceptance criteria:** All critical role tasks can be completed without developer assistance.

**Depends on:** SIM-46–SIM-52. **Complexity:** M (4–6 days).

---

## Phase 9 — Deployment, operations and handover

### SIM-66 — Security, tenancy and audit hardening

**Objective:** Protect scenarios, models and run data even though assets are simulated.

**Detailed work:** Implement authentication, role-scoped API authorisation, project/workspace isolation where required, secure secrets handling and audit logging for scenario edits, run control, commands, fault injection, exports and administrative changes. Apply least-privilege permissions to training ground truth and unpublished scenarios. Define data-classification labels so simulation results are not accidentally exported as real operational evidence.

**Deliverables:** Security configuration, permission tests, audit-log design.

**Acceptance criteria:** Unauthorised role/API tests fail; every significant simulation action is attributable to an actor and simulation time.

**Depends on:** SIM-47, SIM-58. **Complexity:** M (4–7 days).

---

### SIM-67 — Package deployment profiles

**Objective:** Make the system runnable locally, on a workstation, on a server or in a sandbox environment.

**Detailed work:** Containerise or otherwise package simulator runtime, twin services, storage, messaging and UI with versioned configuration. Provide profiles for lightweight single-user demo, multi-run engineering workstation and shared team server. Include bundled example scenarios/templates, seeded demo data and offline operation. Externalise ports, storage paths, resource limits and feature flags. Document ports, dependencies, startup order and shutdown behaviour.

**Deliverables:** Installable packages/container images, configuration templates, deployment guide.

**Acceptance criteria:** A clean machine/environment can install the demo profile and run the reference wind and dam scenarios by following the guide.

**Depends on:** SIM-07, SIM-62. **Complexity:** M (4–7 days).

---

### SIM-68 — Observability and operational monitoring

**Objective:** Diagnose performance or synchronisation problems using logs and metrics.

**Detailed work:** Add structured logs correlating run ID, tick, actor and correlation ID. Monitor simulator CPU/tick duration, missed real-time deadlines, message lag, queue depth, storage write rate, active runs, snapshot failures and API errors. Provide health endpoints and dashboards for administrators/engineers. Alerts should distinguish a slow demonstration machine from a genuinely failed simulator process.

**Deliverables:** Logging/metrics/tracing implementation, health dashboard, alert rules.

**Acceptance criteria:** An operator can identify which run/process caused a synchronisation delay from the monitoring view.

**Depends on:** SIM-16, SIM-33. **Complexity:** M (4–6 days).

---

### SIM-69 — Versioning, migration and release management

**Objective:** Keep old scenarios and runs interpretable as templates, models and schemas evolve.

**Detailed work:** Version twin-template schema, scenario schema, simulator adapter interface, domain-pack models, KPI formulas and stored snapshots. Provide migration tools or explicit incompatibility errors. Never silently reinterpret an old run with a new model. Release notes must identify changed physics, changed KPIs, changed defaults and scenarios whose results will differ. Maintain a rollback path for the application and compatibility rules for stored artifacts.

**Deliverables:** Versioning policy, migration utilities, release checklist.

**Acceptance criteria:** An archived run can still be opened and correctly reports the versions that produced it after upgrades.

**Depends on:** SIM-09, SIM-14, SIM-39. **Complexity:** M (4–6 days).

---

### SIM-70 — Data retention, archival and cleanup

**Objective:** Control storage growth from high-frequency telemetry and ensemble runs.

**Detailed work:** Define retention by run type: reference/golden runs retained indefinitely; routine training runs retained for a defined period; raw high-frequency data downsampled after summarisation; failed/test runs purged sooner. Implement archive/export of run complete packages and safe deletion workflows with confirmation and audit. Storage reports should show usage by project, run, template and artifact type.

**Deliverables:** Retention policy, archival/export package format, cleanup tooling.

**Acceptance criteria:** Long/ensemble testing does not exhaust storage unexpectedly; archived runs remain exportable and readable.

**Depends on:** SIM-14, SIM-42. **Complexity:** S–M (3–5 days).

---

### SIM-71 — Documentation and training material

**Objective:** Enable users and developers to operate and extend the simulation twin without relying on the original builders.

**Detailed work:** Produce user guides per role, scenario-authoring guide, model/physics guide for each domain pack, fault-catalogue guide, API/developer guide, administrator/deployment guide and troubleshooting guide. Include worked examples for running the reference scenarios, branching, injecting faults and generating reports. Clearly label assumptions and limitations wherever results are presented.

**Deliverables:** Documentation set, worked examples, training slides/demo script.

**Acceptance criteria:** A new user can run and interpret a reference scenario using only the documentation.

**Depends on:** SIM-59–SIM-67. **Complexity:** M (5–8 days).

---

### SIM-72 — Pilot demonstration and acceptance gate

**Objective:** Prove the complete simulation-based twin on representative wind and dam cases.

**Detailed work:** Execute an acceptance demonstration using a clean deployment, approved scenarios and each user role. Minimum pilot script: start a normal wind run; change wind; inject a developing bearing fault; observe alarms/health; issue a simulated curtailment/stop command; pause and checkpoint; branch with a different pitch/control policy; compare branches; replay the original. Repeat an equivalent script for a dam: rising inflow; change gate/unit discharge; inject gate/seepage fault; observe level/freeboard alarms; branch with a revised release policy; compare flood peak and generation. Record all defects and decide go/no-go for wider use.

**Deliverables:** Pilot demonstration record, acceptance-test results, defect/backlog list, go/no-go recommendation.

**Acceptance criteria:** Both domain scripts complete end-to-end, results are reproducible, role permissions hold, and reports/traces are generated without manual database intervention.

**Depends on:** All preceding pilot-scope tasks. **Complexity:** M (3–5 days plus fixes).

---

## 3. Recommended implementation order

Do not implement the phases strictly as isolated waterfalls. A practical order is:

1. **SIM-01 → SIM-06:** agree purpose, boundaries, roles, fidelity and reference scenarios.
2. **SIM-07 → SIM-15:** define architecture, ontology, template, time, API and run-data design.
3. **SIM-25 + SIM-31 → SIM-34:** connect a mock simulator to the twin registry/state/command loop first.
4. **SIM-16 → SIM-24:** build the real generic simulation runtime, sensors, actuators, disturbances, faults and checkpoints.
5. **SIM-36 → SIM-44:** add history, KPIs/alarms, scenarios, recording/replay, branching and comparisons.
6. **SIM-26 → SIM-30:** implement wind and dam physics packs on the proven generic infrastructure.
7. **SIM-46 → SIM-53:** build role-based operator, engineering, maintenance and management applications.
8. **SIM-54 → SIM-58:** add prediction, optimisation, synthetic datasets and reports only after replayable ground truth is trustworthy.
9. **SIM-59 → SIM-72:** verify, validate, harden, deploy and formally accept.

## 4. Minimum viable simulation twin

The smallest credible first release should contain:

- One generic twin registry and versioned template format
- One mock/scripted simulator plus one real domain pack
- A deterministic simulation clock with pause/speed/step
- Observed-vs-true sensor separation
- Closed-loop simulated commands with acknowledgement
- At least normal, disturbance and fault scenarios
- Live twin state, history and playback/replay
- Checkpoint branching and baseline comparison
- Basic alarms/KPIs
- Operator and engineer views with role restrictions
- Seeded reproducibility test
- Wind **or** dam pack end-to-end — preferably both at reduced-order fidelity before either is taken to high fidelity

## 5. Explicitly out of scope for this version

- Connection to real turbines, dams, PLCs, SCADA or historians
- Control of physical equipment
- Safety-instrumented functions or certification claims
- Guaranteed prediction accuracy for a specific real site
- Operational maintenance work-order execution
- Treating replayed historical simulation as evidence about a real asset

These may become a later phase only through a separate architecture and safety/security assessment. The adapter and template design above deliberately allows a future real-data source to be added without rewriting the twin core.
