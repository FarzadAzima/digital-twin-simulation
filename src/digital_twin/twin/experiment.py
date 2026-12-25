"""Experiment/run registry and lineage (SIM-42).

Registers every simulation run with scenario and template versions, seed,
creator, parent run/checkpoint, status, start/end times, outputs, and artifacts.
Supports naming, tags, notes, search/filter, duplication, comparison selection,
and lineage tracking (baseline → checkpoint branch → parameter change → result).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import uuid
from datetime import datetime, timezone


@dataclass
class RunRecord:
    """A registered simulation run."""

    run_id: str
    scenario_id: str
    template_id: str
    template_version: str
    manifest_hash: str
    binding_id: str | None
    seed: int
    creator: str | None
    parent_run_id: str | None
    parent_checkpoint_id: str | None
    status: str  # CREATED, RUNNING, PAUSED, COMPLETED, FAILED, ABORTED
    parameters: dict[str, Any]
    tags: list[str]
    notes: str
    start_sim_time_ns: int | None
    end_sim_time_ns: int | None
    start_wall_time_s: float | None
    end_wall_time_s: float | None
    kpis: dict[str, Any]
    artifacts: list[str]
    created_at: str


@dataclass
class ExperimentBatch:
    """A batch of related runs (ensemble, sweep, optimisation)."""

    batch_id: str
    name: str
    description: str
    scenario_id: str
    template_id: str
    member_run_ids: list[str]
    parameter_variants: list[dict[str, Any]]
    status: str  # PENDING, RUNNING, COMPLETED, FAILED
    created_at: str
    tags: list[str]


@dataclass
class RunComparison:
    """Comparison between two or more runs."""

    comparison_id: str
    name: str
    run_ids: list[str]
    baseline_run_id: str | None
    comparison_type: str  # branch, parameter_sweep, ensemble
    metrics: dict[str, Any]
    first_divergence_tick: int | None
    created_at: str


class ExperimentRegistry:
    """Registry for simulation runs and experiment batches.

    Tracks every run with full provenance, lineage, and comparison support.
    """

    def __init__(self):
        self._runs: dict[str, RunRecord] = {}
        self._batches: dict[str, ExperimentBatch] = {}
        self._comparisons: dict[str, RunComparison] = {}
        self._runs_by_scenario: dict[str, list[str]] = {}
        self._runs_by_template: dict[str, list[str]] = {}
        self._runs_by_status: dict[str, list[str]] = {}
        self._run_children: dict[str, list[str]] = {}  # parent_run_id -> [child_run_id]

    def create_run(
        self,
        scenario_id: str,
        template_id: str,
        template_version: str,
        manifest_hash: str,
        seed: int,
        creator: str | None = None,
        parent_run_id: str | None = None,
        parent_checkpoint_id: str | None = None,
        parameters: dict[str, Any] | None = None,
        tags: list[str] | None = None,
        notes: str | None = None,
        binding_id: str | None = None,
    ) -> RunRecord:
        """Create a new run record."""
        run_id = f"run_{uuid.uuid4().hex[:12]}"
        now = self._now()

        run = RunRecord(
            run_id=run_id,
            scenario_id=scenario_id,
            template_id=template_id,
            template_version=template_version,
            manifest_hash=manifest_hash,
            binding_id=binding_id,
            seed=seed,
            creator=creator,
            parent_run_id=parent_run_id,
            parent_checkpoint_id=parent_checkpoint_id,
            status="CREATED",
            parameters=parameters or {},
            tags=tags or [],
            notes=notes or "",
            start_sim_time_ns=None,
            end_sim_time_ns=None,
            start_wall_time_s=None,
            end_wall_time_s=None,
            kpis={},
            artifacts=[],
            created_at=now,
        )

        self._runs[run_id] = run
        self._runs_by_scenario.setdefault(scenario_id, []).append(run_id)
        self._runs_by_template.setdefault(template_id, []).append(run_id)
        self._runs_by_status.setdefault("CREATED", []).append(run_id)

        # Track lineage
        if parent_run_id:
            self._run_children.setdefault(parent_run_id, []).append(run_id)

        return run

    def get_run(self, run_id: str) -> RunRecord | None:
        """Get a run by ID."""
        return self._runs.get(run_id)

    def list_runs(
        self,
        scenario_id: str | None = None,
        template_id: str | None = None,
        status: str | None = None,
    ) -> list[RunRecord]:
        """List runs with optional filtering."""
        if scenario_id:
            run_ids = self._runs_by_scenario.get(scenario_id, [])
        elif template_id:
            run_ids = self._runs_by_template.get(template_id, [])
        elif status:
            run_ids = self._runs_by_status.get(status, [])
        else:
            run_ids = list(self._runs.keys())

        return [self._runs[rid] for rid in run_ids if rid in self._runs]

    def update_run_status(self, run_id: str, status: str) -> bool:
        """Update run status."""
        run = self._runs.get(run_id)
        if run is None:
            return False

        # Remove from old status index
        old_status = run.status
        if old_status in self._runs_by_status:
            self._runs_by_status[old_status] = [
                rid for rid in self._runs_by_status[old_status] if rid != run_id
            ]

        run.status = status
        self._runs_by_status.setdefault(status, []).append(run_id)
        return True

    def update_run_timing(
        self,
        run_id: str,
        start_sim_time_ns: int | None = None,
        end_sim_time_ns: int | None = None,
        start_wall_time_s: float | None = None,
        end_wall_time_s: float | None = None,
    ) -> bool:
        """Update run timing information."""
        run = self._runs.get(run_id)
        if run is None:
            return False

        if start_sim_time_ns is not None:
            run.start_sim_time_ns = start_sim_time_ns
        if end_sim_time_ns is not None:
            run.end_sim_time_ns = end_sim_time_ns
        if start_wall_time_s is not None:
            run.start_wall_time_s = start_wall_time_s
        if end_wall_time_s is not None:
            run.end_wall_time_s = end_wall_time_s

        return True

    def update_run_kpis(self, run_id: str, kpis: dict[str, Any]) -> bool:
        """Update run KPI results."""
        run = self._runs.get(run_id)
        if run is None:
            return False
        run.kpis = kpis
        return True

    def add_run_artifact(self, run_id: str, artifact_path: str) -> bool:
        """Add an artifact path to a run."""
        run = self._runs.get(run_id)
        if run is None:
            return False
        run.artifacts.append(artifact_path)
        return True

    def add_run_tag(self, run_id: str, tag: str) -> bool:
        """Add a tag to a run."""
        run = self._runs.get(run_id)
        if run is None:
            return False
        if tag not in run.tags:
            run.tags.append(tag)
        return True

    def add_run_note(self, run_id: str, note: str) -> bool:
        """Add a note to a run."""
        run = self._runs.get(run_id)
        if run is None:
            return False
        if run.notes:
            run.notes += f"\n{note}"
        else:
            run.notes = note
        return True

    def get_lineage(self, run_id: str) -> list[str]:
        """Get lineage from a run back to its root ancestor."""
        lineage: list[str] = []
        current = run_id
        visited: set[str] = set()

        while current and current not in visited:
            lineage.append(current)
            visited.add(current)
            run = self._runs.get(current)
            if run is None:
                break
            current = run.parent_run_id

        return lineage

    def get_children(self, run_id: str) -> list[RunRecord]:
        """Get all direct child runs of a run."""
        child_ids = self._run_children.get(run_id, [])
        return [self._runs[cid] for cid in child_ids if cid in self._runs]

    def create_experiment_batch(
        self,
        name: str,
        scenario_id: str,
        template_id: str,
        member_run_ids: list[str],
        parameter_variants: list[dict[str, Any]] | None = None,
        description: str = "",
        tags: list[str] | None = None,
    ) -> ExperimentBatch:
        """Create an experiment batch (ensemble, sweep, etc.)."""
        batch_id = f"batch_{uuid.uuid4().hex[:12]}"
        now = self._now()

        batch = ExperimentBatch(
            batch_id=batch_id,
            name=name,
            description=description,
            scenario_id=scenario_id,
            template_id=template_id,
            member_run_ids=list(member_run_ids),
            parameter_variants=parameter_variants or [],
            status="PENDING",
            created_at=now,
            tags=tags or [],
        )

        self._batches[batch_id] = batch
        return batch

    def get_batch(self, batch_id: str) -> ExperimentBatch | None:
        """Get a batch by ID."""
        return self._batches.get(batch_id)

    def list_batches(self) -> list[ExperimentBatch]:
        """List all experiment batches."""
        return list(self._batches.values())

    def create_comparison(
        self,
        name: str,
        run_ids: list[str],
        baseline_run_id: str | None = None,
        comparison_type: str = "branch",
        metrics: dict[str, Any] | None = None,
    ) -> RunComparison:
        """Create a run comparison."""
        comparison_id = f"cmp_{uuid.uuid4().hex[:12]}"
        now = self._now()

        comparison = RunComparison(
            comparison_id=comparison_id,
            name=name,
            run_ids=list(run_ids),
            baseline_run_id=baseline_run_id,
            comparison_type=comparison_type,
            metrics=metrics or {},
            first_divergence_tick=None,
            created_at=now,
        )

        self._comparisons[comparison_id] = comparison
        return comparison

    def get_comparison(self, comparison_id: str) -> RunComparison | None:
        """Get a comparison by ID."""
        return self._comparisons.get(comparison_id)

    def list_comparisons(self) -> list[RunComparison]:
        """List all comparisons."""
        return list(self._comparisons.values())

    def _now(self) -> str:
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()


__all__ = [
    "RunRecord",
    "ExperimentBatch",
    "RunComparison",
    "ExperimentRegistry",
]
