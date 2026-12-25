# syntax=docker/dockerfile:1
# SIM-67 — Package deployment profiles: digital-twin-simulation runtime image.
#
# Profiles (select via docker-compose --profile):
#   demo       - lightweight single-user demo (default)
#   workstation - multi-run engineering workstation
#   server     - shared team server
#
# Build:  docker build -t digital-twin-simulation:1.0.0 .
# Run:    docker compose --profile demo up

FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src \
    SIM_STORAGE_PATH=/data \
    SIM_LOG_LEVEL=INFO \
    SIM_PROFILE=demo \
    SIM_HOST=0.0.0.0 \
    SIM_PORT=8000

# System dependencies (minimal; simulation is pure Python + numpy/pyyaml/pydantic)
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        tini \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first (layer caching)
COPY pyproject.toml ./
RUN pip install --no-cache-dir -e ".[dev]"

# Copy application source
COPY src ./src
COPY tests ./tests
COPY docs ./docs
COPY scripts ./scripts

# Non-root runtime user
RUN useradd --create-home --shell /bin/bash simuser \
    && chown -R simuser:simuser /app /data
USER simuser

# Health endpoint port (administrator/operator view)
EXPOSE 8000

# Storage volume for runs, snapshots, recordings and exports
VOLUME ["/data"]

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "pytest", "tests/", "-q"]
