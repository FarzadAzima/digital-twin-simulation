"""Tests for SIM-57: Automated run reports."""

from digital_twin.twin.experiment import ExperimentRegistry
from digital_twin.twin.history import TwinHistory
from digital_twin.twin.reports import (
    ReportGenerator,
    ReportTemplate,
    RunReport,
)


def _make_registry_with_run():
    reg = ExperimentRegistry()
    run = reg.create_run(
        scenario_id="dam-flood-scenario",
        template_id="dam-hydro",
        template_version="1.0.0",
        manifest_hash="abc123",
        seed=7,
        creator="engineer-1",
        parameters={"gate_position": 50.0, "turbine_flow": 200.0},
        tags=["flood-study"],
        notes="Baseline flood scenario",
    )
    reg.update_run_status(run.run_id, "COMPLETED")
    reg.update_run_kpis(run.run_id, {
        "peak_level_m": 412.5,
        "max_power_w": 1_500_000.0,
        "total_outflow_m3_s": 300.0,
    })
    reg.add_run_artifact(run.run_id, "reports/dam-flood-scenario/chart1.png")
    return reg, run


def test_report_generation_basic():
    reg, run = _make_registry_with_run()
    gen = ReportGenerator(reg)

    report = gen.generate_report(run.run_id, template_id="generic")

    assert report.report_id.startswith("rep_")
    assert report.run_id == run.run_id
    assert report.scenario_id == "dam-flood-scenario"
    assert report.seed == 7
    assert report.template_id == "generic"
    assert report.template_version == "1.0.0"
    assert report.kpis == {
        "peak_level_m": 412.5,
        "max_power_w": 1_500_000.0,
        "total_outflow_m3_s": 300.0,
    }
    assert report.html_content != ""
    assert "SIMULATION-ONLY NOTICE" in report.html_content
    assert "dam-flood-scenario" in report.html_content


def test_report_contains_simulation_only_notice():
    reg, run = _make_registry_with_run()
    gen = ReportGenerator(reg)
    report = gen.generate_report(run.run_id)

    # Notice appears in header and footer
    assert report.html_content.count("SIMULATION-ONLY NOTICE") >= 2
    assert "scenario id" in report.html_content.lower() or "dam-flood-scenario" in report.html_content


def test_report_regeneration_reproducible():
    """Regenerating a report produces the same KPIs and event list."""
    reg, run = _make_registry_with_run()
    gen = ReportGenerator(reg)

    report1 = gen.generate_report(run.run_id, template_id="dam")
    report2 = gen.regenerate_report(report1.report_id)

    assert report2.report_id != report1.report_id  # new report id
    assert report2.regenerated is True
    assert report2.source_report_id == report1.report_id
    assert report2.kpis == report1.kpis
    assert report2.run_id == report1.run_id
    assert report2.scenario_id == report1.scenario_id


def test_report_dam_template():
    reg, run = _make_registry_with_run()
    gen = ReportGenerator(reg)
    report = gen.generate_report(run.run_id, template_id="dam")

    assert "Dam / Hydro" in report.html_content or "dam" in report.html_content.lower()
    assert report.template_id == "dam"


def test_report_wind_template():
    reg, run = _make_registry_with_run()
    gen = ReportGenerator(reg)
    report = gen.generate_report(run.run_id, template_id="wind")

    assert report.template_id == "wind"
    assert report.html_content != ""


def test_report_custom_template():
    reg, run = _make_registry_with_run()
    gen = ReportGenerator(reg)

    custom = ReportTemplate(
        template_id="custom",
        name="Custom",
        domain="generic",
        sections=["header", "parameters", "footer"],
    )
    gen.register_template(custom)
    report = gen.generate_report(run.run_id, template_id="custom")

    assert report.html_content != ""
    assert "Parameter Table" in report.html_content


def test_report_list_by_run():
    reg, run = _make_registry_with_run()
    gen = ReportGenerator(reg)

    r1 = gen.generate_report(run.run_id)
    r2 = gen.generate_report(run.run_id)

    reports = gen.list_reports(run_id=run.run_id)
    assert len(reports) == 2
    ids = {r.report_id for r in reports}
    assert r1.report_id in ids
    assert r2.report_id in ids


def test_report_nonexistent_run():
    gen = ReportGenerator(ExperimentRegistry())
    try:
        gen.generate_report("run-does-not-exist")
        assert False, "Should have raised ValueError"
    except ValueError as e:
        assert "not found" in str(e)


def test_report_nonexistent_template():
    reg, run = _make_registry_with_run()
    gen = ReportGenerator(reg)
    try:
        gen.generate_report(run.run_id, template_id="no-such-template")
        assert False, "Should have raised ValueError"
    except ValueError as e:
        assert "not found" in str(e)


def test_report_history_event_count():
    reg, run = _make_registry_with_run()
    hist = TwinHistory()
    hist.add_event(tick=5, sim_time_ns=5_000_000_000,
                   event_type="fault_injected", payload={"fault": "flood"})
    gen = ReportGenerator(reg, history_service=hist)
    report = gen.generate_report(run.run_id)
    assert report.event_count == 1


def test_report_pdf_placeholder():
    reg, run = _make_registry_with_run()
    gen = ReportGenerator(reg)
    report = gen.generate_report(run.run_id)
    path = gen.export_pdf_placeholder(report.report_id)
    assert path == f"reports/{report.report_id}.pdf"
    assert report.pdf_path == path


__all__ = []
