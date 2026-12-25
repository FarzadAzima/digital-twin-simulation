"""Tests for SIM-43: Parallel runs, ensembles, parameter sweeps."""

from digital_twin.twin.experiment import ExperimentRegistry
from digital_twin.twin.ensemble import (
    EnsembleExecutor,
    EnsembleMember,
    BatchManifest,
    EnsembleResult,
)


def test_executor_submit_batch():
    reg = ExperimentRegistry()
    executor = EnsembleExecutor(reg, max_concurrent=4)

    batch_id = executor.submit_batch(
        name="wind-sweep",
        scenario_id="scen-1",
        template_id="tpl-wind",
        template_version="1.0.0",
        parameter_variants=[
            {"wind_speed": 5.0},
            {"wind_speed": 10.0},
            {"wind_speed": 15.0},
        ],
        master_seed=42,
        max_parallel=3,
        priority="ensemble",
    )

    assert batch_id is not None
    batch = executor.get_batch(batch_id)
    assert batch is not None
    assert batch.name == "wind-sweep"
    assert batch.member_count == 3
    assert batch.status == "PENDING"


def test_executor_idempotent_submission():
    executor = EnsembleExecutor(ExperimentRegistry(), max_concurrent=4)

    batch_id1 = executor.submit_batch(
        name="test-batch",
        scenario_id="s1",
        template_id="t1",
        template_version="1.0",
        parameter_variants=[{"v": 1.0}],
        master_seed=42,
    )
    batch_id2 = executor.submit_batch(
        name="test-batch",
        scenario_id="s1",
        template_id="t1",
        template_version="1.0",
        parameter_variants=[{"v": 1.0}],
        master_seed=42,
    )

    assert batch_id1 == batch_id2  # Same batch returned


def test_executor_start_batch():
    reg = ExperimentRegistry()
    executor = EnsembleExecutor(reg, max_concurrent=2)

    batch_id = executor.submit_batch(
        name="test",
        scenario_id="s1",
        template_id="t1",
        template_version="1.0",
        parameter_variants=[{"v": 1.0}, {"v": 2.0}],
        master_seed=42,
        max_parallel=2,
    )

    run_ids = []
    def run_factory(member_index, params):
        run_id = f"run-{member_index}"
        run_ids.append(run_id)
        return run_id

    started = executor.start_batch(batch_id, run_factory)
    assert len(started) == 2  # max_parallel=2, 2 members
    assert len(run_ids) == 2

    # Check members are running
    members = executor._batch_members[batch_id]
    for mid in members:
        member = executor.get_member(mid)
        assert member.status == "RUNNING"


def test_executor_complete_member():
    reg = ExperimentRegistry()
    executor = EnsembleExecutor(reg, max_concurrent=4)

    batch_id = executor.submit_batch(
        name="test",
        scenario_id="s1",
        template_id="t1",
        template_version="1.0",
        parameter_variants=[{"v": 1.0}],
        master_seed=42,
    )

    executor.start_batch(batch_id, lambda i, p: f"run-{i}")
    member_id = executor._batch_members[batch_id][0]

    result = executor.complete_member(member_id, "run-0", {"power": 100.0})
    assert result is True

    member = executor.get_member(member_id)
    assert member.status == "COMPLETED"
    assert member.kpis == {"power": 100.0}


def test_executor_fail_member():
    reg = ExperimentRegistry()
    executor = EnsembleExecutor(reg, max_concurrent=4)

    batch_id = executor.submit_batch(
        name="test",
        scenario_id="s1",
        template_id="t1",
        template_version="1.0",
        parameter_variants=[{"v": 1.0}],
        master_seed=42,
    )

    executor.start_batch(batch_id, lambda i, p: f"run-{i}")
    member_id = executor._batch_members[batch_id][0]

    result = executor.fail_member(member_id, "simulator crash", is_infrastructure=False)
    assert result is True

    member = executor.get_member(member_id)
    assert member.status == "FAILED"
    assert member.error == "simulator crash"


def test_executor_cancel_member():
    reg = ExperimentRegistry()
    executor = EnsembleExecutor(reg, max_concurrent=4)

    batch_id = executor.submit_batch(
        name="test",
        scenario_id="s1",
        template_id="t1",
        template_version="1.0",
        parameter_variants=[{"v": 1.0}],
        master_seed=42,
    )

    executor.start_batch(batch_id, lambda i, p: f"run-{i}")
    member_id = executor._batch_members[batch_id][0]

    result = executor.cancel_member(member_id)
    assert result is True

    member = executor.get_member(member_id)
    assert member.status == "CANCELLED"


def test_executor_cancel_batch():
    reg = ExperimentRegistry()
    executor = EnsembleExecutor(reg, max_concurrent=4)

    batch_id = executor.submit_batch(
        name="test",
        scenario_id="s1",
        template_id="t1",
        template_version="1.0",
        parameter_variants=[{"v": 1.0}, {"v": 2.0}, {"v": 3.0}],
        master_seed=42,
    )

    executor.start_batch(batch_id, lambda i, p: f"run-{i}")
    cancelled = executor.cancel_batch(batch_id)
    assert cancelled == 3

    members = executor.get_batch_members(batch_id)
    for m in members:
        assert m.status == "CANCELLED"


def test_executor_get_batch_results():
    reg = ExperimentRegistry()
    executor = EnsembleExecutor(reg, max_concurrent=4)

    batch_id = executor.submit_batch(
        name="test",
        scenario_id="s1",
        template_id="t1",
        template_version="1.0",
        parameter_variants=[{"v": 1.0}, {"v": 2.0}],
        master_seed=42,
    )

    executor.start_batch(batch_id, lambda i, p: f"run-{i}")

    # Complete both members
    members = executor._batch_members[batch_id]
    executor.complete_member(members[0], "run-0", {"power": 100.0})
    executor.complete_member(members[1], "run-1", {"power": 200.0})

    result = executor.get_batch_results(batch_id)
    assert result is not None
    assert result.member_count == 2
    assert result.completed_count == 2
    assert result.failed_count == 0
    assert result.is_partial is False
    assert result.aggregate_kpis["power"]["mean"] == 150.0
    assert result.aggregate_kpis["power"]["min"] == 100.0
    assert result.aggregate_kpis["power"]["max"] == 200.0


def test_executor_partial_ensemble():
    reg = ExperimentRegistry()
    executor = EnsembleExecutor(reg, max_concurrent=4)

    batch_id = executor.submit_batch(
        name="test",
        scenario_id="s1",
        template_id="t1",
        template_version="1.0",
        parameter_variants=[{"v": 1.0}, {"v": 2.0}, {"v": 3.0}],
        master_seed=42,
    )

    executor.start_batch(batch_id, lambda i, p: f"run-{i}")
    members = executor._batch_members[batch_id]

    # Complete only one member
    executor.complete_member(members[0], "run-0", {"power": 100.0})
    executor.fail_member(members[1], "error", is_infrastructure=False)

    result = executor.get_batch_results(batch_id)
    assert result.member_count == 3
    assert result.completed_count == 1
    assert result.failed_count == 1
    assert result.is_partial is True


def test_executor_seed_derivation():
    executor = EnsembleExecutor(ExperimentRegistry(), max_concurrent=4)

    seed1 = executor._derive_seed(42, 0)
    seed2 = executor._derive_seed(42, 1)
    seed3 = executor._derive_seed(42, 0)

    assert seed1 != seed2  # Different members get different seeds
    assert seed1 == seed3  # Same member index gets same seed


def test_executor_add_listener():
    reg = ExperimentRegistry()
    executor = EnsembleExecutor(reg, max_concurrent=4)

    events = []
    executor.add_listener(lambda mid, status: events.append((mid, status)))

    batch_id = executor.submit_batch(
        name="test",
        scenario_id="s1",
        template_id="t1",
        template_version="1.0",
        parameter_variants=[{"v": 1.0}],
        master_seed=42,
    )

    executor.start_batch(batch_id, lambda i, p: f"run-{i}")
    member_id = executor._batch_members[batch_id][0]
    executor.complete_member(member_id, "run-0", {})

    assert ("COMPLETED",) in [(e[1],) for e in events] or any(e[1] == "COMPLETED" for e in events)


__all__ = []
