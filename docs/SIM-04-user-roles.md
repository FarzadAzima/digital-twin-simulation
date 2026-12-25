# SIM-04 — User roles and role-specific tasks

**GitHub issue:** #3 — https://github.com/FarzadAzima/digital-twin-simulation/issues/3  
**SIM task:** SIM-04 — Define user roles and role-specific tasks  
**Status:** To do (per GitHub issue body)  
**Depends on:** SIM-01  
**Complexity:** S–M (2–4 days)  
**Source evidence:** GitHub issue #3 body; `SIMULATION_DIGITAL_TWIN_TASKS.md` §2 "SIM-04"; `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-04; `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` §1.1 (Frontend/UX Lead owns SIM-46–53), Session S7, Category K.

---

## 1. Objective

Design one twin with different projections for different users rather than separate applications per role (issue #3).

---

## 2. Deliverables

Per issue #3, the deliverables are:

1. **Role/persona catalogue**
2. **Permission matrix**
3. **Role task flows**

---

## 3. Roles

Per issue #3, define at least these roles:

1. Simulation operator / trainee
2. Instructor
3. Simulation engineer
4. Domain engineer
5. Maintenance / health specialist
6. Manager / viewer
7. Administrator

---

## 4. Role-specific tasks

Per issue #3, for each role document:

- Permitted actions: start/pause/reset a run, edit a scenario, inject a fault, send a command, branch a checkpoint, export data, or merely observe
- Information each role needs first
- Secondary details available by drill-down
- Alarm acknowledgement rights
- Whether hidden ground-truth/fault information may be shown

Per the SIM-04 amendment (`CLARIFIED_TASK_AMENDMENTS.md` §2), the role matrix SHALL add:

- **Per-signal-class entitlements** (true-state/fault-truth visibility)
- **Per-command confirmation classes** (DEC-10/13)

Per DEC-10 (`EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` §5): true-state and fault-truth visibility is engineer/instructor only. Operator/trainee binding requesting them = hard validation error. Enforced server-side (allowlist projection + topic ACLs), verified by payload inspection — never UI hiding.

Per DEC-13: command confirmation classes and emergency-stop semantics; actuator fail-safe states declared per actuator in manifest.

---

## 5. Permission matrix

Per issue #3, the permission matrix maps each role to permitted actions and information access. Per the amendment, it additionally maps per-signal-class entitlements and per-command confirmation classes.

Ground-truth / fault-truth is role-gated at the server/broker layer (`CLARIFIED_TASK_AMENDMENTS.md` GR-4): true-state and fault-truth SHALL be role-gated; operator/trainee subscriptions including them SHALL fail validation.

---

## 6. Role task flows

Per issue #3, document role task flows covering the permitted actions above. The clarified amendment requires confirmation classes per command (significant commands confirmed; continuous setpoints debounce-commit; e-stop immediate and unmistakable — DEC-13).

---

## 7. Measurable acceptance criteria

Per issue #3, plus the clarified amendment:

| # | Acceptance criterion | Traceability |
|---|---|---|
| AC-1 | Every screen and command in later tasks has an owning role and an authorisation rule | Issue #3 acceptance criteria |
| AC-2 | At least seven roles defined: operator/trainee, instructor, simulation engineer, domain engineer, maintenance/health specialist, manager/viewer, administrator | Issue #3 detailed work |
| AC-3 | Permitted actions documented per role: start/pause/reset run, edit scenario, inject fault, send command, branch checkpoint, export data, observe | Issue #3 detailed work |
| AC-4 | Role matrix adds per-signal-class entitlements (true-state/fault-truth visibility) | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-04 amendment |
| AC-5 | Role matrix adds per-command confirmation classes | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-04 amendment |
| AC-6 | True-state/fault-truth visibility restricted to engineer/instructor; operator/trainee requests fail validation | `CLARIFIED_TASK_AMENDMENTS.md` GR-4 + DEC-10 |

**Gate G6 (failure, security, honesty):** role/permission rule + ground-truth leakage check; audit fields (`CLARIFIED_TASK_AMENDMENTS.md` §4 G6).

---

## 8. Dependencies

- Depends on: SIM-01 (issue #3)

---