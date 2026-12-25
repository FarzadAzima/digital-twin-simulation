"""SIM-70 — Data retention, archival and cleanup.

Covers:
  - retention by run type (reference/training/failed/test/ensemble)
  - archive/export of run complete packages; archived runs remain readable
  - safe deletion with confirmation and audit
  - storage reports by project/run/template/artifact type
  - long/ensemble testing does not exhaust storage unexpectedly
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta

from digital_twin.retention import (
    RunType, RunRecord, RetentionPolicy, RetentionManager, DEFAULT_RETENTION_DAYS,
)


def _run(run_id: str, run_type: str, project: str = "proj-1",
         template: str = "tpl-wind", days_ago: int = 0,
         status: str = "COMPLETED", size_bytes: int = 1000) -> RunRecord:
    created = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return RunRecord(
        run_id=run_id, project=project, template=template, run_type=run_type,
        status=status, created_at=created.isoformat(), size_bytes=size_bytes,
    )


def test_retention_periods_by_run_type():
    """Reference retained indefinitely; test/failed purged sooner."""
    policy = RetentionPolicy()
    assert policy.retention_period(RunType.REFERENCE) is None
    assert policy.retention_period(RunType.TEST) == 7
    assert policy.retention_period(RunType.FAILED) == 14
    assert policy.retention_period(RunType.TRAINING) == 90


def test_reference_golden_run_retained_indefinitely():
    """Reference/golden runs are retained regardless of age."""
    policy = RetentionPolicy()
    now = datetime.now(timezone.utc)
    old_golden = _run("golden-1", RunType.REFERENCE, days_ago=400)
    assert policy.should_retain(old_golden, now=now) is True


def test_test_run_purged_soon():
    """Test runs are purged after 7 days."""
    policy = RetentionPolicy()
    now = datetime.now(timezone.utc)
    old_test = _run("test-1", RunType.TEST, days_ago=10)
    assert policy.should_retain(old_test, now=now) is False
    fresh_test = _run("test-2", RunType.TEST, days_ago=1)
    assert policy.should_retain(fresh_test, now=now) is True


def test_export_package_is_readable_and_classified():
    """Exported run package is readable and labelled as simulation data."""
    mgr = RetentionManager()
    mgr.register_run(_run("run-1", RunType.REFERENCE, size_bytes=5000))
    pkg = mgr.export_package("run-1")
    assert pkg is not None
    assert pkg["run_id"] == "run-1"
    assert pkg["classification"] == "simulation_training_only"
    assert pkg["exported_at"] is not None
    # Re-export remains readable
    assert mgr.export_package("run-1")["run_id"] == "run-1"


def test_export_missing_run_returns_none():
    assert RetentionManager().export_package("no-such-run") is None


def test_safe_deletion_requires_confirmation():
    """Deletion without confirmation raises; with confirmation is audited."""
    mgr = RetentionManager()
    mgr.register_run(_run("run-1", RunType.TEST))
    try:
        mgr.delete_run("run-1", confirmed=False)
        assert False, "deletion must require confirmation"
    except ValueError:
        pass
    assert mgr.delete_run("run-1", confirmed=True, actor="admin") is True
    assert mgr.export_package("run-1") is None
    audit = mgr.audit_log()
    assert any(a["action"] == "delete" and a["actor"] == "admin"
               for a in audit)


def test_cleanup_purges_expired_runs():
    """Cleanup removes runs past retention; keeps reference/training."""
    mgr = RetentionManager()
    now = datetime.now(timezone.utc)
    mgr.register_run(_run("golden", RunType.REFERENCE, days_ago=400))
    mgr.register_run(_run("training", RunType.TRAINING, days_ago=10))
    mgr.register_run(_run("old-test", RunType.TEST, days_ago=10))
    mgr.register_run(_run("old-failed", RunType.FAILED, days_ago=20))
    deleted = mgr.cleanup(now=now, actor="system")
    assert "old-test" in deleted
    assert "old-failed" in deleted
    assert "golden" not in deleted
    assert "training" not in deleted
    assert mgr.get_count() == 2


def test_ensemble_long_run_does_not_exhaust_storage():
    """Many ensemble runs are tracked but cleanup bounds storage growth."""
    mgr = RetentionManager()
    now = datetime.now(timezone.utc)
    # 200 ensemble runs, each 10 MB, 25 days old (within 30-day retention)
    for i in range(200):
        mgr.register_run(_run(f"ens-{i}", RunType.ENSEMBLE,
                              project="proj-ens", template="tpl-wind-farm",
                              days_ago=25, size_bytes=10_000_000))
    report = mgr.storage_report()
    assert report["run_count"] == 200
    assert report["by_template"]["tpl-wind-farm"] == 200 * 10_000_000
    # Cleanup after 31 days purges ensemble raw data
    deleted = mgr.cleanup(now=now + timedelta(days=6), actor="system")
    assert len(deleted) == 200
    assert mgr.get_count() == 0


def test_storage_report_by_project_template_artifact():
    """Storage report breaks down usage by project, template, artifact type."""
    mgr = RetentionManager()
    mgr.register_run(_run("r1", RunType.TRAINING, project="proj-a",
                          template="tpl-wind", size_bytes=1000))
    mgr.register_run(_run("r2", RunType.TRAINING, project="proj-a",
                          template="tpl-dam", size_bytes=2000))
    mgr.register_run(_run("r3", RunType.TEST, project="proj-b",
                          template="tpl-wind", size_bytes=500))
    report = mgr.storage_report()
    assert report["total_bytes"] == 3500
    assert report["run_count"] == 3
    assert report["by_project"]["proj-a"] == 3000
    assert report["by_project"]["proj-b"] == 500
    assert report["by_template"]["tpl-wind"] == 1500
    assert report["by_template"]["tpl-dam"] == 2000


__all__ = []
