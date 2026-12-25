# SIM-10 — Property classification by data behaviour

**GitHub issue:** #8 — https://github.com/FarzadAzima/digital-twin-simulation/issues/8  
**SIM task:** SIM-10 — Classify every property by data behaviour  
**Status:** To do (per GitHub issue body)  
**Depends on:** SIM-03, SIM-09  
**Complexity:** M (3–5 days)  
**Source evidence:** GitHub issue #8 body; `SIMULATION_DIGITAL_TWIN_TASKS.md` §2 "SIM-10"; `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-10; `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` Category D, Session S2; `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.5 (Signal catalogue, classification field).

---

## 1. Objective

Separate physical truth, measurements, commands and calculations so the twin does not create false precision (issue #8).

---

## 2. Deliverables

Per issue #8, the deliverables are:

1. **Property taxonomy**
2. **Complete signal classification for the first domain packs**

---

## 3. Property classification taxonomy

Per issue #8, classify each property as one of:

| Classification | Meaning |
|---|---|
| Static metadata | Fixed descriptive data |
| Simulation parameter | Tunable model parameter |
| Hidden true state | Internal simulator truth, not directly observed |
| Observed sensor signal | Sensor value after noise, bias, drift, delay, quantisation, dropouts |
| Actuator feedback | Actuator position/state feedback |
| Commanded setpoint | Operator/controller setpoint sent to actuator |
| Calculated KPI | Derived key performance indicator |
| Event/alarm state | Alarm or event condition |
| User annotation | User-added note/annotation |

Per issue #8 detailed work, for each property define:

- Source
- Unit
- Sampling behaviour
- Quality flag
- Whether it may be shown to each role

Example from issue #8: true bearing temperature may exist in the simulator, while the twin normally shows the noisy temperature sensor used by the operator; the engineer view may optionally expose true state for model debugging.

---

## 4. Extended classification (amendment)

Per the SIM-10 amendment (`CLARIFIED_TASK_AMENDMENTS.md` §2), the classification enum SHALL be:

- Extended with **`environment`**
- Plus per-signal **`visibilityByRole[]`**
- Plus frontend hints (nominal rate, gap tolerance, interpolation class)

Conformance test: every live signal's class matches its manifest entry.

Per `CLARIFIED_TASK_AMENDMENTS.md` GR-4: true-state and fault-truth SHALL be role-gated at the server/broker layer (absent, not hidden); operator/trainee subscriptions including them SHALL fail validation.

Per `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.5: `classification` field = SIM-10 enum extended: `true|observed|calculated|commanded|feedback|environment|event|static` + `visibilityByRole[]`. True-state/fault-truth declared but gated; negotiating them into an operator subscription = validation error. `qualitySemantics` = flags this signal can carry, `staleAfter` multiplier of negotiated period.

---

## 5. Example classification (wind)

Per `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.11 worked example:

- `wind.turbine.{id}.gearbox.oilTemp` — classification `observed`, unit K (converted from degC), visibilityByRole [operator, engineer, instructor], nativeRate tickDivisor 10, interpolation linear

Per protocol §3.11: the true counterpart (hidden true state) exists but is engineer/instructor only.

---

## 6. Example classification (dam)

Per `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.11 worked example:

- `dam.reservoir.level` — classification `observed`, unit m, datum kind elevation_m_a.s.l. with datumElevation_m 412.50, visibilityByRole [operator, engineer, instructor], nativeRate periodSimTimeNs 1s, interpolation linear

---

## 7. Measurable acceptance criteria

Per issue #8, plus the clarified amendment:

| # | Acceptance criterion | Traceability |
|---|---|---|
| AC-1 | No UI/API field is ambiguous about whether it is measured, simulated truth, commanded or calculated | Issue #8 acceptance criteria |
| AC-2 | Property taxonomy defined with classifications: static metadata, simulation parameter, hidden true state, observed sensor signal, actuator feedback, commanded setpoint, calculated KPI, event/alarm state, user annotation | Issue #8 detailed work |
| AC-3 | Classification enum extended with `environment` | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-10 amendment |
| AC-4 | Per-signal `visibilityByRole[]` defined | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-10 amendment |
| AC-5 | Frontend hints defined: nominal rate, gap tolerance, interpolation class | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-10 amendment |
| AC-6 | Each property defines source, unit, sampling behaviour, quality flag, role visibility | Issue #8 detailed work |
| AC-7 | Every live signal's class matches its manifest entry (conformance test) | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-10 amendment |
| AC-8 | True-state/fault-truth role-gated; operator/trainee subscriptions including them fail validation | `CLARIFIED_TASK_AMENDMENTS.md` GR-4 |

**Gate G4 (data/time/determinism):** units, scale, range, resolution per signal; true/observed/commanded/calculated classification; quality/staleness semantics (`CLARIFIED_TASK_AMENDMENTS.md` §4 G4).

---

## 8. Dependencies

- Depends on: SIM-03, SIM-09 (issue #8)

---