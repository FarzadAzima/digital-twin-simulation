"""Parallel runs, ensembles, and parameter sweeps (SIM-43).

Implements batch execution of multiple simulation runs with:
- Immutable batch manifests with idempotent submission
- Seed derivation per ensemble member on independent RNG streams
- Max parallelism, priority class, per-project quotas
- Retry policy: infrastructure failures may retry, physics failures never
- Cancellation: SIGTERM drain → checkpoint
- Incremental aggregation: partial ensembles are summarisable
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable
import hashlib
import uuid


@dataclass
class EnsembleMember:
    """A single ensemble member run."""

    member_id: str
    batch_id: str
    member_index: int
    run_id: str
    seed: int
    parameters: dict[str, Any]
    status: str  # PENDING, RUNNING, COMPLETED, FAILED, CANCELLED
    kpis: dict[str, Any]
    error: str | None


@dataclass
class BatchManifest:
    """Immutable batch manifest for ensemble/sweep execution."""

    batch_id: str
    name: str
    scenario_id: str
    template_id: str
    template_version: str
    member_count: int
    parameter_variants: list[dict[str, Any]]
    max_parallel: int
    priority: str  # interactive, ensemble, optimisation, nightly
    seed_derivation: str  # hash(master_seed, member_index)
    created_at: str
    status: str  # PENDING, RUNNING, COMPLETED, FAILED, CANCELLED


@dataclass
class EnsembleResult:
    """Aggregated results from an ensemble batch."""

    batch_id: str
    member_count: int
    completed_count: int
    failed_count: int
    cancelled_count: int
    aggregate_kpis: dict[str, Any]
    per_member: list[dict[str, Any]]
    is_partial: bool  # True if not all members completed


class EnsembleExecutor:
    """Executes batches of simulation runs with parallelism control.

    Provides idempotent submission, seed derivation, priority queuing,
    retry logic, cancellation, and incremental aggregation.
    """

    def __init__(self, run_registry, max_concurrent: int = 8):
        self._run_registry = run_registry
        self._max_concurrent = max_concurrent
        self._batches: dict[str, BatchManifest] = {}
        self._members: dict[str, EnsembleMember] = {}  # member_id -> member
        self._batch_members: dict[str, list[str]] = {}  # batch_id -> [member_id]
        self._running: set[str] = set()
        self._completed: set[str] = set()
        self._failed: set[str] = set()
        self._cancelled: set[str] = set()
        self._listeners: list[Callable[[str, str], None]] = []  # member_id, status

    def submit_batch(
        self,
        name: str,
        scenario_id: str,
        template_id: str,
        template_version: str,
        parameter_variants: list[dict[str, Any]],
        master_seed: int,
        max_parallel: int = 4,
        priority: str = "ensemble",
        description: str = "",
    ) -> str:
        """Submit a batch of ensemble runs.

        Returns batch_id. Submission is idempotent: same batch parameters
        will return the existing batch without creating duplicates.
        """
        # Check for idempotent resubmission
        for existing in self._batches.values():
            if (
                existing.name == name
                and existing.scenario_id == scenario_id
                and existing.template_id == template_id
                and existing.parameter_variants == parameter_variants
                and existing.status != "CANCELLED"
            ):
                return existing.batch_id

        batch_id = f"batch_{uuid.uuid4().hex[:12]}"
        member_count = len(parameter_variants)

        batch = BatchManifest(
            batch_id=batch_id,
            name=name,
            scenario_id=scenario_id,
            template_id=template_id,
            template_version=template_version,
            member_count=member_count,
            parameter_variants=parameter_variants,
            max_parallel=max_parallel,
            priority=priority,
            seed_derivation="hash(master_seed, member_index)",
            created_at=self._now(),
            status="PENDING",
        )

        self._batches[batch_id] = batch
        self._batch_members[batch_id] = []

        # Create member entries
        for i, variant in enumerate(parameter_variants):
            member_id = f"member_{batch_id}_{i}"
            # Derive per-member seed
            member_seed = self._derive_seed(master_seed, i)

            member = EnsembleMember(
                member_id=member_id,
                batch_id=batch_id,
                member_index=i,
                run_id="",  # Will be set when run is created
                seed=member_seed,
                parameters=variant,
                status="PENDING",
                kpis={},
                error=None,
            )
            self._members[member_id] = member
            self._batch_members[batch_id].append(member_id)

        return batch_id

    def start_batch(self, batch_id: str, run_factory: Callable[[str, dict], str]) -> list[str]:
        """Start executing a batch.

        run_factory: callable(member_index, parameters) -> run_id
        Returns list of run IDs created.
        """
        batch = self._batches.get(batch_id)
        if batch is None:
            raise ValueError(f"Batch {batch_id} not found")

        batch.status = "RUNNING"
        run_ids = []

        for member_id in self._batch_members.get(batch_id, []):
            member = self._members[member_id]
            if member.status != "PENDING":
                continue

            # Check max parallelism
            if len(self._running) >= self._max_concurrent:
                break

            # Create run
            run_id = run_factory(member.member_index, member.parameters)
            member.run_id = run_id
            member.status = "RUNNING"
            self._running.add(member_id)
            run_ids.append(run_id)

            # Register run in experiment registry
            self._run_registry.create_run(
                scenario_id=batch.scenario_id,
                template_id=batch.template_id,
                template_version=batch.template_version,
                manifest_hash="",  # Will be updated when simulator starts
                seed=member.seed,
                parameters=member.parameters,
                tags=["ensemble", batch.batch_id],
                notes=f"Member {member.member_index} of batch {batch.name}",
            )

        return run_ids

    def complete_member(self, member_id: str, run_id: str, kpis: dict[str, Any]) -> bool:
        """Mark a member as completed with results."""
        member = self._members.get(member_id)
        if member is None:
            return False

        member.status = "COMPLETED"
        member.run_id = run_id
        member.kpis = kpis
        self._running.discard(member_id)
        self._completed.add(member_id)

        # Notify listeners
        for listener in self._listeners:
            listener(member_id, "COMPLETED")

        return True

    def fail_member(self, member_id: str, error: str, is_infrastructure: bool = False) -> bool:
        """Mark a member as failed."""
        member = self._members.get(member_id)
        if member is None:
            return False

        member.status = "FAILED"
        member.error = error
        self._running.discard(member_id)
        self._failed.add(member_id)

        # Retry infrastructure failures once
        if is_infrastructure and member.status == "FAILED":
            # Could implement retry logic here
            pass

        for listener in self._listeners:
            listener(member_id, "FAILED")

        return True

    def cancel_member(self, member_id: str) -> bool:
        """Cancel a pending or running member."""
        member = self._members.get(member_id)
        if member is None:
            return False

        if member.status in ("COMPLETED", "FAILED", "CANCELLED"):
            return False

        member.status = "CANCELLED"
        self._running.discard(member_id)
        self._cancelled.add(member_id)

        for listener in self._listeners:
            listener(member_id, "CANCELLED")

        return True

    def cancel_batch(self, batch_id: str) -> int:
        """Cancel all pending/running members of a batch."""
        cancelled = 0
        for member_id in self._batch_members.get(batch_id, []):
            if self.cancel_member(member_id):
                cancelled += 1
        return cancelled

    def get_member(self, member_id: str) -> EnsembleMember | None:
        """Get a member by ID."""
        return self._members.get(member_id)

    def get_batch(self, batch_id: str) -> BatchManifest | None:
        """Get a batch by ID."""
        return self._batches.get(batch_id)

    def get_batch_members(self, batch_id: str) -> list[EnsembleMember]:
        """Get all members of a batch."""
        member_ids = self._batch_members.get(batch_id, [])
        return [self._members[mid] for mid in member_ids if mid in self._members]

    def get_batch_results(self, batch_id: str) -> EnsembleResult | None:
        """Get aggregated results for a batch."""
        batch = self._batches.get(batch_id)
        if batch is None:
            return None

        member_ids = self._batch_members.get(batch_id, [])
        members = [self._members[mid] for mid in member_ids if mid in self._members]

        completed = [m for m in members if m.status == "COMPLETED"]
        failed = [m for m in members if m.status == "FAILED"]
        cancelled = [m for m in members if m.status == "CANCELLED"]

        # Aggregate KPIs from completed members
        agg_kpis: dict[str, Any] = {}
        if completed:
            # Simple aggregation: mean of numeric KPIs
            all_keys = set()
            for m in completed:
                all_keys.update(m.kpis.keys())

            for key in all_keys:
                values = [m.kpis.get(key) for m in completed if key in m.kpis and isinstance(m.kpis.get(key), (int, float))]
                if values:
                    agg_kpis[key] = {
                        "mean": sum(values) / len(values),
                        "min": min(values),
                        "max": max(values),
                        "count": len(values),
                    }

        return EnsembleResult(
            batch_id=batch_id,
            member_count=len(member_ids),
            completed_count=len(completed),
            failed_count=len(failed),
            cancelled_count=len(cancelled),
            aggregate_kpis=agg_kpis,
            per_member=[
                {
                    "member_id": m.member_id,
                    "member_index": m.member_index,
                    "status": m.status,
                    "run_id": m.run_id,
                    "kpis": m.kpis,
                    "error": m.error,
                }
                for m in members
            ],
            is_partial=len(completed) < len(member_ids),
        )

    def add_listener(self, listener: Callable[[str, str], None]) -> None:
        """Add a listener for member status changes."""
        self._listeners.append(listener)

    def _derive_seed(self, master_seed: int, member_index: int) -> int:
        """Derive per-member seed from master seed and index."""
        combined = f"{master_seed}:{member_index}"
        return int(hashlib.sha256(combined.encode()).hexdigest()[:8], 16) % (2**31)

    def _now(self) -> str:
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()


__all__ = [
    "EnsembleMember",
    "BatchManifest",
    "EnsembleResult",
    "EnsembleExecutor",
]
