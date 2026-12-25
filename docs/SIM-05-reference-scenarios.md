# SIM-05 — Reference scenarios and golden demonstration cases

**GitHub issue:** #4 — https://github.com/FarzadAzima/digital-twin-simulation/issues/4  
**SIM task:** SIM-05 — Create reference scenarios and golden demonstration cases  
**Status:** To do (per GitHub issue body)  
**Depends on:** SIM-02, SIM-03  
**Complexity:** M (4–6 days)  
**Source evidence:** GitHub issue #4 body; `SIMULATION_DIGITAL_TWIN_TASKS.md` §2 "SIM-05"; `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-05; `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` Category P, Session S6.

---

## 1. Objective

Create concrete end-to-end examples that drive architecture and testing (issue #4).

---

## 2. Deliverables

Per issue #4, the deliverable is:

- **Reference scenario catalogue with expected behaviour and KPI outcomes**

---

## 3. Mandatory scenarios

Per issue #4, define a small set of mandatory scenarios, for example:

| # | Scenario | Domain |
|---|---|---|
| 1 | Normal wind-turbine operation in rising wind | Wind |
| 2 | Turbine bearing degradation | Wind |
| 3 | Pitch actuator stuck during a gust | Wind |
| 4 | Loss of grid | Wind |
| 5 | Normal dam operation following a rising inflow | Dam |
| 6 | Spillway gate stuck | Dam |
| 7 | Increased seepage | Dam |
| 8 | Turbine cavitation risk | Dam |
| 9 | Flood-level emergency | Dam |

---

## 4. Scenario specification

Per issue #4, for each scenario specify:

- Initial state
- Inputs over time
- Expected signals
- Expected alarms
- Expected operator decisions
- Final KPI outcomes

These become acceptance demos and regression tests.

---

## 5. Quantified pass/fail outcomes

Per the SIM-05 amendment (`CLARIFIED_TASK_AMENDMENTS.md` §2), reference scenarios SHALL have **quantified pass/fail outcomes** (expected signals, alarm times, KPI values) usable as golden tests.

Per Category P (`EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` §3): golden scenarios executable pass/fail without subjective judgement; analytical/reference cases + tolerance rationale.

---

## 6. Measurable acceptance criteria

Per issue #4, plus the clarified amendment:

| # | Acceptance criterion | Traceability |
|---|---|---|
| AC-1 | Each reference scenario can be executed and judged pass/fail without relying on subjective visual inspection | Issue #4 acceptance criteria |
| AC-2 | Reference scenarios have quantified pass/fail outcomes: expected signals, alarm times, KPI values | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-05 amendment |
| AC-3 | Scenarios cover wind cases: normal operation in rising wind, bearing degradation, pitch actuator stuck during gust, loss of grid | Issue #4 detailed work |
| AC-4 | Scenarios cover dam cases: normal operation following rising inflow, spillway gate stuck, increased seepage, cavitation risk, flood-level emergency | Issue #4 detailed work |
| AC-5 | Each scenario specifies initial state, inputs over time, expected signals, expected alarms, expected operator decisions, final KPI outcomes | Issue #4 detailed work |

**Gate G3 (quantitatively testable):** acceptance criteria numeric; pass/fail observable without subjective judgement; test ID(s) assigned; golden/reference case named (`CLARIFIED_TASK_AMENDMENTS.md` §4 G3).

---

## 7. Dependencies

- Depends on: SIM-02, SIM-03 (issue #4)

---