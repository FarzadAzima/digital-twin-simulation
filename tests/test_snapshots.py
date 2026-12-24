"""Tests for SIM-23: Snapshots, checkpoints, restore and branching."""

from digital_twin.simulator.snapshots import (
    SnapshotMetadata, Snapshot, SnapshotManager, CheckpointManager,
)


def test_snapshot_manager_create_and_get():
    mgr = SnapshotManager()
    snap = mgr.create_snapshot(
        run_id="run1",
        tick=100,
        sim_time_ns=1_000_000_000,
        build_hash="build-abc",
        snapshot_format_version="1.0.0",
        state={"level_m": 400.0, "power_w": 500000.0},
        rng_streams={"wind": [1, 2, 3], "inflow": [4, 5]},
        scheduled_events=[{"tick": 150, "action": "fault_inject"}],
        pending_commands=[{"tick": 110, "command": "gate.set", "value": 50.0}],
        controller_states={"pitch_pi": {"integral": 10.0}},
        solver_state={"dt": 0.01, "substeps": 4},
        cumulative_integrals={"energy_kwh": 1500.0},
    )
    assert snap.metadata.snapshot_id is not None
    assert snap.metadata.tick == 100
    assert snap.metadata.sim_time_ns == 1_000_000_000
    assert snap.metadata.build_hash == "build-abc"
    assert snap.metadata.sha256 is not None
    assert snap.metadata.size_bytes > 0

    # Retrieve
    retrieved = mgr.get_snapshot(snap.metadata.snapshot_id)
    assert retrieved is not None
    assert retrieved.metadata.snapshot_id == snap.metadata.snapshot_id


def test_snapshot_content_addressed():
    mgr = SnapshotManager()
    snap1 = mgr.create_snapshot(
        run_id="run1", tick=10, sim_time_ns=100_000_000,
        build_hash="build-1", snapshot_format_version="1.0.0",
        state={"x": 1.0}, rng_streams={}, scheduled_events=[], pending_commands=[],
        controller_states={}, solver_state={}, cumulative_integrals={},
    )
    snap2 = mgr.create_snapshot(
        run_id="run1", tick=10, sim_time_ns=100_000_000,
        build_hash="build-1", snapshot_format_version="1.0.0",
        state={"x": 1.0}, rng_streams={}, scheduled_events=[], pending_commands=[],
        controller_states={}, solver_state={}, cumulative_integrals={},
    )
    # Same content -> same snapshot_id
    assert snap1.metadata.snapshot_id == snap2.metadata.snapshot_id
    assert snap1.metadata.sha256 == snap2.metadata.sha256


def test_snapshot_different_content_different_id():
    mgr = SnapshotManager()
    snap1 = mgr.create_snapshot(
        run_id="run1", tick=10, sim_time_ns=100_000_000,
        build_hash="build-1", snapshot_format_version="1.0.0",
        state={"x": 1.0}, rng_streams={}, scheduled_events=[], pending_commands=[],
        controller_states={}, solver_state={}, cumulative_integrals={},
    )
    snap2 = mgr.create_snapshot(
        run_id="run1", tick=10, sim_time_ns=100_000_000,
        build_hash="build-1", snapshot_format_version="1.0.0",
        state={"x": 2.0}, rng_streams={}, scheduled_events=[], pending_commands=[],
        controller_states={}, solver_state={}, cumulative_integrals={},
    )
    # Different content -> different snapshot_id
    assert snap1.metadata.snapshot_id != snap2.metadata.snapshot_id


def test_snapshot_restore_compatible():
    mgr = SnapshotManager()
    snap = mgr.create_snapshot(
        run_id="run1", tick=10, sim_time_ns=100_000_000,
        build_hash="build-1", snapshot_format_version="1.0.0",
        state={"x": 1.0}, rng_streams={}, scheduled_events=[], pending_commands=[],
        controller_states={}, solver_state={}, cumulative_integrals={},
    )

    # Compatible
    compatible, error = mgr.restore_compatible(snap, "build-1", "1.0.0")
    assert compatible is True
    assert error is None

    # Incompatible build hash
    compatible, error = mgr.restore_compatible(snap, "build-2", "1.0.0")
    assert compatible is False
    assert "build_hash" in error

    # Incompatible format version
    compatible, error = mgr.restore_compatible(snap, "build-1", "2.0.0")
    assert compatible is False
    assert "format" in error.lower()


def test_checkpoint_manager_create_and_get():
    cm = CheckpointManager(SnapshotManager())
    meta = cm.create_checkpoint(
        run_id="run1",
        tick=50,
        sim_time_ns=500_000_000,
        build_hash="build-x",
        snapshot_format_version="1.0.0",
        state={"level_m": 405.0},
        rng_streams={"wind": [1]},
        scheduled_events=[],
        pending_commands=[],
        controller_states={},
        solver_state={},
        cumulative_integrals={},
    )
    assert meta.checkpoint_id is not None
    assert meta.tick == 50

    # Retrieve snapshot
    snap = cm.get_checkpoint(meta.checkpoint_id)
    assert snap is not None
    assert snap.metadata.tick == 50


def test_checkpoint_lineage():
    cm = CheckpointManager(SnapshotManager())
    # Create root checkpoint
    root = cm.create_checkpoint(
        run_id="run1", tick=10, sim_time_ns=100_000_000,
        build_hash="build-1", snapshot_format_version="1.0.0",
        state={"x": 1.0}, rng_streams={}, scheduled_events=[], pending_commands=[],
        controller_states={}, solver_state={}, cumulative_integrals={},
    )
    # Branch from root
    branch = cm.branch_from_checkpoint(
        root.checkpoint_id, new_run_id="run2",
    )
    # Branch lineage should include both
    lineage = cm.get_checkpoint_lineage(branch.checkpoint_id)
    assert root.checkpoint_id in lineage
    assert branch.checkpoint_id in lineage
    assert lineage[0] == branch.checkpoint_id  # start from self
    assert lineage[-1] == root.checkpoint_id  # end at root


def test_checkpoint_branch_independent_state():
    cm = CheckpointManager(SnapshotManager())
    root = cm.create_checkpoint(
        run_id="run1", tick=10, sim_time_ns=100_000_000,
        build_hash="build-1", snapshot_format_version="1.0.0",
        state={"level_m": 400.0, "counter": 0},
        rng_streams={}, scheduled_events=[], pending_commands=[],
        controller_states={}, solver_state={}, cumulative_integrals={},
    )
    branch = cm.branch_from_checkpoint(
        root.checkpoint_id, new_run_id="run2",
    )

    # Both should have same state at branch point
    root_snap = cm.get_checkpoint(root.checkpoint_id)
    branch_snap = cm.get_checkpoint(branch.checkpoint_id)
    assert root_snap.metadata.tick == branch_snap.metadata.tick
    assert root_snap.state["level_m"] == branch_snap.state["level_m"]
    assert root_snap.state["counter"] == branch_snap.state["counter"]

    # Different run_ids
    assert root_snap.metadata.run_id == "run1"
    assert branch_snap.metadata.run_id == "run2"


def test_checkpoint_list_for_run():
    cm = CheckpointManager(SnapshotManager())
    cm.create_checkpoint(
        run_id="run1", tick=10, sim_time_ns=100_000_000,
        build_hash="build-1", snapshot_format_version="1.0.0",
        state={"x": 1.0}, rng_streams={}, scheduled_events=[], pending_commands=[],
        controller_states={}, solver_state={}, cumulative_integrals={},
    )
    cm.create_checkpoint(
        run_id="run1", tick=20, sim_time_ns=200_000_000,
        build_hash="build-1", snapshot_format_version="1.0.0",
        state={"x": 2.0}, rng_streams={}, scheduled_events=[], pending_commands=[],
        controller_states={}, solver_state={}, cumulative_integrals={},
    )
    checkpoints = cm.list_checkpoints_for_run("run1")
    assert len(checkpoints) == 2
    ticks = sorted([m.tick for m in checkpoints])
    assert ticks == [10, 20]


def test_snapshot_storage_size():
    mgr = SnapshotManager()
    mgr.create_snapshot(
        run_id="run1", tick=1, sim_time_ns=10_000_000,
        build_hash="b1", snapshot_format_version="1.0.0",
        state={"x": 1.0}, rng_streams={}, scheduled_events=[], pending_commands=[],
        controller_states={}, solver_state={}, cumulative_integrals={},
    )
    mgr.create_snapshot(
        run_id="run1", tick=2, sim_time_ns=20_000_000,
        build_hash="b1", snapshot_format_version="1.0.0",
        state={"x": 2.0, "y": "some longer string value"}, rng_streams={},
        scheduled_events=[], pending_commands=[], controller_states={},
        solver_state={}, cumulative_integrals={},
    )
    total = mgr.get_storage_size()
    assert total > 0


__all__ = []
