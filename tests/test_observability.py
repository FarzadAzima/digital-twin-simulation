"""SIM-68 — Observability and operational monitoring.

Covers:
  - structured logs correlating run ID, tick, actor, correlation ID
  - per-run metrics: tick duration, missed deadlines, message lag,
    queue depth, storage write rate, active runs, snapshot/API errors
  - health endpoint identifying which run/process caused a delay
  - alerts distinguish slow machine from failed process
"""

from __future__ import annotations

import logging

from digital_twin.observability import (
    configure_logging, log_event, RunMetrics, MetricsRegistry,
)


def test_structured_log_correlates_run_tick_actor_correlation_id():
    """Every structured log record carries run_id, tick, actor, correlation_id."""
    import logging
    import json
    from digital_twin.observability import (
        configure_logging, log_event, logger, _StructuredFormatter,
    )
    configure_logging("INFO")
    captured: list[str] = []

    class _Sink(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(self.format(record))

    sink = _Sink()
    sink.setFormatter(_StructuredFormatter())
    logger.addHandler(sink)
    try:
        log_event(
            run_id="run-42", tick=7, actor="operator-alice",
            correlation_id="corr-abc-123", event="fault_injected",
            message="bearing fault severity 0.4",
        )
        assert captured, "no structured log record captured"
        obj = json.loads(captured[-1])
        assert obj["run_id"] == "run-42"
        assert obj["tick"] == 7
        assert obj["actor"] == "operator-alice"
        assert obj["correlation_id"] == "corr-abc-123"
        assert obj["event"] == "fault_injected"
        assert obj["level"] == "INFO"
    finally:
        logger.handlers.clear()


def test_health_identifies_slow_run_vs_failed_process():
    """Health view flags a degraded run separately from process-level errors."""
    registry = MetricsRegistry()
    # A slow demo machine: many missed deadlines -> degraded run
    m = registry.register_run("slow-demo")
    for _ in range(10):
        registry.record_tick("slow-demo", 0.5, missed_deadline=True)
    # A genuinely failed process: snapshot/api errors at process level
    registry.process_snapshot_failures = 3
    registry.process_api_errors = 1

    health = registry.health()
    assert health["active_runs"] == 1
    run = health["runs"]["slow-demo"]
    assert run["status"] == "degraded"
    assert run["missed_deadlines"] == 10
    assert health["process_snapshot_failures"] == 3
    assert health["process_api_errors"] == 1
    # Operator can identify which run caused the delay
    assert run["tick_count"] == 10


def test_per_run_metrics_collect_tick_duration_and_deadlines():
    """Per-run metrics accumulate tick duration and missed deadlines."""
    registry = MetricsRegistry()
    m = registry.register_run("run-1")
    registry.record_tick("run-1", 0.005, missed_deadline=False)
    registry.record_tick("run-1", 0.020, missed_deadline=True)
    registry.record_tick("run-1", 0.004, missed_deadline=False)
    assert m.tick_count == 3
    assert m.missed_deadlines == 1
    assert abs(m.avg_tick_duration_s - (0.005 + 0.020 + 0.004) / 3) < 1e-9


def test_health_identifies_slow_run_vs_failed_process():
    """Health view flags a degraded run separately from process-level errors."""
    registry = MetricsRegistry()
    # A slow demo machine: many missed deadlines -> degraded run
    m = registry.register_run("slow-demo")
    for _ in range(10):
        registry.record_tick("slow-demo", 0.5, missed_deadline=True)
    # A genuinely failed process: snapshot/api errors at process level
    registry.process_snapshot_failures = 3
    registry.process_api_errors = 1

    health = registry.health()
    assert health["active_runs"] == 1
    run = health["runs"]["slow-demo"]
    assert run["status"] == "degraded"
    assert run["missed_deadlines"] == 10
    assert health["process_snapshot_failures"] == 3
    assert health["process_api_errors"] == 1
    # Operator can identify which run caused the delay
    assert run["tick_count"] == 10


def test_healthy_run_when_no_missed_deadlines():
    """A run keeping up with real time is healthy."""
    registry = MetricsRegistry()
    m = registry.register_run("run-ok")
    for _ in range(5):
        registry.record_tick("run-ok", 0.001, missed_deadline=False)
    health = registry.health()
    assert health["runs"]["run-ok"]["status"] == "healthy"


__all__ = []
