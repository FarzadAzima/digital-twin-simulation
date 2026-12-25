"""Tests for SIM-42: Experiment/run registry and lineage."""

from digital_twin.twin.experiment import (
    RunRecord,
    ExperimentBatch,
    RunComparison,
    ExperimentRegistry,
)


def test_experiment_registry_create_run():
    reg = ExperimentRegistry()
    run = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="abc123",
        seed=42,
        creator="user1",
        parameters={"wind_speed": 10.0},
        tags=["test", "wind"],
        notes="Test run",
    )
    assert run.run_id is not None
    assert run.scenario_id == "scen-1"
    assert run.template_id == "tpl-1"
    assert run.status == "CREATED"
    assert run.parameters["wind_speed"] == 10.0
    assert "test" in run.tags


def test_experiment_registry_get_run():
    reg = ExperimentRegistry()
    run = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="abc",
        seed=1,
    )
    retrieved = reg.get_run(run.run_id)
    assert retrieved is not None
    assert retrieved.run_id == run.run_id
    assert reg.get_run("nonexistent") is None


def test_experiment_registry_list_by_scenario():
    reg = ExperimentRegistry()
    reg.create_run("scen-1", "tpl-1", "1.0", "hash1", 1)
    reg.create_run("scen-1", "tpl-1", "1.0", "hash1", 2)
    reg.create_run("scen-2", "tpl-1", "1.0", "hash1", 3)

    scen1_runs = reg.list_runs(scenario_id="scen-1")
    assert len(scen1_runs) == 2

    all_runs = reg.list_runs()
    assert len(all_runs) == 3


def test_experiment_registry_list_by_status():
    reg = ExperimentRegistry()
    r1 = reg.create_run("s1", "t1", "1.0", "h1", 1)
    r2 = reg.create_run("s1", "t1", "1.0", "h1", 2)
    reg.update_run_status(r1.run_id, "RUNNING")
    reg.update_run_status(r2.run_id, "COMPLETED")

    running = reg.list_runs(status="RUNNING")
    assert len(running) == 1
    assert running[0].run_id == r1.run_id

    completed = reg.list_runs(status="COMPLETED")
    assert len(completed) == 1
    assert completed[0].run_id == r2.run_id


def test_experiment_registry_update_kpis():
    reg = ExperimentRegistry()
    run = reg.create_run("s1", "t1", "1.0", "h1", 1)
    reg.update_run_kpis(run.run_id, {"power_mw": 2.5, "availability": 0.95})
    retrieved = reg.get_run(run.run_id)
    assert retrieved.kpis["power_mw"] == 2.5
    assert retrieved.kpis["availability"] == 0.95


def test_experiment_registry_lineage():
    reg = ExperimentRegistry()
    root = reg.create_run("s1", "t1", "1.0", "h1", 1)
    child = reg.create_run("s1", "t1", "1.0", "h1", 2, parent_run_id=root.run_id)
    grandchild = reg.create_run("s1", "t1", "1.0", "h1", 3, parent_run_id=child.run_id)

    lineage = reg.get_lineage(grandchild.run_id)
    assert lineage[0] == grandchild.run_id
    assert lineage[1] == child.run_id
    assert lineage[2] == root.run_id


def test_experiment_registry_children():
    reg = ExperimentRegistry()
    root = reg.create_run("s1", "t1", "1.0", "h1", 1)
    child1 = reg.create_run("s1", "t1", "1.0", "h1", 2, parent_run_id=root.run_id)
    child2 = reg.create_run("s1", "t1", "1.0", "h1", 3, parent_run_id=root.run_id)

    children = reg.get_children(root.run_id)
    assert len(children) == 2
    child_ids = {c.run_id for c in children}
    assert child_ids == {child1.run_id, child2.run_id}


def test_experiment_batch():
    reg = ExperimentRegistry()
    batch = reg.create_experiment_batch(
        name="wind-sweep",
        scenario_id="scen-1",
        template_id="tpl-wind",
        member_run_ids=["run-1", "run-2", "run-3"],
        parameter_variants=[{"wind": 5.0}, {"wind": 10.0}, {"wind": 15.0}],
        description="Wind speed sweep",
        tags=["sweep", "wind"],
    )
    assert batch.batch_id is not None
    assert batch.name == "wind-sweep"
    assert len(batch.member_run_ids) == 3
    assert len(batch.parameter_variants) == 3

    retrieved = reg.get_batch(batch.batch_id)
    assert retrieved is not None
    assert retrieved.name == "wind-sweep"


def test_experiment_comparison():
    reg = ExperimentRegistry()
    r1 = reg.create_run("s1", "t1", "1.0", "h1", 1)
    r2 = reg.create_run("s1", "t1", "1.0", "h1", 2, parent_run_id=r1.run_id)

    comparison = reg.create_comparison(
        name="branch-comparison",
        run_ids=[r1.run_id, r2.run_id],
        baseline_run_id=r1.run_id,
        comparison_type="branch",
        metrics={"power_delta": 0.05},
    )
    assert comparison.comparison_id is not None
    assert comparison.name == "branch-comparison"
    assert comparison.baseline_run_id == r1.run_id
    assert len(comparison.run_ids) == 2

    retrieved = reg.get_comparison(comparison.comparison_id)
    assert retrieved is not None
    assert retrieved.comparison_type == "branch"


def test_experiment_registry_list_batches_and_comparisons():
    reg = ExperimentRegistry()
    batch = reg.create_experiment_batch(
        name="b1", scenario_id="s1", template_id="t1",
        member_run_ids=["r1", "r2"],
    )
    comp = reg.create_comparison(
        name="c1", run_ids=["r1", "r2"], baseline_run_id="r1",
        comparison_type="branch",
    )

    batches = reg.list_batches()
    assert len(batches) == 1
    assert batches[0].name == "b1"

    comparisons = reg.list_comparisons()
    assert len(comparisons) == 1
    assert comparisons[0].name == "c1"


__all__ = []
