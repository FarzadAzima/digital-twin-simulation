# SIM-67 — Deployment Guide

Package deployment profiles for the digital-twin-simulation platform. The
system can run locally, on a workstation, on a shared team server, or in a
sandbox (container) environment.

## Deliverables

| Artifact | Location | Purpose |
|---|---|---|
| Container image | `Dockerfile` | Simulator runtime + twin services + UI deps |
| Multi-profile compose | `docker-compose.yml` | demo / workstation / server profiles |
| Demo script | `scripts/run_demo.py` | Reference wind + dam end-to-end demo |
| This guide | `docs/deployment_guide.md` | Ports, dependencies, startup/shutdown |

## Prerequisites

- Docker + Docker Compose (compose profiles), **or**
- Python 3.10+ with `pip` (for local/source execution)

Python runtime dependencies (see `pyproject.toml`):
- `pydantic>=2.7`, `pyyaml>=6.0`, `numpy>=1.26`
- Dev (optional): `pytest>=8`, `ruff>=0.8`, `mypy>=1.8`

## Externalised configuration

All ports, storage paths, resource limits and feature flags are externalised
via environment variables:

| Variable | Default | Description |
|---|---|---|
| `SIM_PROFILE` | `demo` | Deployment profile: demo \| workstation \| server |
| `SIM_STORAGE_PATH` | `/data` | Runs, snapshots, recordings, exports |
| `SIM_LOG_LEVEL` | `INFO` | Structured log level |
| `SIM_HOST` | `0.0.0.0` | Bind host |
| `SIM_PORT` | `8000` | Health / API port |
| `SIM_MAX_CONCURRENT_RUNS` | `4` | Admission quota for concurrent runs |
| `SIM_TAG` | `1.0.0` | Image tag |

## Profiles

### Demo (lightweight single-user)

Intended for a clean machine running the reference wind and dam scenarios.

```bash
docker compose --profile demo up --build
```

The demo profile starts the runtime, waits for the health check, then runs
`scripts/run_demo.py`, which executes the reference wind scenario (start ->
generate -> gust -> cut-out) and the dam scenario (inflow -> level rise ->
gate release) and prints the results.

Expected demo output:
- wind peak power > 0 W and <= 3 MW (rated limit)
- dam level rises under inflow and stays below the 428 m crest

### Engineering workstation (multi-run)

```bash
docker compose --profile workstation up --build
```

Higher concurrency (`SIM_MAX_CONCURRENT_RUNS=8`) and larger resource limits
for parallel ensembles and multi-turbine farms.

### Shared team server

```bash
docker compose --profile server up --build
```

Shared team deployment (`SIM_MAX_CONCURRENT_RUNS=16`) with centralised
storage volume `digital-twin-storage`.

## Source execution (no Docker)

```bash
# Create a virtual environment
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/macOS

pip install -e ".[dev]"

# Run the full verification suite
python -m pytest tests/ -q

# Run the reference wind + dam demo
PYTHONPATH=src python scripts/run_demo.py
```

## Ports

| Port | Service | Notes |
|---|---|---|
| 8000 | Runtime health / API | `SIM_PORT`; exposed in all profiles |

## Storage

Run data (snapshots, recordings, exports) is written to `SIM_STORAGE_PATH`
(default `/data` in containers). The `twin-storage` Docker volume persists
this across container restarts.

## Startup order

1. `digital-twin` service builds the image and runs the health check.
2. Profile runner (`demo-runner` / `workstation-runner` / `server-runner`)
   starts only after the runtime is healthy.

## Shutdown behaviour

- `docker compose down` sends SIGTERM; the runtime drains a best-effort
  checkpoint before terminating each run (SIM-16 `terminate`).
- Runs in `RUNNING` state are transitioned to `ABORTED` on shutdown.
- Completed runs retain their data under `SIM_STORAGE_PATH`.

## Verification

After deployment, confirm a clean environment can run the reference scenarios:

```bash
docker compose --profile demo up --build
# observe: "Demo complete: wind and dam scenarios ran end-to-end."
```

and run the test suite:

```bash
docker compose run --rm digital-twin python -m pytest tests/ -q
```
