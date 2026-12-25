# SIM-02 — Asset archetypes and simulation boundaries

**GitHub issue:** #59 — https://github.com/FarzadAzima/digital-twin-simulation/issues/59  
**SIM task:** SIM-02 — Define asset archetypes and simulation boundaries  
**Status:** To do (per GitHub issue body)  
**Depends on:** SIM-01  
**Complexity:** M (3–5 days)  
**Source evidence:** GitHub issue #59 body; `SIMULATION_DIGITAL_TWIN_TASKS.md` §2 "SIM-02"; `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-02; `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` Category B; `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.4 Topology.

---

## 1. Objective

Define which simulated assets and subsystems are included in the first release, so that wind and dam boundaries are unambiguous enough for two developers to implement the same first model (issue #59 acceptance criteria).

---

## 2. Deliverables

Per issue #59, the deliverables are:

1. **Asset archetype catalogue**
2. **Component boundary matrix**
3. **Included/excluded subsystem list**

---

## 3. Generic site hierarchy template

Per issue #59, define hierarchy templates for a generic site and the initial domain examples. The canonical entity types (from SIM-08, issue #6) are: Site, System, Asset, Subsystem, Component, Sensor, Actuator, Signal and Environment.

---

## 4. Wind domain archetype

Per issue #59, for wind decide whether the pack includes:

- One turbine or a full farm
- Rotor/drivetrain/generator
- Pitch/yaw systems
- Electrical export and grid behaviour

---

## 5. Dam domain archetype

Per issue #59, for dams decide whether it includes:

- Reservoir
- Dam structure
- Spillway
- Gates
- Penstock
- Hydro turbine
- Generator
- Downstream river
- Flood routing

---

## 6. Component boundary matrix

Per issue #59, identify components represented as:

| Representation class | Meaning |
|---|---|
| Physical | Represented physically in the simulator |
| Signal-only | Represented only as signals |
| Metadata | Represented as metadata only |
| Excluded | Not included in the first release |

The clarified amendment to SIM-02 (`CLARIFIED_TASK_AMENDMENTS.md` §2) requires the boundary matrix to **classify every subsystem as physical | signal-only | metadata | excluded, for wind (rotor→grid?) and dam (reservoir→downstream?) explicitly**.

### Environmental boundaries (issue #59)

Record environmental boundaries such as:

- Wind field
- Inflow hydrograph
- Grid voltage/frequency
- Ambient conditions

---

## 7. Measurable acceptance criteria

Per issue #59:

| # | Acceptance criterion | Traceability |
|---|---|---|
| AC-1 | Wind and dam boundaries are unambiguous enough for two developers to implement the same first model | Issue #59 acceptance criteria |
| AC-2 | Boundary matrix classifies every subsystem as physical | signal-only | metadata | excluded, for wind and dam explicitly | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-02 amendment |
| AC-3 | Wind archetype decisions cover: one turbine vs full farm; rotor/drivetrain/generator; pitch/yaw systems; electrical export and grid behaviour | Issue #59 detailed work |
| AC-4 | Dam archetype decisions cover: reservoir; dam structure; spillway; gates; penstock; hydro turbine; generator; downstream river; flood routing | Issue #59 detailed work |
| AC-5 | Environmental boundaries recorded: wind field, inflow hydrograph, grid voltage/frequency, ambient conditions | Issue #59 detailed work |

**Two-developer test (Gate G1):** objective restated as outcome; in-scope/out-of-scope explicit; every verb-object pair implementable without asking; no undefined terms (`CLARIFIED_TASK_AMENDMENTS.md` §4 G1).

---

## 8. Dependencies

- Depends on: SIM-01 (issue #59)
- SIM-03 depends on SIM-02 (issue #2)
- SIM-08 depends on SIM-02 (issue #6)
- SIM-05 depends on SIM-02, SIM-03 (issue #4)

---