# SIM-03 — Simulation fidelity levels and accuracy targets

**GitHub issue:** #2 — https://github.com/FarzadAzima/digital-twin-simulation/issues/2  
**SIM task:** SIM-03 — Define simulation fidelity levels and accuracy targets  
**Status:** To do (per GitHub issue body)  
**Depends on:** SIM-02  
**Complexity:** M (3–5 days)  
**Source evidence:** GitHub issue #2 body; `SIMULATION_DIGITAL_TWIN_TASKS.md` §2 "SIM-03"; `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-03; `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` DEC-02, DEC-03, Category D, Session S1; `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.1 (fidelityLevels), §3.2 (physics model), §3.3 (numerics).

---

## 1. Objective

Prevent over-engineering by assigning each subsystem a justified fidelity level (issue #2).

---

## 2. Deliverables

Per issue #2, the deliverables are:

1. **Fidelity matrix**
2. **Signal accuracy/range specification**
3. **Model-assumption register**

---

## 3. Fidelity levels L0–L3

Per issue #2, define at least four levels:

| Level | Name | Description |
|---|---|---|
| L0 | Scripted / kinematic animation | Scripted behaviour, no physics |
| L1 | Reduced-order engineering model | Simplified engineering model |
| L2 | Physics-based dynamic model | Physics-based dynamic model |
| L3 | Coupled / co-simulation model | Coupled or co-simulation model |

Per the SIM-03 amendment (`CLARIFIED_TASK_AMENDMENTS.md` §2), the fidelity matrix SHALL be keyed **per signal as well as per component**, with entries:

| Field | Meaning |
|---|---|
| fidelity class | L0–L3 |
| twin rate budget | DEC-07 rate budget per fidelity class |
| accuracy vs reference | Expected error against analytical/reference results |
| `minRateForFidelity` | Minimum rate needed for that fidelity |

Per DEC-02 (`EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` §5): assign L0–L3 per component *and per signal*; declare omissions in the manifest; never claim transient KPIs a lumped model cannot produce. Per DEC-03: multi-rate fixed-step default; publish `dt_stability`/`dt_accuracy` and rate table in manifest.

Per issue #2 detailed work: assign a level to each component and output. For each important signal, define expected unit, range, resolution, update rate and acceptable error against analytical or reference-model results. Identify which outputs only need plausible behaviour for demonstrations and which need quantitatively defensible behaviour for engineering studies.

---

## 4. Signal accuracy/range specification

Per issue #2, for each important signal define:

- Expected unit
- Range
- Resolution
- Update rate
- Acceptable error against analytical or reference-model results

Per SIM-03 amendment: extrapolation policy per empirical curve declared.

Per `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.5 signal catalogue: unit (UCUM) + nativeUnit + conversion; range{min,max} + hardLimits; resolution / quantisationStep; nativeRate anchored to tick; minRateForFidelity; aggregation; interpolation hint.

---

## 5. Model-assumption register

Per issue #2, record modelling assumptions. Examples from issue #6 (SIM-06) that are relevant here as modelling assumptions: lumped rather than spatially distributed flow, rigid rather than flexible blades, simplified reservoir geometry, fixed-step integration, omitted weather/grid effects.

Per issue #3.3 of the protocol document: per-component governing form (ODE/DAE/discrete-event), lumped vs spatially discretised, retained vs discarded modes with cut-off frequencies, explicit omission list, empirical-curve provenance, validity/operating envelope, conserved quantities with closure tolerances.

---

## 6. Demo-plausible vs defensible behaviour

Per issue #2: identify which outputs only need plausible behaviour for demonstrations and which need quantitatively defensible behaviour for engineering studies. Per DEC-20: L0/L1 outputs never presented with L2 precision; every safety-flavoured or fidelity-dependent output carries its fidelity class + "simulation/training aid" labelling.

---

## 7. Measurable acceptance criteria

Per issue #2, plus the clarified amendment:

| # | Acceptance criterion | Traceability |
|---|---|---|
| AC-1 | No component is implemented at high fidelity without a documented reason | Issue #2 acceptance criteria |
| AC-2 | All major signals have units, ranges and tolerances | Issue #2 acceptance criteria |
| AC-3 | Fidelity matrix defined with at least four levels: L0 scripted/kinematic animation, L1 reduced-order engineering model, L2 physics-based dynamic model, L3 coupled/co-simulation model | Issue #2 detailed work |
| AC-4 | Fidelity matrix keyed per signal as well as per component: {fidelity class, twin rate budget, accuracy vs reference, minRateForFidelity} | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-03 amendment |
| AC-5 | Extrapolation policy per empirical curve declared | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-03 amendment |
| AC-6 | Each signal has expected unit, range, resolution, update rate and acceptable error | Issue #2 detailed work |

**Gate G3 (quantitatively testable):** acceptance criteria numeric (tolerances, rates); pass/fail observable without subjective judgement (`CLARIFIED_TASK_AMENDMENTS.md` §4 G3).

---

## 8. Dependencies

- Depends on: SIM-02 (issue #2)
- SIM-05 depends on SIM-02, SIM-03 (issue #4)
- SIM-06 depends on SIM-01–SIM-03 (issue #5)
- SIM-10 depends on SIM-03, SIM-09 (issue #8)

---