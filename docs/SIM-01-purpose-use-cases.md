# SIM-01 — Purpose, use cases and prohibited claims

**GitHub issue:** #1 — https://github.com/FarzadAzima/digital-twin-simulation/issues/1  
**SIM task:** SIM-01 — Define the simulation-twin purpose and primary use cases  
**Status:** To do (per GitHub issue body)  
**Depends on:** None  
**Complexity:** M (3–5 days)  
**Source evidence:** GitHub issue #1 body; `SIMULATION_DIGITAL_TWIN_TASKS.md` §2 "SIM-01"; `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-01; `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` §4 Gate G1, §5 session S0, Category A.

---

## 1. Objective

Establish why the simulation-based twin is being built and prevent it from becoming an unfocused collection of features. The baseline principle, stated in `SIMULATION_DIGITAL_TWIN_TASKS.md` §1, is:

> Build a reusable **multi-domain digital twin platform for simulated assets**, not real assets. There is no connection to physical turbines, dams, PLCs or SCADA systems. A physics/event simulator acts as the surrogate physical world. The digital twin mirrors the simulated asset in real time, receives synthetic measurements, sends simulated operator commands back to the simulator, records the complete run, and supports replay, what-if analysis, fault injection and role-based visualisation.

Every later feature must trace to at least one approved use case; excluded real-asset functionality must be clearly recorded (issue #1 acceptance criteria).

---

## 2. Deliverables

Per issue #1, the deliverables are:

1. **Use-case catalogue**
2. **Scope statement**
3. **Assumptions and exclusions list**

---

## 3. Primary use cases

The following use cases are taken verbatim from issue #1:

1. Concept demonstration
2. Operator training
3. Engineering what-if studies
4. Design verification
5. Fault-response training
6. Production forecasting research
7. Synthetic-data generation
8. Sales/demo scenarios

For each use case, the issue requires defining: actors, decisions supported, required fidelity, maximum acceptable run time, and evidence that the result is useful. The clarified amendment to SIM-01 (`CLARIFIED_TASK_AMENDMENTS.md` §2) adds that **each use case SHALL name actor, decision supported, fidelity needed, max acceptable run time** and **SHALL restate prohibited claims with every use case** (no real SCADA/PLC, no control of physical kit, no safety certification).

---

## 4. Scope statement

**In scope** (from `SIMULATION_DIGITAL_TWIN_TASKS.md` §1):
- A multi-domain digital twin platform for **simulated** assets
- Pluggable simulation/twin packs per domain (wind farm/wind turbine, dam/hydroelectric plant, and later substation/pump/factory system or another asset)
- A physics/event simulator acting as surrogate physical world
- Digital twin mirroring the simulated asset, receiving synthetic measurements, sending simulated operator commands, recording complete runs
- Replay, what-if analysis, fault injection, role-based visualisation

**Out of scope** — excluded real-asset functionality (issue #1 explicitly requires documenting these):
- Real SCADA/PLC connectivity
- Real-time control of physical equipment
- Safety certification
- Guaranteed physical accuracy beyond the selected model assumptions

---

## 5. Prohibited claims (restated with every use case)

Per the SIM-01 amendment in `CLARIFIED_TASK_AMENDMENTS.md` §2, prohibited claims that must be restated with every use case:

| Prohibited claim | Meaning |
|---|---|
| Real SCADA/PLC connectivity | The platform does not connect to physical turbines, dams, PLCs or SCADA systems |
| Control of physical equipment | No real-time control of physical kit |
| Safety certification | No safety certification of real assets |
| Guaranteed physical accuracy | Accuracy is bounded by the selected model assumptions only; not guaranteed beyond them |

---

## 6. Use-case catalogue template

Each use case entry SHALL include (per issue #1 + SIM-01 amendment):

| Field | Source | Requirement |
|---|---|---|
| Use case name | Issue #1 | One of the 8 listed above |
| Actors | Issue #1 | Who performs the use case |
| Decisions supported | Issue #1 | What decisions the use case enables |
| Required fidelity | Issue #1 | Fidelity level needed (see SIM-03 L0–L3) |
| Maximum acceptable run time | Issue #1 | Run-time bound for the use case |
| Evidence of usefulness | Issue #1 | Why the result is useful |
| Prohibited claims restated | `CLARIFIED_TASK_AMENDMENTS.md` SIM-01 amendment | No SCADA/PLC, no physical control, no safety certification, no guaranteed accuracy |

---

## 7. Measurable acceptance criteria

Per issue #1, plus the clarified amendment:

| # | Acceptance criterion | Traceability |
|---|---|---|
| AC-1 | Every later feature traces to at least one approved use case | Issue #1 acceptance criteria |
| AC-2 | Excluded real-asset functionality (real SCADA/PLC connectivity, real-time control of physical equipment, safety certification, guaranteed physical accuracy beyond model assumptions) is clearly recorded | Issue #1 acceptance criteria |
| AC-3 | Each use case names actor, decision supported, fidelity needed, maximum acceptable run time | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-01 amendment |
| AC-4 | Each use case restates the prohibited claims (no real SCADA/PLC, no control of physical kit, no safety certification) | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-01 amendment |

**Two-developer test (Gate G1):** task text must state the objective, in-scope/out-of-scope explicitly, every verb-object pair implementable without asking, no undefined terms (glossary per SIM-06 cited), assumptions/limitations listed (`CLARIFIED_TASK_AMENDMENTS.md` §4 G1).

---

## 8. Dependencies and ordering

- Depends on: None (issue #1)
- This is the first Phase 0 task; SIM-02, SIM-03, SIM-04, SIM-05, SIM-06 all depend on SIM-01 (per their respective issue bodies)

---

## 9. Traceability matrix

| Requirement | Source | Related SIM task |
|---|---|---|
| Prohibited claims restated per use case | `CLARIFIED_TASK_AMENDMENTS.md` SIM-01 | SIM-06 (terminology), SIM-08 (ontology) |
| Actor/decision/fidelity/run-time per use case | Issue #1 + amendment | SIM-03 (fidelity levels) |
| Excluded real-asset functionality recorded | Issue #1 | SIM-02 (boundaries), SIM-06 (assumptions) |

---