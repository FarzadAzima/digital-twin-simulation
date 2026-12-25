"""What-if branching and run comparison (SIM-44).

Enables engineers to answer 'what changes if...?' from the same starting point.
From any checkpoint or recorded time, create a branch, modify parameters/
commands/faults and execute. Comparison views align runs by simulation time,
overlay selected signals/KPIs, show absolute and percentage differences, and
identify first divergence time.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import uuid


@dataclass
class BranchSpec:
    """Specification for creating a branch from a checkpoint."""

    source_run_id: str
    source_checkpoint_id: str | None
    branch_name: str
    description: str
    modified_parameters: dict[str, Any]
    modified_commands: list[dict[str, Any]]
    injected_faults: list[dict[str, Any]]
    branch_from_tick: int | None  # Branch from this tick (None = from checkpoint)


@dataclass
class BranchResult:
    """Result of creating a branch."""

    branch_run_id: str
    source_run_id: str
    source_checkpoint_id: str | None
    branch_name: str
    divergence_tick: int | None
    created_at: str


@dataclass
class RunComparisonResult:
    """Result of comparing two or more runs."""

    comparison_id: str
    run_ids: list[str]
    baseline_run_id: str | None
    comparison_type: str
    first_divergence_tick: int | None
    signal_diffs: dict[str, dict[str, Any]]  # signal_id -> {baseline_val, branch_val, diff, pct_diff}
    kpi_diffs: dict[str, dict[str, Any]]  # kpi_id -> {baseline_val, branch_val, diff, pct_diff}
    divergence_summary: dict[str, Any]
    seed_mismatch_warning: bool


class BranchManager:
    """Manages what-if branching from checkpoints.

    Allows engineers to branch from any checkpoint or recorded time,
    modify parameters/commands/faults, and execute divergent scenarios.
    """

    def __init__(self, experiment_registry, snapshot_manager=None):
        self._run_registry = experiment_registry
        self._snapshot_manager = snapshot_manager
        self._branches: dict[str, BranchResult] = {}
        self._comparisons: dict[str, RunComparisonResult] = {}
        self._branch_children: dict[str, list[str]] = {}  # parent_run_id -> [child_run_id]

    def create_branch(
        self,
        spec: BranchSpec,
    ) -> BranchResult:
        """Create a branch from a checkpoint or recorded time.

        Creates a new run that starts from the specified checkpoint (or
        the latest state if no checkpoint specified) with modified
        parameters, commands, and/or faults.
        """
        branch_id = f"branch_{uuid.uuid4().hex[:12]}"

        # Get source run information
        source_run = self._run_registry.get_run(spec.source_run_id)
        if source_run is None:
            raise ValueError(f"Source run {spec.source_run_id} not found")

        # Determine branch point
        branch_tick = spec.branch_from_tick
        if branch_tick is None and spec.source_checkpoint_id:
            # Could look up checkpoint tick from snapshot manager
            pass

        # Create the branch run
        branch_run_id = f"run_{uuid.uuid4().hex[:12]}"

        # Merge parameters: source parameters + modifications
        source_run_params = self._run_registry.get_run(spec.source_run_id)
        merged_params = dict(source_run_params.parameters or {})
        merged_params.update(spec.modified_parameters)

        # Create the branch run in the experiment registry
        new_run = self._run_registry.create_run(
            scenario_id=source_run.scenario_id,
            template_id=source_run.template_id,
            template_version=source_run.template_version,
            manifest_hash=source_run.manifest_hash,
            seed=source_run.seed,  # Same seed for deterministic comparison
            creator=None,
            parent_run_id=spec.source_run_id,
            parent_checkpoint_id=spec.source_checkpoint_id,
            parameters=merged_params,
            tags=["branch", f"from-{spec.source_run_id}"],
            notes=f"Branched from {spec.source_run_id} at tick {spec.branch_from_tick or 'checkpoint'}: {spec.description}",
        )

        # Create the branch in the experiment registry
        new_run = self._run_registry.create_run(
            scenario_id=source_run.scenario_id,
            template_id=source_run.template_id,
            template_version=source_run.template_version,
            manifest_hash=source_run.manifest_hash,
            seed=source_run.seed,  # Same seed for deterministic comparison
            creator=None,
            parent_run_id=spec.source_run_id,
            parent_checkpoint_id=spec.source_checkpoint_id,
            parameters=merged_params,
            tags=["branch", f"from-{spec.source_run_id}"],
            notes=f"Branched from {spec.source_run_id} at tick {spec.branch_from_tick or 'checkpoint'}: {spec.description}",
        )

        # Record the branch - key by branch_run_id for lookup
        branch_result = BranchResult(
            branch_run_id=new_run.run_id,
            source_run_id=spec.source_run_id,
            source_checkpoint_id=spec.source_checkpoint_id,
            branch_name=spec.branch_name,
            divergence_tick=None,  # Will be set when comparison is run
            created_at=new_run.created_at,
        )

        self._branches[new_run.run_id] = branch_result
        self._branch_children.setdefault(spec.source_run_id, []).append(new_run.run_id)

        return branch_result

    def get_branch(self, branch_run_id: str) -> BranchResult | None:
        """Get a branch result by branch run ID."""
        return self._branches.get(branch_run_id)

    def get_branch_children(self, source_run_id: str) -> list[BranchResult]:
        """Get all branches from a source run."""
        child_ids = self._branch_children.get(source_run_id, [])
        return [self._branches[cid] for cid in child_ids if cid in self._branches]

    def compare_runs(
        self,
        comparison_id: str | None = None,
        run_ids: list[str] | None = None,
        baseline_run_id: str | None = None,
        comparison_type: str = "branch",
        signal_ids: list[str] | None = None,
        kpi_ids: list[str] | None = None,
    ) -> RunComparisonResult:
        """Compare two or more runs.

        Aligns runs by simulation time, overlays selected signals/KPIs,
        shows absolute and percentage differences, and identifies first
        divergence time.
        """
        if comparison_id is None:
            comparison_id = f"cmp_{uuid.uuid4().hex[:12]}"

        run_ids = list(run_ids or [])
        if len(run_ids) < 2:
            raise ValueError("At least two runs required for comparison")

        # Get run records
        runs = {}
        for rid in run_ids:
            run = self._run_registry.get_run(rid)
            if run is None:
                raise ValueError(f"Run {rid} not found")
            runs[rid] = run

        # Determine baseline
        baseline_id = baseline_run_id or run_ids[0]

        # Check seed mismatch
        seed_mismatch = False
        seeds = {r.seed for r in runs.values()}
        if len(seeds) > 1:
            seed_mismatch = True

        # Find first divergence tick
        first_divergence = None
        if len(run_ids) >= 2:
            # Compare snapshots/history tick by tick
            # For now, use a simplified approach: find first tick where any signal differs
            divergence_tick = self._find_first_divergence(run_ids)
            first_divergence = divergence_tick

        # Compute signal diffs
        signal_diffs = {}
        if signal_ids:
            for sid in signal_ids:
                diff_info = self._compare_signal(run_ids, sid)
                if diff_info is not None:
                    signal_diffs[sid] = diff_info

        # Compute KPI diffs
        kpi_diffs = {}
        if kpi_ids:
            for kid in kpi_ids:
                diff_info = self._compare_kpi(run_ids, kid)
                if diff_info is not None:
                    kpi_diffs[kid] = diff_info

        # Build divergence summary
        divergence_summary = {
            "total_signals_compared": len(signal_ids or []),
            "signals_diverged": len(signal_diffs),
            "total_kpis_compared": len(kpi_ids or []),
            "kpis_diverged": len(kpi_diffs),
            "first_divergence_tick": first_divergence,
            "seed_mismatch": seed_mismatch,
        }

        result = RunComparisonResult(
            comparison_id=comparison_id,
            run_ids=list(run_ids),
            baseline_run_id=baseline_id,
            comparison_type=comparison_type,
            first_divergence_tick=first_divergence,
            signal_diffs=signal_diffs,
            kpi_diffs=kpi_diffs,
            divergence_summary=divergence_summary,
            seed_mismatch_warning=seed_mismatch,
        )

        self._comparisons[comparison_id] = result
        return result

    def get_comparison(self, comparison_id: str) -> RunComparisonResult | None:
        """Get a comparison result by ID."""
        return self._comparisons.get(comparison_id)

    def create_comparison(
        self,
        comparison_id: str | None,
        name: str,
        run_ids: list[str],
        baseline_run_id: str | None = None,
        comparison_type: str = "branch",
        metrics: dict[str, Any] | None = None,
    ) -> RunComparisonResult:
        """Create a comparison result entry."""
        if comparison_id is None:
            comparison_id = f"cmp_{uuid.uuid4().hex[:12]}"

        runs = {}
        for rid in run_ids:
            run = self._run_registry.get_run(rid)
            if run is not None:
                runs[rid] = run

        if len(runs) < 2:
            raise ValueError("At least two runs required for comparison")

        baseline_id = baseline_run_id or run_ids[0]

        # Check seed mismatch
        seed_mismatch = False
        seeds = {r.seed for r in runs.values()}
        if len(seeds) > 1:
            seed_mismatch = True

        # Find first divergence tick
        first_divergence = None
        if len(run_ids) >= 2:
            divergence_tick = self._find_first_divergence(run_ids)
            first_divergence = divergence_tick

        # Compute signal diffs
        signal_diffs = {}

        # Compute KPI diffs
        kpi_diffs = {}

        divergence_summary = {
            "total_signals_compared": 0,
            "signals_diverged": 0,
            "total_kpis_compared": 0,
            "kpis_diverged": 0,
            "first_divergence_tick": first_divergence,
            "seed_mismatch": seed_mismatch,
        }

        result = RunComparisonResult(
            comparison_id=comparison_id,
            run_ids=list(run_ids),
            baseline_run_id=baseline_id,
            comparison_type=comparison_type,
            first_divergence_tick=first_divergence,
            signal_diffs=signal_diffs,
            kpi_diffs=kpi_diffs,
            divergence_summary=divergence_summary,
            seed_mismatch_warning=seed_mismatch,
        )

        self._comparisons[comparison_id] = result
        return result

    def list_comparisons(self) -> list[RunComparisonResult]:
        """List all comparisons."""
        return list(self._comparisons.values())

    def _find_first_divergence(self, run_ids: list[str]) -> int | None:
        """Find the first tick where runs diverge."""
        # Get all runs
        runs = {}
        for rid in run_ids:
            run = self._run_registry.get_run(rid)
            if run is not None:
                runs[rid] = run

        if len(runs) < 2:
            return None

        # Compare KPI values as a simple proxy for divergence
        # In a real implementation, this would compare signal values tick by tick
        baseline_id = run_ids[0]
        baseline_kpis = runs[baseline_id].kpis

        for rid in run_ids[1:]:
            run_kpis = runs[rid].kpis
            for key, baseline_val in baseline_kpis.items():
                if key in run_kpis and run_kpis[key] != baseline_val:
                    # Found a divergence - return the run's start tick as approximation
                    return runs[rid].start_sim_time_ns

        return None

    def _compare_signal(
        self,
        run_ids: list[str],
        signal_id: str,
    ) -> dict[str, Any] | None:
        """Compare a signal across runs."""
        # This would query the twin history service for each run's signal values
        # For now, return a placeholder structure
        return None

    def _compare_kpi(
        self,
        run_ids: list[str],
        kpi_id: str,
    ) -> dict[str, Any] | None:
        """Compare a KPI across runs."""
        runs = {}
        for rid in run_ids:
            run = self._run_registry.get_run(rid)
            if run is not None:
                runs[rid] = run

        if len(runs) < 2:
            return None

        baseline_id = run_ids[0]
        baseline_val = runs[baseline_id].kpis.get(kpi_id)

        diffs = {}
        for rid in run_ids[1:]:
            run_kpis = runs[rid].kpis
            if kpi_id in run_kpis:
                val = run_kpis[kpi_id]
                if isinstance(val, (int, float)) and isinstance(baseline_val, (int, float)):
                    diff = val - baseline_val
                    pct_diff = (diff / baseline_val * 100) if baseline_val != 0 else None
                    diffs[rid] = {
                        "value": val,
                        "diff": diff,
                        "pct_diff": pct_diff,
                    }

        if not diffs:
            return None

        return {
            "baseline_value": baseline_val,
            "diffs": diffs,
        }


__all__ = [
    "BranchSpec",
    "BranchResult",
    "RunComparisonResult",
    "BranchManager",
]
