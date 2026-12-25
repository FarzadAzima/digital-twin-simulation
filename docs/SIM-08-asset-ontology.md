# SIM-08 — Canonical asset ontology and relationship model

**GitHub issue:** #6 — https://github.com/FarzadAzima/digital-twin-simulation/issues/6  
**SIM task:** SIM-08 — Define the canonical asset ontology and relationship model  
**Status:** To do (per GitHub issue body)  
**Depends on:** SIM-02  
**Complexity:** M (4–6 days)  
**Source evidence:** GitHub issue #6 body; `SIMULATION_DIGITAL_TWIN_TASKS.md` §2 "SIM-08"; `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-08; `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` Category B, Session S2 (ADR-003); `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.4 (Topology).

---

## 1. Objective

Create one hierarchy/relationship language usable by wind, dam and future domains (issue #6).

---

## 2. Deliverables

Per issue #6, the deliverables are:

1. **Ontology specification**
2. **Relationship catalogue**
3. **Example wind and dam graphs**

---

## 3. Entity types

Per issue #6, define entity types:

| Entity type | Description |
|---|---|
| Site | A site / location |
| System | A system within a site |
| Asset | A simulated asset |
| Subsystem | A subsystem of an asset |
| Component | A component of a subsystem |
| Sensor | A sensor measuring a signal |
| Actuator | An actuator receiving commands |
| Signal | A measured/calculated/commanded value |
| Environment | Environmental conditions/boundary inputs |

---

## 4. Relationship types

Per issue #6, define relationship types:

| Relationship type | Meaning |
|---|---|
| `contains` | Containment in hierarchy |
| `connectedTo` | Connection between entities |
| `flowsInto` | Flow relationship |
| `drives` | Drives relationship |
| `measures` | Sensor measures a signal/component |
| `controls` | Actuator controls a component |
| `supplies` | Supplies relationship |
| `locatedAt` | Located at a site/position |
| `dependsOn` | Dependency relationship |

Per issue #6 detailed work: allow a turbine electrical connection, a gearbox mechanical connection and a dam-to-downstream flow connection to use the same graph mechanism with domain-specific relationship types. Include spatial position where relevant.

Per `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-08, ontology SHALL gain a **normative manifest-mapping section**: every signal pattern declares `quantityKind/ontologyClass`; extension-term approval workflow (pack proposes, domain engineer approves).

Per `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.4: node patterns with stable type IDs and cardinalities; typed edges from the canonical ontology (`contains`, `drives`, `measures`, `flowsInto`, `connectedTo`, `supplies`, `dependsOn` + declared extensions). Dynamic topology only as declared events (breaker switching), never silent graph mutation. Transport delays in coupling (wake advection `x/U`, cascade routing) declared as delays; shared-boundary ownership declared.

---

## 5. Example graphs

Per issue #6, provide example wind and dam graphs:

- **Wind graph:** turbine with rotor/drivetrain/generator, pitch/yaw systems, electrical export; electrical connection as `connectedTo`/`drives`, gearbox as mechanical connection
- **Dam graph:** reservoir → dam structure → spillway → gates → penstock → hydro turbine → generator → downstream river; flow connections as `flowsInto`

Acceptance criterion: both example assets can be represented without inventing incompatible structures.

---

## 6. Measurable acceptance criteria

Per issue #6, plus the clarified amendment:

| # | Acceptance criterion | Traceability |
|---|---|---|
| AC-1 | Both example assets (wind and dam) can be represented without inventing incompatible structures | Issue #6 acceptance criteria |
| AC-2 | Entity types defined: Site, System, Asset, Subsystem, Component, Sensor, Actuator, Signal, Environment | Issue #6 detailed work |
| AC-3 | Relationship types defined: contains, connectedTo, flowsInto, drives, measures, controls, supplies, locatedAt, dependsOn | Issue #6 detailed work |
| AC-4 | Same graph mechanism used for turbine electrical connection, gearbox mechanical connection, dam-to-downstream flow connection, with domain-specific relationship types | Issue #6 detailed work |
| AC-5 | Spatial position included where relevant | Issue #6 detailed work |
| AC-6 | Normative manifest-mapping section: every signal pattern declares quantityKind/ontologyClass; extension-term approval workflow | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-08 amendment |

**Gate G2 (normative contract completeness):** numbered SHALL-requirements; inputs/outputs with direction; schema version + compatibility/error behaviour (`CLARIFIED_TASK_AMENDMENTS.md` §4 G2).

---

## 7. Dependencies

- Depends on: SIM-02 (issue #6)
- SIM-35 depends on SIM-08, SIM-31 (`SIMULATION_DIGITAL_TWIN_TASKS.md`)

---