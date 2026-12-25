"""Optimisation / what-if decision support (SIM-55).

Search parameter/control choices under defined scenarios and constraints.
Users define variable parameters or control policies, objective functions and
constraints (for example maximise energy subject to vibration limits, or
minimise flood peak subject to downstream discharge and generation targets).
Candidate branches/ensembles are executed, results are ranked, and constraint
violations are reported rather than silently clamped into apparently valid
results.

Depends on: SIM-43 (parallel runs/ensembles), SIM-44 (what-if branching).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable
import hashlib
import uuid
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class OptimisationConstraint:
    """A constraint that candidate results must satisfy."""

    constraint_id: str
    name: str
    signal_id: str  # signal/KPI to constrain
    operator: str  # "<", "<=", ">", ">=", "==", "!="
    threshold: float
    description: str = ""
    severity: str = "hard"  # hard (infeasible if violated) | soft (penalty)

    def evaluate(self, value: float) -> bool:
        """Return True if the constraint is satisfied by value."""
        ops = {
            "<": lambda v, t: v < t,
            "<=": lambda v, t: v <= t,
            ">": lambda v, t: v > t,
            ">=": lambda v, t: v >= t,
            "==": lambda v, t: v == t,
            "!=": lambda v, t: v != t,
        }
        op = ops.get(self.operator)
        if op is None:
            return True  # unknown operator -> unconstrained
        return op(value, self.threshold)

    def violation(self, value: float) -> float | None:
        """Return magnitude of violation (0.0 if satisfied, positive if violated)."""
        if self.evaluate(value):
            return 0.0
        if self.operator in ("<", "<="):
            return max(0.0, value - self.threshold)
        if self.operator in (">", ">="):
            return max(0.0, self.threshold - value)
        if self.operator == "==":
            return abs(value - self.threshold)
        if self.operator == "!=":
            return 0.0 if value != self.threshold else float("inf")
        return None


@dataclass
class OptimisationObjective:
    """An objective to maximise or minimise."""

    objective_id: str
    name: str
    signal_id: str  # signal/KPI to optimise
    direction: str  # "maximise" | "minimise"
    weight: float = 1.0

    def score(self, value: float) -> float:
        """Return a higher-is-better score for the given value."""
        if self.direction == "maximise":
            return self.weight * value
        if self.direction == "minimise":
            return -self.weight * value
        return 0.0


@dataclass
class OptimisationCandidate:
    """A single candidate parameter/control configuration."""

    candidate_id: str
    job_id: str
    parameters: dict[str, Any]
    status: str = "PENDING"  # PENDING, RUNNING, COMPLETED, INFEASIBLE, FAILED
    kpis: dict[str, Any] = field(default_factory=dict)
    constraint_violations: dict[str, float] = field(default_factory=dict)
    feasible: bool = False
    objective_score: float | None = None
    rank: int | None = None
    error: str | None = None
    run_id: str | None = None  # linked run (from SIM-43 ensemble member)


@dataclass
class OptimisationJob:
    """An optimisation job: objectives, constraints, and candidate space."""

    job_id: str
    name: str
    scenario_id: str
    template_id: str
    template_version: str
    parameter_space: dict[str, Any]  # parameter_id -> {"min":, "max":, "values":}
    objectives: list[OptimisationObjective]
    constraints: list[OptimisationConstraint]
    max_candidates: int = 50
    status: str = "PENDING"  # PENDING, RUNNING, COMPLETED, FAILED, CANCELLED
    created_at: str = field(default_factory=_now)
    completed_at: str | None = None

    def add_candidate(self, parameters: dict[str, Any]) -> OptimisationCandidate:
        candidate_id = f"cand_{uuid.uuid4().hex[:12]}"
        return OptimisationCandidate(
            candidate_id=candidate_id,
            job_id=self.job_id,
            parameters=parameters,
        )


@dataclass
class OptimisationResult:
    """Ranked results of an optimisation job."""

    job_id: str
    total_candidates: int
    feasible_count: int
    infeasible_count: int
    failed_count: int
    best_candidate: OptimisationCandidate | None
    ranked_candidates: list[OptimisationCandidate]
    constraint_report: dict[str, Any]
    summary: dict[str, Any]


class OptimisationService:
    """Executes optimisation jobs over a candidate parameter space.

    Candidates are executed as simulation runs (via a run factory that links
    to SIM-43 ensemble execution). Each candidate is evaluated against its
    constraints and objectives. Infeasible candidates are flagged with the
    specific constraints they violated rather than being silently clamped.
    """

    def __init__(
        self,
        experiment_registry,
        run_factory: Callable[[dict[str, Any]], str] | None = None,
    ):
        self._registry = experiment_registry
        self._run_factory = run_factory
        self._jobs: dict[str, OptimisationJob] = {}
        self._candidates: dict[str, OptimisationCandidate] = {}

    def create_job(
        self,
        name: str,
        scenario_id: str,
        template_id: str,
        template_version: str,
        parameter_space: dict[str, Any],
        objectives: list[OptimisationObjective],
        constraints: list[OptimisationConstraint],
        max_candidates: int = 50,
    ) -> OptimisationJob:
        """Create a new optimisation job."""
        job_id = f"opt_{uuid.uuid4().hex[:12]}"
        job = OptimisationJob(
            job_id=job_id,
            name=name,
            scenario_id=scenario_id,
            template_id=template_id,
            template_version=template_version,
            parameter_space=parameter_space,
            objectives=objectives,
            constraints=constraints,
            max_candidates=max_candidates,
        )
        self._jobs[job_id] = job
        return job

    def generate_candidates(
        self,
        job_id: str,
        candidate_parameters: list[dict[str, Any]],
    ) -> list[str]:
        """Generate candidates for a job from explicit parameter sets."""
        job = self._jobs.get(job_id)
        if job is None:
            raise ValueError(f"Job {job_id} not found")
        if len(candidate_parameters) > job.max_candidates:
            raise ValueError(
                f"Too many candidates: {len(candidate_parameters)} > {job.max_candidates}"
            )
        candidate_ids = []
        for params in candidate_parameters:
            candidate = job.add_candidate(params)
            self._candidates[candidate.candidate_id] = candidate
            candidate_ids.append(candidate.candidate_id)
        return candidate_ids

    def generate_grid_candidates(
        self,
        job_id: str,
        max_combinations: int = 50,
    ) -> list[str]:
        """Generate a grid search over the job's parameter space.

        Each parameter with "values" enumerates; parameters with min/max are
        sampled at 3 points (min, mid, max). Limited to max_combinations.
        """
        import itertools

        job = self._jobs.get(job_id)
        if job is None:
            raise ValueError(f"Job {job_id} not found")

        param_ids = list(job.parameter_space.keys())
        value_lists: list[list[Any]] = []
        for pid in param_ids:
            spec = job.parameter_space[pid]
            if "values" in spec:
                value_lists.append(list(spec["values"]))
            elif "min" in spec and "max" in spec:
                lo, hi = spec["min"], spec["max"]
                mid = (lo + hi) / 2
                value_lists.append([lo, mid, hi])
            else:
                value_lists.append([spec.get("default", 0.0)])

        combinations = list(itertools.product(*value_lists))[:max_combinations]
        param_sets = [
            {pid: val for pid, val in zip(param_ids, combo)} for combo in combinations
        ]
        return self.generate_candidates(job_id, param_sets)

    def evaluate_candidate(
        self,
        candidate_id: str,
        kpis: dict[str, Any],
        run_id: str | None = None,
        feasible: bool | None = None,
    ) -> OptimisationCandidate:
        """Record evaluation results for a candidate."""
        candidate = self._candidates.get(candidate_id)
        if candidate is None:
            raise ValueError(f"Candidate {candidate_id} not found")

        candidate.status = "COMPLETED"
        candidate.kpis = kpis
        candidate.run_id = run_id

        # Evaluate constraints
        violations: dict[str, float] = {}
        all_feasible = True
        for constraint in self._jobs[candidate.job_id].constraints:
            signal_id = constraint.signal_id
            if signal_id in kpis:
                value = kpis[signal_id]
                if isinstance(value, (int, float)):
                    violation = constraint.violation(float(value))
                    if violation is not None and violation > 0:
                        violations[constraint.constraint_id] = violation
                        all_feasible = False
                    elif constraint.severity == "hard" and not constraint.evaluate(
                        float(value)
                    ):
                        violations[constraint.constraint_id] = violation or 0.0
                        all_feasible = False

        candidate.constraint_violations = violations
        candidate.feasible = all_feasible if feasible is None else feasible

        # Compute objective score (only for feasible candidates)
        if candidate.feasible:
            score = 0.0
            for objective in self._jobs[candidate.job_id].objectives:
                signal_id = objective.signal_id
                if signal_id in kpis:
                    value = kpis[signal_id]
                    if isinstance(value, (int, float)):
                        score += objective.score(float(value))
            candidate.objective_score = score
        else:
            candidate.objective_score = None
            candidate.status = "INFEASIBLE"

        return candidate

    def mark_infeasible(
        self,
        candidate_id: str,
        violations: dict[str, float],
        reason: str = "constraint_violation",
    ) -> OptimisationCandidate:
        """Mark a candidate as infeasible with explicit violation reasons."""
        candidate = self._candidates.get(candidate_id)
        if candidate is None:
            raise ValueError(f"Candidate {candidate_id} not found")
        candidate.status = "INFEASIBLE"
        candidate.feasible = False
        candidate.constraint_violations = violations
        candidate.objective_score = None
        candidate.error = reason
        return candidate

    def mark_failed(self, candidate_id: str, error: str) -> OptimisationCandidate:
        """Mark a candidate as failed (execution error, not constraint violation)."""
        candidate = self._candidates.get(candidate_id)
        if candidate is None:
            raise ValueError(f"Candidate {candidate_id} not found")
        candidate.status = "FAILED"
        candidate.feasible = False
        candidate.objective_score = None
        candidate.error = error
        return candidate

    def rank_results(self, job_id: str) -> OptimisationResult:
        """Rank candidates: feasible first by objective score, then infeasible."""
        job = self._jobs.get(job_id)
        if job is None:
            raise ValueError(f"Job {job_id} not found")

        candidates = [c for c in self._candidates.values() if c.job_id == job_id]
        feasible = [c for c in candidates if c.feasible and c.objective_score is not None]
        infeasible = [c for c in candidates if not c.feasible]
        failed = [c for c in candidates if c.status == "FAILED"]

        # Sort feasible by objective score descending
        feasible.sort(key=lambda c: c.objective_score or 0.0, reverse=True)

        # Assign ranks
        ranked = list(feasible) + list(infeasible) + list(failed)
        for rank, c in enumerate(ranked, start=1):
            c.rank = rank

        best = feasible[0] if feasible else None

        # Constraint report
        constraint_report: dict[str, Any] = {}
        for constraint in job.constraints:
            viol_count = sum(
                1
                for c in candidates
                if constraint.constraint_id in c.constraint_violations
            )
            constraint_report[constraint.constraint_id] = {
                "name": constraint.name,
                "signal_id": constraint.signal_id,
                "operator": constraint.operator,
                "threshold": constraint.threshold,
                "severity": constraint.severity,
                "candidates_violated": viol_count,
            }

        summary = {
            "best_objective_score": best.objective_score if best else None,
            "best_parameters": best.parameters if best else None,
            "feasible_fraction": len(feasible) / len(candidates) if candidates else 0.0,
            "improvement_over_baseline": None,  # set by caller if baseline known
        }

        job.status = "COMPLETED"
        job.completed_at = _now()

        return OptimisationResult(
            job_id=job_id,
            total_candidates=len(candidates),
            feasible_count=len(feasible),
            infeasible_count=len(infeasible),
            failed_count=len(failed),
            best_candidate=best,
            ranked_candidates=ranked,
            constraint_report=constraint_report,
            summary=summary,
        )

    def get_job(self, job_id: str) -> OptimisationJob | None:
        return self._jobs.get(job_id)

    def get_candidate(self, candidate_id: str) -> OptimisationCandidate | None:
        return self._candidates.get(candidate_id)

    def list_jobs(self) -> list[OptimisationJob]:
        return list(self._jobs.values())

    def cancel_job(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if job is None or job.status != "PENDING":
            return False
        job.status = "CANCELLED"
        for c in self._candidates.values():
            if c.job_id == job_id and c.status == "PENDING":
                c.status = "CANCELLED"
        return True


__all__ = [
    "OptimisationConstraint",
    "OptimisationObjective",
    "OptimisationCandidate",
    "OptimisationJob",
    "OptimisationResult",
    "OptimisationService",
]
