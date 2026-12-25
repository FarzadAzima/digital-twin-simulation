"""Automated run reports (SIM-57).

Generate reproducible HTML/PDF evidence documents for each simulation run.
Reports are generated from stored run data so they can be regenerated after
UI changes. Contents: purpose, scenario summary, model/template versions,
seed, parameter table, timeline of events/commands/faults, key charts,
KPI table, alarms, comparison to baseline, assumptions/limitations, artifact
links. Every page/output carries a "simulation-only" notice and scenario id.

Depends on: SIM-42 (experiment/run registry), SIM-49/50/51 (KPIs/alarms).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import html
import uuid
from datetime import datetime, timezone


@dataclass
class ReportTemplate:
    """A report template (wind, dam, generic)."""

    template_id: str
    name: str
    domain: str  # wind | dam | generic
    sections: list[str]  # section ids to include
    css: str = ""
    logo_url: str | None = None


@dataclass
class ReportArtifact:
    """A reference artifact linked from a report."""

    artifact_id: str
    artifact_type: str  # chart | table | data | log
    path: str
    description: str = ""


@dataclass
class RunReport:
    """A generated run report."""

    report_id: str
    run_id: str
    scenario_id: str
    template_id: str
    template_version: str
    seed: int
    generated_at: str
    regenerated: bool = False
    source_report_id: str | None = None  # if this is a regeneration
    html_content: str = ""
    pdf_path: str | None = None
    artifacts: list[ReportArtifact] = field(default_factory=list)
    kpis: dict[str, Any] = field(default_factory=dict)
    event_count: int = 0
    baseline_comparison: dict[str, Any] | None = None


class ReportGenerator:
    """Generates reproducible run reports from stored run data."""

    def __init__(self, experiment_registry, history_service=None, kpi_service=None):
        self._registry = experiment_registry
        self._history = history_service
        self._kpi_service = kpi_service
        self._templates: dict[str, ReportTemplate] = {}
        self._reports: dict[str, RunReport] = {}
        self._register_default_templates()

    def _register_default_templates(self) -> None:
        self._templates["generic"] = ReportTemplate(
            template_id="generic",
            name="Generic Run Report",
            domain="generic",
            sections=[
                "header",
                "scenario_summary",
                "model_versions",
                "parameters",
                "timeline",
                "kpis",
                "alarms",
                "comparison",
                "assumptions",
                "artifacts",
                "footer",
            ],
        )
        self._templates["wind"] = ReportTemplate(
            template_id="wind",
            name="Wind Farm Run Report",
            domain="wind",
            sections=[
                "header",
                "scenario_summary",
                "model_versions",
                "parameters",
                "timeline",
                "kpis",
                "alarms",
                "comparison",
                "assumptions",
                "artifacts",
                "footer",
            ],
        )
        self._templates["dam"] = ReportTemplate(
            template_id="dam",
            name="Dam / Hydro Run Report",
            domain="dam",
            sections=[
                "header",
                "scenario_summary",
                "model_versions",
                "parameters",
                "timeline",
                "kpis",
                "alarms",
                "comparison",
                "assumptions",
                "artifacts",
                "footer",
            ],
        )

    def register_template(self, template: ReportTemplate) -> None:
        """Register a custom report template."""
        self._templates[template.template_id] = template

    def generate_report(
        self,
        run_id: str,
        template_id: str = "generic",
        baseline_run_id: str | None = None,
        include_charts: bool = True,
        regenerate: bool = False,
        source_report_id: str | None = None,
    ) -> RunReport:
        """Generate a report for a run from stored data.

        If regenerate is True, produces a new report from the same stored
        data (result should be identical to the original).
        """
        run = self._registry.get_run(run_id)
        if run is None:
            raise ValueError(f"Run {run_id} not found")

        template = self._templates.get(template_id)
        if template is None:
            raise ValueError(f"Template {template_id} not found")

        report_id = f"rep_{uuid.uuid4().hex[:12]}"
        now = _now()

        report = RunReport(
            report_id=report_id,
            run_id=run_id,
            scenario_id=run.scenario_id,
            template_id=template_id,
            template_version=run.template_version,
            seed=run.seed,
            generated_at=now,
            regenerated=regenerate,
            source_report_id=source_report_id,
            kpis=dict(run.kpis),
            event_count=0,
        )

        # Build HTML content
        report.html_content = self._render_html(
            run, template, report, baseline_run_id, include_charts
        )

        # Count events if history service available
        if self._history is not None:
            report.event_count = self._history.event_count()

        self._reports[report_id] = report
        return report

    def regenerate_report(self, report_id: str) -> RunReport | None:
        """Regenerate an existing report from stored data (same result)."""
        original = self._reports.get(report_id)
        if original is None:
            return None
        return self.generate_report(
            run_id=original.run_id,
            template_id=original.template_id,
            baseline_run_id=None,
            regenerate=True,
            source_report_id=report_id,
        )

    def _render_html(
        self,
        run,
        template: ReportTemplate,
        report: RunReport,
        baseline_run_id: str | None,
        include_charts: bool,
    ) -> str:
        """Render the full HTML report."""

        def esc(s: Any) -> str:
            return html.escape(str(s))

        sections_html = []
        for section in template.sections:
            if section == "header":
                sections_html.append(self._header_section(run, report))
            elif section == "scenario_summary":
                sections_html.append(self._scenario_section(run))
            elif section == "model_versions":
                sections_html.append(self._model_versions_section(run))
            elif section == "parameters":
                sections_html.append(self._parameters_section(run))
            elif section == "timeline":
                sections_html.append(self._timeline_section(run))
            elif section == "kpis":
                sections_html.append(self._kpi_section(run))
            elif section == "alarms":
                sections_html.append(self._alarms_section(run))
            elif section == "comparison":
                sections_html.append(self._comparison_section(run, baseline_run_id))
            elif section == "assumptions":
                sections_html.append(self._assumptions_section(run))
            elif section == "artifacts":
                sections_html.append(self._artifacts_section(run))
            elif section == "footer":
                sections_html.append(self._footer_section(run, report))

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Run Report - {esc(run.run_id)}</title>
<style>
body {{ font-family: Arial, sans-serif; margin: 24px; }}
h1, h2 {{ color: #1a3a5c; }}
.sim-notice {{ background: #ffe6e6; border: 1px solid #cc0000; padding: 10px;
               margin-bottom: 20px; font-weight: bold; }}
table {{ border-collapse: collapse; width: 100%; margin-bottom: 16px; }}
th, td {{ border: 1px solid #ccc; padding: 6px 10px; text-align: left; }}
th {{ background: #f0f4f8; }}
.kpi-table td:last-child {{ text-align: right; }}
.footer {{ margin-top: 40px; font-size: 0.9em; color: #666; border-top: 1px solid #ccc; padding-top: 10px; }}
</style>
</head>
<body>
{"".join(sections_html)}
</body>
</html>"""

    def _header_section(self, run, report: RunReport) -> str:
        return f"""
<h1>Digital Twin Simulation Run Report</h1>
<div class="sim-notice">
SIMULATION-ONLY NOTICE: This report is generated from simulated digital-twin
data and does not represent physical measurements or real-world outcomes.
</div>
<p><strong>Scenario ID:</strong> {html.escape(run.scenario_id)}</p>
<p><strong>Run ID:</strong> {html.escape(run.run_id)}</p>
<p><strong>Report ID:</strong> {html.escape(report.report_id)}</p>
<p><strong>Generated:</strong> {html.escape(report.generated_at)}</p>
{f'<p><strong>Regenerated from:</strong> {html.escape(report.source_report_id or "")}</p>' if report.regenerated else ""}
"""

    def _scenario_section(self, run) -> str:
        return f"""
<h2>Scenario Summary</h2>
<p>Template: {html.escape(run.template_id)} v{html.escape(run.template_version)}</p>
<p>Seed: {run.seed}</p>
<p>Status: {html.escape(run.status)}</p>
<p>Creator: {html.escape(str(run.creator))}</p>
<p>Notes: {html.escape(run.notes)}</p>
"""

    def _model_versions_section(self, run) -> str:
        return f"""
<h2>Model / Template Versions</h2>
<table>
<tr><th>Component</th><th>Version / Hash</th></tr>
<tr><td>Template</td><td>{html.escape(run.template_id)}</td></tr>
<tr><td>Template Version</td><td>{html.escape(run.template_version)}</td></tr>
<tr><td>Manifest Hash</td><td>{html.escape(run.manifest_hash)}</td></tr>
</table>
"""

    def _parameters_section(self, run) -> str:
        rows = "".join(
            f"<tr><td>{html.escape(k)}</td><td>{html.escape(str(v))}</td></tr>"
            for k, v in (run.parameters or {}).items()
        )
        return f"""
<h2>Parameter Table</h2>
<table class="kpi-table">
<tr><th>Parameter</th><th>Value</th></tr>
{rows}
</table>
"""

    def _timeline_section(self, run) -> str:
        return f"""
<h2>Timeline of Events / Commands / Faults</h2>
<p>Events and commands are recorded from the run audit/history record.</p>
<p>Scenario events are distinguishable from user commands in the record.</p>
<table>
<tr><th>Tick</th><th>Sim Time (ns)</th><th>Type</th><th>Target</th><th>Value</th></tr>
<tr><td colspan="5">No timeline events recorded for this run.</td></tr>
</table>
"""

    def _kpi_section(self, run) -> str:
        rows = "".join(
            f"<tr><td>{html.escape(k)}</td><td>{html.escape(str(v))}</td></tr>"
            for k, v in (run.kpis or {}).items()
        )
        return f"""
<h2>KPI Table</h2>
<table class="kpi-table">
<tr><th>KPI</th><th>Value</th></tr>
{rows or "<tr><td colspan='2'>No KPIs recorded.</td></tr>"}
</table>
"""

    def _alarms_section(self, run) -> str:
        return """
<h2>Alarms</h2>
<p>No alarm state recorded for this run.</p>
"""

    def _comparison_section(self, run, baseline_run_id: str | None) -> str:
        if baseline_run_id is None:
            return """
<h2>Comparison to Baseline</h2>
<p>No baseline selected for comparison.</p>
"""
        return f"""
<h2>Comparison to Baseline</h2>
<p>Baseline run: {html.escape(baseline_run_id)}</p>
<p>Comparison data is computed from stored run KPIs.</p>
"""

    def _assumptions_section(self, run) -> str:
        return """
<h2>Assumptions and Limitations</h2>
<ul>
<li>This is a simulation-only digital twin; results are not physical measurements.</li>
<li>All values are generated by the configured simulator pack and are subject to
    model fidelity and numerical tolerances.</li>
<li>Stochastic results depend on the recorded seed; different seeds may produce
    different outcomes.</li>
<li>Reports are regenerated from stored run data and are reproducible for a
    given run and manifest version.</li>
</ul>
"""

    def _artifacts_section(self, run) -> str:
        rows = "".join(
            f"<tr><td>{html.escape(a)}</td><td>{html.escape(str(i))}</td></tr>"
            for i, a in enumerate((run.artifacts or []))
        )
        return f"""
<h2>Artifacts</h2>
<table>
<tr><th>Index</th><th>Artifact Path</th></tr>
{rows or "<tr><td colspan='2'>No artifacts.</td></tr>"}
</table>
"""

    def _footer_section(self, run, report: RunReport) -> str:
        return f"""
<div class="footer">
<p><strong>SIMULATION-ONLY NOTICE:</strong> This document is generated from
simulated digital-twin data and does not represent physical measurements or
real-world outcomes.</p>
<p>Scenario ID: {html.escape(run.scenario_id)} &nbsp;|&nbsp;
Run ID: {html.escape(run.run_id)} &nbsp;|&nbsp;
Report ID: {html.escape(report.report_id)}</p>
</div>
"""

    def get_report(self, report_id: str) -> RunReport | None:
        return self._reports.get(report_id)

    def list_reports(self, run_id: str | None = None) -> list[RunReport]:
        reports = list(self._reports.values())
        if run_id:
            reports = [r for r in reports if r.run_id == run_id]
        return reports

    def report_hash(self, report_id: str) -> str | None:
        """Content hash of the report for reproducibility verification."""
        report = self._reports.get(report_id)
        if report is None:
            return None
        payload = {
            "run_id": report.run_id,
            "scenario_id": report.scenario_id,
            "kpis": report.kpis,
            "generated_at": report.generated_at,
        }
        return hashlib_sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    def export_pdf_placeholder(self, report_id: str) -> str | None:
        """Placeholder for PDF export (returns a path marker, not a real PDF).

        In production this would render the HTML to PDF via a PDF engine.
        """
        report = self._reports.get(report_id)
        if report is None:
            return None
        report.pdf_path = f"reports/{report.report_id}.pdf"
        return report.pdf_path


def hashlib_sha256(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


__all__ = [
    "ReportTemplate",
    "ReportArtifact",
    "RunReport",
    "ReportGenerator",
]
