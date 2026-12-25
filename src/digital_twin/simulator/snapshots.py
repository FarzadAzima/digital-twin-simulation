"""Snapshots, checkpoints, restore and branching (SIM-23).

Provides content-addressed snapshot/restore for simulators, enabling:
- Pause-point save/load
- What-if branching from identical simulated state
- Deterministic replay from checkpoints

Snapshot contents: dynamic + discrete + algebraic-lag states, controller
integrators/anti-windup, actuator positions, RNG stream positions, disturbance
generator phase/series index, scheduled future events queue, pending command
queue, solver internal state, cumulative integrals.

Snapshot format is versioned. Restore requires same buildHash (or compatible
format version). Branching copies a checkpoint into a new run lineage.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import hashlib
import json
import time


@dataclass
class SnapshotMetadata:
    """Metadata for a snapshot/checkpoint."""

    snapshot_id: str
    run_id: str
    checkpoint_id: str | None
    tick: int
    sim_time_ns: int
    build_hash: str
    snapshot_format_version: str
    template_hash: str | None
    binding_id: str | None
    created_at_wall_s: float
    size_bytes: int
    sha256: str
    parent_checkpoint_id: str | None = None  # for branching lineage
    branch_point_tick: int | None = None


@dataclass
class Snapshot:
    """Complete snapshot of simulator state at a tick boundary."""

    metadata: SnapshotMetadata
    state: dict[str, Any]  # simulator-specific state payload
    rng_streams: dict[str, Any]  # RNG stream positions
    scheduled_events: list[dict[str, Any]]  # future scheduled events
    pending_commands: list[dict[str, Any]]  # commands queued but not yet applied
    controller_states: dict[str, Any]  # controller integrators/anti-windup
    solver_state: dict[str, Any]  # solver internals (step size, dense output)
    cumulative_integrals: dict[str, float]  # cumulative quantities


class SnapshotManager:
    """Manages snapshot creation, storage, restore, and branching.

    Snapshots are content-addressed (SHA-256 of serialized state). Restore
    requires matching build_hash and compatible snapshot_format_version.
    """

    def __init__(self, storage: dict[str, Snapshot] | None = None):
        self._storage: dict[str, Snapshot] = storage or {}
        self._metadata_index: dict[str, SnapshotMetadata] = {}
        self._lineage: dict[str, str] = {}  # checkpoint_id -> parent_checkpoint_id

    def create_snapshot(
        self,
        run_id: str,
        tick: int,
        sim_time_ns: int,
        build_hash: str,
        snapshot_format_version: str,
        state: dict[str, Any],
        rng_streams: dict[str, Any],
        scheduled_events: list[dict[str, Any]],
        pending_commands: list[dict[str, Any]],
        controller_states: dict[str, Any],
        solver_state: dict[str, Any],
        cumulative_integrals: dict[str, float],
        template_hash: str | None = None,
        binding_id: str | None = None,
        checkpoint_id: str | None = None,
        parent_checkpoint_id: str | None = None,
        branch_point_tick: int | None = None,
    ) -> Snapshot:
        """Create a content-addressed snapshot at current tick."""

        snapshot_payload = {
            "run_id": run_id,
            "tick": tick,
            "sim_time_ns": sim_time_ns,
            "state": state,
            "rng_streams": rng_streams,
            "scheduled_events": scheduled_events,
            "pending_commands": pending_commands,
            "controller_states": controller_states,
            "solver_state": solver_state,
            "cumulative_integrals": cumulative_integrals,
        }

        payload_bytes = json.dumps(snapshot_payload, sort_keys=True).encode("utf-8")
        sha256 = hashlib.sha256(payload_bytes).hexdigest()

        snapshot_id = f"snap_{sha256[:16]}"
        if checkpoint_id is None:
            checkpoint_id = snapshot_id

        metadata = SnapshotMetadata(
            snapshot_id=snapshot_id,
            run_id=run_id,
            checkpoint_id=checkpoint_id,
            tick=tick,
            sim_time_ns=sim_time_ns,
            build_hash=build_hash,
            snapshot_format_version=snapshot_format_version,
            template_hash=template_hash,
            binding_id=binding_id,
            created_at_wall_s=time.time(),
            size_bytes=len(payload_bytes),
            sha256=sha256,
            parent_checkpoint_id=parent_checkpoint_id,
            branch_point_tick=branch_point_tick,
        )

        snapshot = Snapshot(
            metadata=metadata,
            state=state,
            rng_streams=rng_streams,
            scheduled_events=scheduled_events,
            pending_commands=pending_commands,
            controller_states=controller_states,
            solver_state=solver_state,
            cumulative_integrals=cumulative_integrals,
        )

        self._storage[snapshot_id] = snapshot
        self._metadata_index[checkpoint_id] = metadata
        if parent_checkpoint_id:
            self._lineage[checkpoint_id] = parent_checkpoint_id

        return snapshot

    def get_snapshot(self, snapshot_id: str) -> Snapshot | None:
        """Retrieve a snapshot by ID."""
        return self._storage.get(snapshot_id)

    def get_snapshot_by_checkpoint(self, checkpoint_id: str) -> Snapshot | None:
        """Retrieve a snapshot by checkpoint ID."""
        meta = self._metadata_index.get(checkpoint_id)
        if meta:
            return self._storage.get(meta.snapshot_id)
        return None

    def restore_compatible(
        self, snapshot: Snapshot, build_hash: str, snapshot_format_version: str
    ) -> tuple[bool, str | None]:
        """Check if a snapshot is compatible with the given build/format.

        Returns (compatible, error_message_if_incompatible).
        """
        if snapshot.metadata.build_hash != build_hash:
            return (
                False,
                f"Snapshot build_hash {snapshot.metadata.build_hash} != "
                f"current build_hash {build_hash}",
            )
        if snapshot.metadata.snapshot_format_version != snapshot_format_version:
            return (
                False,
                f"Snapshot format {snapshot.metadata.snapshot_format_version} != "
                f"current format {snapshot_format_version}",
            )
        return True, None

    def list_snapshots_for_run(self, run_id: str) -> list[SnapshotMetadata]:
        """List all snapshots for a given run."""
        return [
            m for m in self._metadata_index.values() if m.run_id == run_id
        ]

    def get_lineage(self, checkpoint_id: str) -> list[str]:
        """Get lineage from a checkpoint back to root."""
        lineage = []
        current = checkpoint_id
        while current:
            lineage.append(current)
            current = self._lineage.get(current)
        return lineage

    def get_storage_size(self) -> int:
        """Total storage size in bytes."""
        return sum(m.size_bytes for m in self._metadata_index.values())


class CheckpointManager:
    """Higher-level checkpoint manager with branching support.

    Provides: create_checkpoint, restore_checkpoint, branch_from_checkpoint.
    """

    def __init__(self, snapshot_manager: SnapshotManager):
        self.snapshot_manager = snapshot_manager
        self._checkpoints: dict[str, SnapshotMetadata] = {}

    def create_checkpoint(
        self,
        run_id: str,
        tick: int,
        sim_time_ns: int,
        build_hash: str,
        snapshot_format_version: str,
        state: dict[str, Any],
        rng_streams: dict[str, Any],
        scheduled_events: list[dict[str, Any]],
        pending_commands: list[dict[str, Any]],
        controller_states: dict[str, Any],
        solver_state: dict[str, Any],
        cumulative_integrals: dict[str, float],
        template_hash: str | None = None,
        binding_id: str | None = None,
        parent_checkpoint_id: str | None = None,
        branch_point_tick: int | None = None,
    ) -> SnapshotMetadata:
        """Create a checkpoint (named snapshot) at current tick."""

        snapshot = self.snapshot_manager.create_snapshot(
            run_id=run_id,
            tick=tick,
            sim_time_ns=sim_time_ns,
            build_hash=build_hash,
            snapshot_format_version=snapshot_format_version,
            state=state,
            rng_streams=rng_streams,
            scheduled_events=scheduled_events,
            pending_commands=pending_commands,
            controller_states=controller_states,
            solver_state=solver_state,
            cumulative_integrals=cumulative_integrals,
            template_hash=template_hash,
            binding_id=binding_id,
            checkpoint_id=None,  # will be set to snapshot_id
            parent_checkpoint_id=parent_checkpoint_id,
            branch_point_tick=branch_point_tick,
        )

        metadata = snapshot.metadata
        self._checkpoints[metadata.checkpoint_id] = metadata
        return metadata

    def get_checkpoint(self, checkpoint_id: str) -> Snapshot | None:
        """Get the snapshot for a checkpoint."""
        return self.snapshot_manager.get_snapshot_by_checkpoint(checkpoint_id)

    def list_checkpoints_for_run(self, run_id: str) -> list[SnapshotMetadata]:
        """List all checkpoints for a run."""
        return self.snapshot_manager.list_snapshots_for_run(run_id)

    def get_checkpoint_lineage(self, checkpoint_id: str) -> list[str]:
        """Get lineage from checkpoint to root."""
        return self.snapshot_manager.get_lineage(checkpoint_id)

    def branch_from_checkpoint(
        self,
        source_checkpoint_id: str,
        new_run_id: str,
        new_checkpoint_id: str | None = None,
    ) -> SnapshotMetadata:
        """Create a new run lineage branching from a checkpoint.

        The new run starts from the snapshot at source_checkpoint_id.
        Returns metadata for the new branch point.
        """
        source_snapshot = self.get_checkpoint(source_checkpoint_id)
        if source_snapshot is None:
            raise ValueError(f"Checkpoint {source_checkpoint_id} not found")

        # Create new checkpoint as a branch from source
        new_snapshot = self.snapshot_manager.create_snapshot(
            run_id=new_run_id,
            tick=source_snapshot.metadata.tick,
            sim_time_ns=source_snapshot.metadata.sim_time_ns,
            build_hash=source_snapshot.metadata.build_hash,
            snapshot_format_version=source_snapshot.metadata.snapshot_format_version,
            state=source_snapshot.state,
            rng_streams=source_snapshot.rng_streams,
            scheduled_events=source_snapshot.scheduled_events,
            pending_commands=source_snapshot.pending_commands,
            controller_states=source_snapshot.controller_states,
            solver_state=source_snapshot.solver_state,
            cumulative_integrals=source_snapshot.cumulative_integrals,
            template_hash=source_snapshot.metadata.template_hash,
            binding_id=source_snapshot.metadata.binding_id,
            checkpoint_id=new_checkpoint_id,
            parent_checkpoint_id=source_checkpoint_id,
            branch_point_tick=source_snapshot.metadata.tick,
        )

        new_metadata = new_snapshot.metadata
        self._checkpoints[new_metadata.checkpoint_id] = new_metadata
        return new_metadata

    def verify_restore_compatibility(
        self, checkpoint_id: str, build_hash: str, snapshot_format_version: str
    ) -> tuple[bool, str | None]:
        """Verify that a checkpoint can be restored with the given build/format."""
        snapshot = self.get_checkpoint(checkpoint_id)
        if snapshot is None:
            return False, f"Checkpoint {checkpoint_id} not found"
        return self.snapshot_manager.restore_compatible(
            snapshot, build_hash, snapshot_format_version
        )


__all__ = [
    "SnapshotMetadata", "Snapshot", "SnapshotManager", "CheckpointManager",
]
