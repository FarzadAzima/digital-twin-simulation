# SIM-06 — Engineering assumptions, limitations and terminology

**GitHub issue:** #5 — https://github.com/FarzadAzima/digital-twin-simulation/issues/5  
**SIM task:** SIM-06 — Establish engineering assumptions, limitations and terminology  
**Status:** To do (per GitHub issue body)  
**Depends on:** SIM-01–SIM-03  
**Complexity:** S (1–3 days)  
**Source evidence:** GitHub issue #5 body; `SIMULATION_DIGITAL_TWIN_TASKS.md` §2 "SIM-06"; `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-06; `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` DEC-09, Category A/D, Session S0/S1; `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.5 (angle/datum conventions), §3.1 (unitSystem).

---

## 1. Objective

Make the limits of the simulated twin explicit and consistent across technical and user documentation (issue #5).

---

## 2. Deliverables

Per issue #5, the deliverables are:

1. **Glossary**
2. **Assumptions/limitations register**
3. **Naming and unit conventions**

---

## 3. Glossary — standard terms

Per issue #5, define standard terms for:

| Term | Definition source |
|---|---|
| Asset | Issue #5 |
| Component | Issue #5 |
| Signal | Issue #5 |
| True state | Issue #5 — hidden simulator variables representing physical reality inside the simulation (`SIMULATION_DIGITAL_TWIN_TASKS.md` §1 core principle) |
| Observed state | Issue #5 — sensor values after noise, bias, drift, delay, quantisation and dropouts (`SIMULATION_DIGITAL_TWIN_TASKS.md` §1 core principle) |
| Command | Issue #5 |
| Scenario | Issue #5 |
| Run | Issue #5 |
| Snapshot | Issue #5 |
| Checkpoint | Issue #5 |
| Branch | Issue #5 |
| Fault | Issue #5 |
| Disturbance | Issue #5 |
| Experiment | Issue #5 |

---

## 4. Modelling assumptions register

Per issue #5, record modelling assumptions such as:

- Lumped rather than spatially distributed flow
- Rigid rather than flexible blades
- Simplified reservoir geometry
- Fixed-step integration
- Omitted weather/grid effects

Per the SIM-06 amendment (`CLARIFIED_TASK_AMENDMENTS.md` §2), the assumptions register SHALL:

- **Quantify validity envelopes**
- **Quantify conservation tolerances**
- Define **invalid-region flag semantics**
- Define **angle/datum/unit conventions** as normative (DEC-09)

Per `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.5: angle/datum conventions mandatory — wind-direction meteorological (*from*) vs mathematical, pitch sign, gate % vs m vs rad, reservoir level datum (m a.s.l. / depth / freeboard) **and the datum elevation value**. UCUM unit system; SI canonical; conversions declared per signal (`native` mode only by explicit binding choice — DEC-09).

---

## 5. How uncertainty, simplification and invalid operating regions are displayed

Per issue #5, define how uncertainty, simplification and invalid operating regions are displayed to users. Per the amendment: invalid-region flag semantics defined. Per DEC-20: every safety-flavoured or fidelity-dependent output carries its fidelity class + "simulation/training aid" labelling; L0/L1 outputs never presented with L2 precision.

---

## 6. Naming and unit conventions

Per issue #5, naming and unit conventions. Per DEC-09: SI canonical (UCUM codes); conversions declared per signal in manifest; `native` unit mode only by explicit binding choice. Angle/datum conventions are mandatory manifest fields.

Per `CLARIFIED_TASK_AMENDMENTS.md` GR-2: every signal/record SHALL carry `(runId, tick:int64, simTimeNs:int64, seq, unit, quality)`; sim time is integer tick×dt, never accumulated float, never wall-clock.

---

## 7. Measurable acceptance criteria

Per issue #5, plus the clarified amendment:

| # | Acceptance criterion | Traceability |
|---|---|---|
| AC-1 | All templates, APIs, UI labels and reports use the same terminology and SI/unit conventions | Issue #5 acceptance criteria |
| AC-2 | Glossary defines: asset, component, signal, true state, observed state, command, scenario, run, snapshot, checkpoint, branch, fault, disturbance, experiment | Issue #5 detailed work |
| AC-3 | Assumptions register records: lumped vs distributed flow, rigid vs flexible blades, simplified reservoir geometry, fixed-step integration, omitted weather/grid effects | Issue #5 detailed work |
| AC-4 | Assumptions register quantifies validity envelopes and conservation tolerances | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-06 amendment |
| AC-5 | Invalid-region flag semantics defined | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-06 amendment |
| AC-6 | Angle/datum/unit conventions normative (DEC-09): wind direction *from* vs mathematical, pitch sign, gate %/m/rad, reservoir level datum + datum elevation value, UCUM/SI canonical | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-06 amendment; DEC-09; protocol §3.5 |
| AC-7 | Display of uncertainty, simplification and invalid operating regions defined | Issue #5 detailed work |

**Gate G4 (data/time/determinism):** units, scale, range, resolution per signal; sim-time/tick/sequence on every record (`CLARIFIED_TASK_AMENDMENTS.md` §4 G4).

---

## 8. Dependencies

- Depends on: SIM-01–SIM-03 (issue #5)

---