# SIM-13 — Deterministic RNG handling

**GitHub issue:** #62 — https://github.com/FarzardAzima/digital-twin-simulation/issues/62  
**SIM task:** SIM-13 — Design deterministic random-number handling  
**Status:** To do (per GitHub issue body)  
**Depends on:** SIM-12  
**Complexity:** M (3–5 days)  
**Source evidence:** GitHub issue #62 body; `SIMULATION_DIGITAL_TWIN_TASKS.md` §2 "SIM-13"; `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-13; `EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` DEC-06, DEC-19, Category E, Session S3; `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.9 (Determinism), §3.10 (Limits & capabilities).

---

## 1. Objective

Make stochastic wind, inflow, sensor noise and random faults reproducible (issue #62).

---

## 2. Deliverables

Per issue #62, the deliverables are:

1. **RNG specification**
2. **Seed record format**
3. **Deterministic-test procedure**

---

## 3. RNG specification

Per issue #62:

- Use a **seeded random-number generator**
- **Independent streams per run and subsystem** so adding a sensor does not silently change the wind sequence
- Record: master seed, stream seeds, scenario seed overrides, and any user actions that consume randomness
- Define **deterministic mode** for regression tests and **non-deterministic/live mode** for exploratory demos
- Document floating-point and parallel-execution effects that may prevent bit-identical results across machines

Per `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-13:

- Manifest SHALL declare **RNG algorithm + named streams**
- Binding records **streams consumed**
- Snapshot header includes **RNG stream-set hash**
- Branch/ensemble stream-forking rule: identical inputs ⇒ identical futures; noise realisations must not masquerade as independent ensemble evidence
- **Reproducibility class declared** (bit vs tolerance, cross-machine caveats)

Per `SIMULATOR_MANIFEST_AND_NEGOTIATION_PROTOCOL.md` §3.9:

- Stream topology: `streamID = hash(masterSeed, subsystem)` (adding a sensor must not reseed the wind — test it)
- Reproducibility class: bit-identical same arch/build vs tolerance-identical cross-machine; variable-step/GPU/parallel-reduction caveats declared
- Every randomness consumer listed

Per `CLARIFIED_TASK_AMENDMENTS.md` GR-2: sim time is integer tick×dt, never accumulated float, never wall-clock (relevant to RNG determinism because time must be deterministic).

---

## 4. Deterministic mode vs live mode

Per issue #62:

- **Deterministic mode:** for regression tests — reproducible with same configuration and command schedule
- **Non-deterministic/live mode:** for exploratory demos

Per DEC-06 (`EXPERT_PANEL_METHODOLOGY_AND_DECISIONS.md` §5): three promises stated verbatim:
1. Headless re-simulation bit-exact on same arch/build
2. Playback exact
3. Live human runs explicitly *not* bit-reproducible

Tolerance changes need signed model-change record.

---

## 5. Seed record format

Per issue #62, the seed record SHALL include:

- Master seed
- Stream seeds (per subsystem)
- Scenario seed overrides
- User actions that consume randomness

Per `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment: binding records streams consumed; snapshot header includes RNG stream-set hash.

Per `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-43 (related): per-member seed `hash(master_seed, member_index)` on independent streams.

---

## 6. Branch/ensemble stream-forking rule

Per `CLARIFIED_TASK_AMENDMENTS.md` §2 amendment to SIM-13:

- Identical inputs ⇒ identical futures
- Noise realisations must not masquerade as independent ensemble evidence
- Branch/ensemble stream-forking rule defined

---

## 7. Measurable acceptance criteria

Per issue #62, plus the clarified amendment:

| # | Acceptance criterion | Traceability |
|---|---|---|
| AC-1 | Repeating a run with the same configuration and command schedule reproduces stochastic inputs within tolerance | Issue #62 acceptance criteria |
| AC-2 | Seeded RNG with independent streams per run and subsystem | Issue #62 detailed work |
| AC-3 | Adding a sensor does not silently change the wind sequence | Issue #62 detailed work |
| AC-4 | Records: master seed, stream seeds, scenario seed overrides, user actions consuming randomness | Issue #62 detailed work |
| AC-5 | Deterministic mode for regression tests; non-deterministic/live mode for exploratory demos | Issue #62 detailed work |
| AC-6 | Floating-point and parallel-execution effects documented that may prevent bit-identical results across machines | Issue #62 detailed work |
| AC-7 | Manifest declares RNG algorithm + named streams | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-13 amendment |
| AC-8 | Binding records streams consumed | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-13 amendment |
| AC-9 | Snapshot header includes RNG stream-set hash | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-13 amendment |
| AC-10 | Branch/ensemble stream-forking rule: identical inputs ⇒ identical futures | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-13 amendment |
| AC-11 | Reproducibility class declared (bit vs tolerance, cross-machine caveats) | `CLARIFIED_TASK_AMENDMENTS.md` §2 SIM-13 amendment |

**Gate G4 (data/time/determinism):** RNG stream + reproducibility rule (`CLARIFIED_TASK_AMENDMENTS.md` §4 G4).

---

## 8. Dependencies

- Depends on: SIM-12 (issue #62)

---