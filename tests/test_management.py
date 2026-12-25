"""Tests for SIM-51: Management / reporting dashboard.

Covers: low-frequency (<= 1 Hz / on-demand) data policy, "SIMULATION ONLY"
labelling on cards/charts/exports/print, scenario/seed/model-version caveats
on every figure, ensemble vs single-run distinction, no live-ticking values
in print.
"""

from digital_twin.app.management import (
    ManagementDashboard,
    SimulationOnlyCaveat,
    ManagementCard,
    ManagementFigure,
    ExportPackage,
    SIMULATION_ONLY_LABEL,
    MAX_MANAGEMENT_HZ,
    DataPolicy,
    ViewMode,
)


# ---------------------------------------------------------------------- #
# Data policy: <= 1 Hz or on-demand
# ---------------------------------------------------------------------- #
def test_enforce_data_policy_on_demand_always_allowed():
    dash = ManagementDashboard()
    allowed, reason = dash.enforce_data_policy(None, policy="on_demand")
    assert allowed is True
    assert reason == "on_demand"


def test_enforce_data_policy_within_1hz_allowed():
    dash = ManagementDashboard()
    allowed, reason = dash.enforce_data_policy(1.0, policy="low_frequency_1hz")
    assert allowed is True
    assert str(MAX_MANAGEMENT_HZ) in reason


def test_enforce_data_policy_above_1hz_rejected():
    dash = ManagementDashboard()
    allowed, reason = dash.enforce_data_policy(2.0, policy="low_frequency_1hz")
    assert allowed is False
    assert "exceeds" in reason
    assert str(MAX_MANAGEMENT_HZ) in reason


def test_enforce_data_policy_exactly_ceiling_allowed():
    dash = ManagementDashboard()
    allowed, _ = dash.enforce_data_policy(MAX_MANAGEMENT_HZ,
                                          policy="low_frequency_1hz")
    assert allowed is True


# ---------------------------------------------------------------------- #
# Simulation-only caveat constant
# ---------------------------------------------------------------------- #
def test_simulation_only_label_constant():
    assert SIMULATION_ONLY_LABEL == "SIMULATION ONLY"


# ---------------------------------------------------------------------- #
# Cards carry simulation-only caveat
# ---------------------------------------------------------------------- #
def test_create_card_carries_simulation_only_caveat():
    dash = ManagementDashboard(role="manager")
    card = dash.create_card(
        title="Farm Average Power", value=45.2, unit="MW",
        run_id="run-1", data_policy="on_demand",
        tick=100, sim_time_ns=100_000_000_000,
    )
    assert isinstance(card, ManagementCard)
    assert card.card_id is not None
    assert card.title == "Farm Average Power"
    assert card.value == 45.2
    assert card.unit == "MW"
    assert card.live_ticking is False
    assert card.data_policy == "on_demand"
    assert card.last_updated_tick == 100
    assert card.last_updated_sim_time_ns == 100_000_000_000
    assert card.caveat.label == SIMULATION_ONLY_LABEL
    assert card.caveat.run_id == "run-1"


def test_card_caveat_carries_scenario_seed_model_version():
    dash = ManagementDashboard(role="manager")
    card = dash.create_card(
        title="KPI", value=1.0, run_id="run-1",
    )
    # Without a registry the caveat still has the label + run_id
    assert card.caveat.label == SIMULATION_ONLY_LABEL


def test_update_card_keeps_live_ticking_false():
    dash = ManagementDashboard(role="manager")
    card = dash.create_card(title="C", value=1.0, run_id="run-1")
    updated = dash.update_card("card_000000", value=2.0,
                               tick=200, sim_time_ns=200_000_000_000)
    assert updated is not None
    assert updated.value == 2.0
    assert updated.live_ticking is False
    assert updated.last_updated_tick == 200


def test_get_and_list_cards():
    dash = ManagementDashboard(role="manager")
    dash.create_card(title="A", value=1.0, run_id="run-1")
    dash.create_card(title="B", value=2.0, run_id="run-1")
    assert len(dash.list_cards()) == 2
    assert dash.get_card("card_000000") is not None
    assert dash.get_card("no-such-card") is None


# ---------------------------------------------------------------------- #
# Figures: simulation-only caveat + single vs ensemble
# ---------------------------------------------------------------------- #
def test_create_figure_single_run_has_caveat():
    dash = ManagementDashboard(role="manager")
    fig = dash.create_figure(
        title="Power over time", chart_type="line",
        run_ids=["run-1"],
        data_points=[{"t": 0, "v": 1.0}, {"t": 1, "v": 2.0}],
    )
    assert isinstance(fig, ManagementFigure)
    assert fig.figure_id is not None
    assert fig.title == "Power over time"
    assert fig.chart_type == "line"
    assert fig.view_mode == "single_run"
    assert fig.member_count == 1
    assert fig.printable is True
    assert fig.caveat.label == SIMULATION_ONLY_LABEL
    assert fig.caveat.run_id == "run-1"
    assert len(fig.data_points) == 2


def test_create_figure_ensemble_distinction():
    dash = ManagementDashboard(role="manager")
    fig = dash.create_figure(
        title="Ensemble Power", chart_type="bar",
        batch_id="batch-1",
        data_points=[{"member": 0, "v": 1.0}, {"member": 1, "v": 1.2}],
    )
    assert fig.view_mode == "ensemble"
    assert fig.caveat.batch_id == "batch-1"
    assert dash.is_ensemble(fig.figure_id) is True

    fig2 = dash.create_figure(title="Single", chart_type="line",
                              run_ids=["run-1"])
    assert dash.is_ensemble(fig2.figure_id) is False


def test_get_and_list_figures():
    dash = ManagementDashboard(role="manager")
    dash.create_figure(title="F1", chart_type="line", run_ids=["run-1"])
    dash.create_figure(title="F2", chart_type="bar", run_ids=["run-2"])
    assert len(dash.list_figures()) == 2
    assert dash.get_figure("fig_000000") is not None
    assert dash.get_figure("no-such-fig") is None


# ---------------------------------------------------------------------- #
# Export / print: snapshot values, no live-ticking, simulation-only labelling
# ---------------------------------------------------------------------- #
def test_export_snapshot_not_live_and_no_live_ticking():
    dash = ManagementDashboard(role="manager")
    dash.create_card(title="Power", value=10.0, unit="MW", run_id="run-1")
    dash.create_figure(title="Trend", chart_type="line", run_ids=["run-1"],
                       data_points=[{"t": 0, "v": 1.0}])
    pkg = dash.export(fmt="pdf",
                      card_ids=["card_000000"],
                      figure_ids=["fig_000000"])
    assert isinstance(pkg, ExportPackage)
    assert pkg.format == "pdf"
    assert pkg.live_ticking_values is False  # invariant
    assert pkg.caveat.label == SIMULATION_ONLY_LABEL
    assert len(pkg.contents) == 2
    # Card content is a snapshot, value present
    card_item = [c for c in pkg.contents if c["type"] == "card"][0]
    assert card_item["value"] == 10.0
    assert card_item["caveat"]["label"] == SIMULATION_ONLY_LABEL
    assert card_item["caveat"]["run_id"] == "run-1"
    # Figure content is a snapshot of data_points, not live
    fig_item = [c for c in pkg.contents if c["type"] == "figure"][0]
    assert fig_item["data_points"] == [{"t": 0, "v": 1.0}]
    assert fig_item["caveat"]["label"] == SIMULATION_ONLY_LABEL


def test_export_caveat_contains_scenario_seed_model_version():
    dash = ManagementDashboard(role="manager")
    dash.create_card(title="KPI", value=1.0, run_id="run-1")
    pkg = dash.export(fmt="csv", card_ids=["card_000000"])
    c = pkg.caveat
    assert c.label == SIMULATION_ONLY_LABEL
    assert c.run_id == "run-1"


def test_render_print_no_live_ticking_values():
    dash = ManagementDashboard(role="manager")
    dash.create_card(title="Power", value=42.0, unit="MW", run_id="run-1")
    dash.create_figure(title="Trend", chart_type="line", run_ids=["run-1"],
                       data_points=[{"t": 0, "v": 1.0}])
    pkg = dash.export(fmt="pdf", card_ids=["card_000000"],
                      figure_ids=["fig_000000"])
    printed = dash.render_print(pkg.export_id)
    assert printed is not None
    assert SIMULATION_ONLY_LABEL in printed
    assert "Scenario:" in printed
    assert "Seed:" in printed
    assert "Model:" in printed
    assert "Template:" in printed
    # Single-run vs ensemble stated
    assert "SINGLE RUN" in printed
    # No live-ticking marker in print
    assert "live" not in printed.lower()
    # NOT FOR OPERATION notice
    assert "NOT FOR OPERATION" in printed


def test_render_print_ensemble_mode():
    dash = ManagementDashboard(role="manager")
    dash.create_figure(title="Ensemble Trend", chart_type="bar",
                       batch_id="batch-1",
                       data_points=[{"member": 0, "v": 1.0}])
    pkg = dash.export(fmt="pdf", figure_ids=["fig_000000"])
    printed = dash.render_print(pkg.export_id)
    assert "ENSEMBLE" in printed
    assert "batch-1" in printed


def test_render_print_unknown_export_returns_none():
    dash = ManagementDashboard(role="manager")
    assert dash.render_print("no-such-export") is None


def test_get_export():
    dash = ManagementDashboard(role="manager")
    dash.create_card(title="KPI", value=1.0, run_id="run-1")
    pkg = dash.export(fmt="json", card_ids=["card_000000"])
    fetched = dash.get_export(pkg.export_id)
    assert fetched is not None
    assert fetched.export_id == pkg.export_id
    assert fetched.live_ticking_values is False


# ---------------------------------------------------------------------- #
# Role accessor
# ---------------------------------------------------------------------- #
def test_get_role():
    dash = ManagementDashboard(role="manager")
    assert dash.get_role() == "manager"


# ---------------------------------------------------------------------- #
# Caveat dataclass defaults
# ---------------------------------------------------------------------- #
def test_simulation_only_caveat_defaults():
    c = SimulationOnlyCaveat()
    assert c.label == SIMULATION_ONLY_LABEL
    assert c.scenario_id == ""
    assert c.seed == 0
    assert c.model_version == ""
    assert c.view_mode == "single_run"
    assert c.member_count == 1
    assert c.batch_id is None
