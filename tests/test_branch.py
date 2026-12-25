"""Tests for SIM-44: What-if branching and run comparison."""

from digital_twin.twin.experiment import ExperimentRegistry
from digital_twin.twin.branch import (
    BranchSpec,
    BranchManager,
    BranchResult,
    RunComparisonResult,
)


def test_branch_manager_create_branch():
    reg = ExperimentRegistry()
    manager = BranchManager(reg)

    # Create a source run first
    source = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="hash1",
        seed=42,
        parameters={"wind_speed": 10.0},
    )

    # Create a branch from the source run
    spec = BranchSpec(
        source_run_id=source.run_id,
        source_checkpoint_id=None,
        branch_name="higher-wind",
        description="Branch with higher wind speed",
        modified_parameters={"wind_speed": 15.0},
        modified_commands=[],
        injected_faults=[],
        branch_from_tick=None,
    )

    result = manager.create_branch(spec)
    assert result.branch_run_id is not None
    assert result.source_run_id == source.run_id
    assert result.branch_name == "higher-wind"
    assert result.divergence_tick is None

    # Verify the branch run exists in the registry
    branch_run = reg.get_run(result.branch_run_id)
    assert branch_run is not None
    assert branch_run.parent_run_id == source.run_id
    assert branch_run.parameters["wind_speed"] == 15.0  # Modified parameter


def test_branch_manager_get_branch():
    reg = ExperimentRegistry()
    manager = BranchManager(reg)

    source = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="hash1",
        seed=42,
        parameters={},
    )

    spec = BranchSpec(
        source_run_id=source.run_id,
        source_checkpoint_id=None,
        branch_name="test-branch",
        description="Test branch",
        modified_parameters={},
        modified_commands=[],
        injected_faults=[],
        branch_from_tick=None,
    )

    result = manager.create_branch(spec)
    retrieved = manager.get_branch(result.branch_run_id)
    assert retrieved is not None
    assert retrieved.branch_run_id == result.branch_run_id
    assert retrieved.branch_name == "test-branch"


def test_branch_manager_get_children():
    reg = ExperimentRegistry()
    manager = BranchManager(reg)

    root = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="hash1",
        seed=42,
        parameters={},
    )

    # Create two branches from root
    for i in range(2):
        spec = BranchSpec(
            source_run_id=root.run_id,
            source_checkpoint_id=None,
            branch_name=f"branch-{i}",
            description=f"Branch {i}",
            modified_parameters={},
            modified_commands=[],
            injected_faults=[],
            branch_from_tick=None,
        )
        manager.create_branch(spec)

    children = manager.get_branch_children(root.run_id)
    assert len(children) == 2
    child_ids = {c.branch_run_id for c in children}
    assert len(child_ids) == 2


def test_comparison_manager_compare_runs():
    reg = ExperimentRegistry()
    manager = BranchManager(reg)

    # Create two runs
    r1 = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="hash1",
        seed=42,
        parameters={"wind_speed": 10.0},
    )
    reg.update_run_kpis(r1.run_id, {"power_mw": 2.5, "availability": 0.95})
    r2 = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="hash1",
        seed=42,
        parameters={"wind_speed": 12.0},
    )
    reg.update_run_kpis(r2.run_id, {"power_mw": 3.0, "availability": 0.96})

    comparison = manager.compare_runs(
        comparison_id=None,
        run_ids=[r1.run_id, r2.run_id],
        baseline_run_id=r1.run_id,
        comparison_type="branch",
        kpi_ids=["power_mw", "availability"],
    )

    assert comparison.comparison_id is not None
    assert comparison.run_ids == [r1.run_id, r2.run_id]
    assert comparison.baseline_run_id == r1.run_id
    assert comparison.comparison_type == "branch"
    assert comparison.seed_mismatch_warning is False  # Same seed

    # Check KPI diffs
    assert "power_mw" in comparison.kpi_diffs
    power_diff = comparison.kpi_diffs["power_mw"]
    assert power_diff["baseline_value"] == 2.5
    assert power_diff["diffs"][r2.run_id]["value"] == 3.0
    assert power_diff["diffs"][r2.run_id]["diff"] == 0.5
    assert power_diff["diffs"][r2.run_id]["pct_diff"] == 20.0


def test_comparison_seed_mismatch_warning():
    reg = ExperimentRegistry()
    manager = BranchManager(reg)

    # Create runs with different seeds
    r1 = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="hash1",
        seed=42,
        parameters={},
    )
    reg.update_run_kpis(r1.run_id, {"power_mw": 2.5})
    r2 = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="hash1",
        seed=99,  # Different seed
        parameters={},
    )
    reg.update_run_kpis(r2.run_id, {"power_mw": 3.0})

    comparison = manager.compare_runs(
        comparison_id=None,
        run_ids=[r1.run_id, r2.run_id],
        baseline_run_id=r1.run_id,
        comparison_type="branch",
    )

    assert comparison.seed_mismatch_warning is True


def test_comparison_first_divergence():
    reg = ExperimentRegistry()
    manager = BranchManager(reg)

    # Create runs with different KPIs (simulating divergence)
    r1 = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="hash1",
        seed=42,
        parameters={},
    )
    reg.update_run_kpis(r1.run_id, {"power_mw": 2.5})
    r2 = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="hash1",
        seed=42,
        parameters={},
    )
    reg.update_run_kpis(r2.run_id, {"power_mw": 3.0})

    comparison = manager.compare_runs(
        comparison_id=None,
        run_ids=[r1.run_id, r2.run_id],
        baseline_run_id=r1.run_id,
        comparison_type="branch",
        kpi_ids=["power_mw"],
    )

    # Divergence detected due to different KPI values
    assert comparison.divergence_summary["kpis_diverged"] == 1
    assert comparison.divergence_summary["signals_diverged"] == 0


def test_branch_manager_list_comparisons():
    reg = ExperimentRegistry()
    manager = BranchManager(reg)

    r1 = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="hash1",
        seed=42,
        parameters={},
    )
    reg.update_run_kpis(r1.run_id, {"p": 1.0})
    r2 = reg.create_run(
        scenario_id="scen-1",
        template_id="tpl-1",
        template_version="1.0.0",
        manifest_hash="hash1",
        seed=42,
        parameters={},
    )
    reg.update_run_kpis(r2.run_id, {"p": 2.0})

    comp1 = manager.compare_runs(
        comparison_id=None,
        run_ids=[r1.run_id, r2.run_id],
        baseline_run_id=r1.run_id,
        comparison_type="branch",
    )
    comp2 = manager.create_comparison(
        comparison_id="manual-cmp",
        name="manual-compare",
        run_ids=[r1.run_id, r2.run_id],
        baseline_run_id=r1.run_id,
        comparison_type="baseline",
    )

    comparisons = manager.list_comparisons()
    assert len(comparisons) == 2
    ids = {c.comparison_id for c in comparisons}
    assert comp1.comparison_id in ids
    assert "manual-cmp" in ids


__all__ = []
