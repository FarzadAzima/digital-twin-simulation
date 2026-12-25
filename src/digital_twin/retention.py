"""SIM-70 — Data retention, archival and cleanup.

Defines retention by run type, archive/export of run complete packages, safe
deletion workflows with confirmation and audit, and storage reports by
project, run, template and artifact type.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from datetime import datetime, timezone, timedelta
import uuid


class RunType(str):
    REFERENCE = "reference"   # retained indefinitely (golden runs)
    TRAINING = "training"     # retained for a defined period
    FAILED = "failed"         # purged sooner
    TEST = "test"             # purged soonest
    ENSEMBLE = "ensemble"     # raw HF downsampled after summarisation


# Default retention periods (days) by run type.
DEFAULT_RETENTION_DAYS: dict[str, int | None] = {
    RunType.REFERENCE: None,        # indefinitely
    RunType.TRAINING: 90,
    RunType.FAILED: 14,
    RunType.TEST: 7,
    RunType.ENSEMBLE: 30,           # raw downsampled after summarisation
}


@dataclass
class RunRecord:
    """Lightweight record describing a stored run."""

    run_id: str
    project: str
    template: str
    run_type: str
    status: str
    created_at: str
    size_bytes: int = 0
    artifact_type: str = "run_package"


@dataclass
class RetentionPolicy:
    retention_days: dict[str, int | None] = field(
        default_factory=lambda: dict(DEFAULT_RETENTION_DAYS)
    )

    def retention_period(self, run_type: str) -> int | None:
        return self.retention_days.get(run_type)

    def should_retain(self, run: RunRecord, now: datetime | None = None) -> bool:
        """Return True if the run should still be retained."""
        period = self.retention_period(run.run_type)
        if period is None:
            return True  # reference/golden retained indefinitely
        if now is None:
            now = datetime.now(timezone.utc)
        created = datetime.fromisoformat(run.created_at.replace("Z", "+00:00"))
        age_days = (now - created).total_seconds() / 86400.0
        return age_days <= period


class RetentionManager:
    """Manages archival, export and cleanup of run packages."""

    def __init__(self, policy: RetentionPolicy | None = None):
        self.policy = policy or RetentionPolicy()
        self._runs: dict[str, RunRecord] = {}
        self._audit: list[dict[str, Any]] = []

    def register_run(self, run: RunRecord) -> None:
        self._runs[run.run_id] = run

    def export_package(self, run_id: str) -> dict[str, Any] | None:
        """Export a run complete package; archived runs remain readable."""
        run = self._runs.get(run_id)
        if run is None:
            return None
        self._audit.append(
            {"action": "export", "run_id": run_id, "actor": "system",
             "ts": datetime.now(timezone.utc).isoformat()}
        )
        return {
            "run_id": run.run_id,
            "project": run.project,
            "template": run.template,
            "run_type": run.run_type,
            "status": run.status,
            "size_bytes": run.size_bytes,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "classification": "simulation_training_only",
        }

    def delete_run(self, run_id: str, confirmed: bool = False,
                   actor: str = "system") -> bool:
        """Safe deletion with confirmation and audit."""
        run = self._runs.get(run_id)
        if run is None:
            return False
        if not confirmed:
            raise ValueError(f"deletion of {run_id} requires confirmation")
        del self._runs[run_id]
        self._audit.append(
            {"action": "delete", "run_id": run_id, "actor": actor,
             "ts": datetime.now(timezone.utc).isoformat()}
        )
        return True

    def cleanup(self, now: datetime | None = None, actor: str = "system") -> list[str]:
        """Purge runs past their retention period. Returns deleted run ids."""
        if now is None:
            now = datetime.now(timezone.utc)
        deleted: list[str] = []
        for run_id, run in list(self._runs.items()):
            if not self.policy.should_retain(run, now=now):
                del self._runs[run_id]
                deleted.append(run_id)
                self._audit.append(
                    {"action": "cleanup_purge", "run_id": run_id, "actor": actor,
                     "run_type": run.run_type,
                     "ts": now.isoformat()}
                )
        return deleted

    def storage_report(self) -> dict[str, Any]:
        """Storage usage by project, run, template and artifact type."""
        by_project: dict[str, int] = {}
        by_template: dict[str, int] = {}
        by_type: dict[str, int] = {}
        total = 0
        for run in self._runs.values():
            total += run.size_bytes
            by_project[run.project] = by_project.get(run.project, 0) + run.size_bytes
            by_template[run.template] = by_template.get(run.template, 0) + run.size_bytes
            by_type[run.artifact_type] = by_type.get(run.artifact_type, 0) + run.size_bytes
        return {
            "total_bytes": total,
            "run_count": len(self._runs),
            "by_project": by_project,
            "by_template": by_template,
            "by_artifact_type": by_type,
        }

    def audit_log(self) -> list[dict[str, Any]]:
        return list(self._audit)

    def get_count(self) -> int:
        return len(self._runs)


__all__ = [
    "RunType", "RunRecord", "RetentionPolicy", "RetentionManager",
    "DEFAULT_RETENTION_DAYS",
]
