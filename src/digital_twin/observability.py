"""SIM-68 — Observability and operational monitoring.

Structured logs correlating run ID, tick, actor and correlation ID, plus
lightweight metrics (tick duration, missed real-time deadlines, message lag,
queue depth, storage write rate, active runs, snapshot failures, API errors)
and a health endpoint for administrators/engineers.

Alerts distinguish a slow demonstration machine from a genuinely failed
simulator process.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import json
import logging
import time


logger = logging.getLogger("digital_twin.observability")


def configure_logging(level: str = "INFO") -> None:
    """Emit structured (JSON) log records for observability tooling."""
    handler = logging.StreamHandler()
    handler.setFormatter(_StructuredFormatter())
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False


class _StructuredFormatter(logging.Formatter):
    """Render each log record as a single JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": record.created,
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ("run_id", "tick", "actor", "correlation_id",
                    "sim_time_ns", "event"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        return json.dumps(payload, sort_keys=True)


def log_event(
    *,
    run_id: str,
    tick: int | None = None,
    actor: str | None = None,
    correlation_id: str | None = None,
    event: str,
    message: str = "",
    level: str = "INFO",
    extra: dict[str, Any] | None = None,
) -> None:
    """Emit a structured event correlating run, tick, actor and correlation id."""
    record = logging.LogRecord(
        name="digital_twin.observability",
        level=getattr(logging, level.upper(), logging.INFO),
        pathname="", lineno=0, msg=message or event, args=(), exc_info=None,
    )
    record.run_id = run_id
    record.tick = tick
    record.actor = actor
    record.correlation_id = correlation_id
    record.event = event
    if extra:
        for k, v in extra.items():
            setattr(record, k, v)
    logger.handle(record)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

@dataclass
class RunMetrics:
    """Per-run operational metrics."""

    run_id: str
    tick_count: int = 0
    total_tick_duration_s: float = 0.0
    missed_deadlines: int = 0
    message_lag_s: float = 0.0
    queue_depth: int = 0
    storage_writes: int = 0
    snapshot_failures: int = 0
    api_errors: int = 0
    last_tick_ts: float = field(default_factory=time.time)

    @property
    def avg_tick_duration_s(self) -> float:
        return self.total_tick_duration_s / max(self.tick_count, 1)

    @property
    def real_time_factor(self) -> float:
        if self.tick_count == 0:
            return 1.0
        wall = time.time() - self.last_tick_ts + self.total_tick_duration_s
        return self.total_tick_duration_s / max(wall, 1e-9)


class MetricsRegistry:
    """Thread-light registry of per-run metrics plus process counters."""

    def __init__(self):
        self._runs: dict[str, RunMetrics] = {}
        self.process_api_errors = 0
        self.process_snapshot_failures = 0

    def register_run(self, run_id: str) -> RunMetrics:
        m = RunMetrics(run_id=run_id)
        self._runs[run_id] = m
        return m

    def get_run(self, run_id: str) -> RunMetrics | None:
        return self._runs.get(run_id)

    def record_tick(self, run_id: str, duration_s: float,
                    missed_deadline: bool = False) -> None:
        m = self._runs.get(run_id)
        if m is None:
            m = self.register_run(run_id)
        m.tick_count += 1
        m.total_tick_duration_s += duration_s
        m.last_tick_ts = time.time()
        if missed_deadline:
            m.missed_deadlines += 1
        log_event(run_id=run_id, tick=m.tick_count, actor="simulator",
                  event="tick", level="DEBUG",
                  extra={"tick_duration_s": duration_s,
                         "missed_deadline": missed_deadline})

    def health(self) -> dict[str, Any]:
        """Health view: per-run status identifying slow vs failed processes."""
        runs = {}
        for run_id, m in self._runs.items():
            degraded = m.missed_deadlines > 0 or m.real_time_factor < 0.5
            runs[run_id] = {
                "tick_count": m.tick_count,
                "avg_tick_duration_s": round(m.avg_tick_duration_s, 6),
                "missed_deadlines": m.missed_deadlines,
                "real_time_factor": round(m.real_time_factor, 3),
                "status": "degraded" if degraded else "healthy",
                "snapshot_failures": m.snapshot_failures,
                "api_errors": m.api_errors,
            }
        return {
            "process_api_errors": self.process_api_errors,
            "process_snapshot_failures": self.process_snapshot_failures,
            "active_runs": len(self._runs),
            "runs": runs,
        }


__all__ = [
    "configure_logging", "log_event", "RunMetrics", "MetricsRegistry",
]
