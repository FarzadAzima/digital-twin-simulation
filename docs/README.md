# Documentation index

Digital-twin-simulation — verification, deployment, operations and docs
(SIM-59 to SIM-72, Milestone M7).

## User-facing
| Document | Purpose |
|---|---|
| `user_guide.md` | Run and interpret reference scenarios (all roles) |
| `worked_examples.md` | Copy-paste examples: wind, dam, faults, replay, RBAC |
| `scenario_authoring.md` | Authoring wind and dam scenarios |
| `fault_catalogue.md` | Faults, signatures, alarms, detection |

## Domain / physics
| Document | Purpose |
|---|---|
| `physics_guide.md` | Wind and dam model equations, parameters, known deviations |
| `domain_validation/sme_review_report.md` | SME review, approved parameters, limitations |

## Operations / deployment
| Document | Purpose |
|---|---|
| `deployment_guide.md` | Docker, compose profiles, ports, startup/shutdown |
| `retention_policy.md` | Data retention, archival, cleanup |

## Developer / API
| Document | Purpose |
|---|---|
| `api_developer.md` | Package layout, key interfaces, adding a domain pack |
| `troubleshooting.md` | Common problems and fixes |

## Test suites (under `tests/`)
| SIM | Test file | Focus |
|---|---|---|
| SIM-59 | `test_physics_verification.py` (+ `tests/golden/`) | Physics vs reference cases |
| SIM-60 | `test_sync_determinism_replay.py` | Sync, determinism, replay |
| SIM-61 | `test_sensors_faults_alarms.py` | Sensors, faults, alarms, diagnostics |
| SIM-62 | `test_performance.py` | Performance, scalability |
| SIM-63 | `test_resilience.py` | Resilience, failure modes |
| SIM-64 | `test_domain_validation.py` | Domain validation, SME approval |
| SIM-65 | `test_usability_roles.py` | Usability, role acceptance |
| SIM-66 | `test_security_tenancy_audit.py` | Security, tenancy, audit |
| SIM-68 | `test_observability.py` | Observability, monitoring |
| SIM-69 | `test_versioning_migration.py` | Versioning, migration |
| SIM-70 | `test_retention_archival.py` | Retention, archival, cleanup |
| SIM-72 | `tests/test_pilot.py` | Pilot demonstration, acceptance gate |

## Deployment artifacts
- `Dockerfile`, `docker-compose.yml` (profiles: demo / workstation / server)
- `scripts/run_demo.py` (reference wind + dam demo)

## Acceptance traceability
- SIM-59: golden datasets pass within documented tolerances
- SIM-60: seeded reruns match; idempotent patches; snapshot recovery
- SIM-61: every catalogue fault has an injection + alarm test
- SIM-67: clean environment runs wind + dam demo via `scripts/run_demo.py`
- SIM-72: pilot script `tests/test_pilot.py` exercises wind + dam end-to-end
