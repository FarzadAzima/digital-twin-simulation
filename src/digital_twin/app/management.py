"""Management / reporting dashboard (SIM-51).

Low-frequency (<= 1 Hz / on-demand) data policy, "SIMULATION ONLY" labelling
on every card / chart / export / print, scenario / seed / model-version caveats
on every figure, ensemble vs single-run distinction, and no live-ticking
values in print.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

SIMULATION_ONLY_LABEL = "SIMULATION ONLY"

MAX_MANAGEMENT_HZ = 1.0  # management data policy ceiling

DataPolicy = Literal["on_demand", "low_frequency_1hz"]
ViewMode = Literal["single_run", "ensemble"]


@dataclass
class SimulationOnlyCaveat:
    """Caveat printed on every management card, chart, export and print.

    Carries the simulation-only label plus scenario / seed / model-version
    provenance so no figure can be mistaken for live plant data.
    """

    label: str = SIMULATION_ONLY_LABEL
    scenario_id: str = ""
    seed: int = 0
    model_version: str = ""
    template_version: str = ""
    manifest_hash: str = ""
    binding_id: str = ""
    run_id: str = ""
    batch_id: str | None = None
    view_mode: ViewMode = "single_run"
    member_count: int = 1
    generated_at_wall_s: float = field(default_factory=lambda: __import__("time").time())


@dataclass
class ManagementCard:
    """A management summary card.

    Management cards obey the low-frequency data policy: they are updated
    on-demand or at <= 1 Hz and must not be live-ticked.
    """

    card_id: str
    title: str
    value: Any
    unit: str | None
    data_policy: DataPolicy = "on_demand"
    last_updated_tick: int = 0
    last_updated_sim_time_ns: int = 0
    caveat: SimulationOnlyCaveat = field(default_factory=SimulationOnlyCaveat)
    live_ticking: bool = False  # enforced False by the dashboard


@dataclass
class ManagementFigure:
    """A management chart / figure.

    Every figure carries the simulation-only caveat and an explicit
    single-run vs ensemble distinction. Print output strips live-ticking.
    """

    figure_id: str
    title: str
    chart_type: str  # line | bar | kpi | table
    data_points: list[dict[str, Any]] = field(default_factory=list)
    caveat: SimulationOnlyCaveat = field(default_factory=SimulationOnlyCaveat)
    view_mode: ViewMode = "single_run"
    member_count: int = 1
    printable: bool = True


@dataclass
class ExportPackage:
    """An export / print package.

    Print / export output never contains live-ticking values: values are
    snapshots taken at export time.
    """

    export_id: str
    format: str  # pdf | csv | png | json
    contents: list[dict[str, Any]] = field(default_factory=list)
    caveat: SimulationOnlyCaveat = field(default_factory=SimulationOnlyCaveat)
    live_ticking_values: bool = False  # invariant: False for print/export


class ManagementDashboard:
    """Management / reporting dashboard (SIM-51).

    Depends on an ExperimentRegistry (run/provenance) and optionally an
    EnsembleExecutor (ensemble membership). All output is simulation-labelled
    and governed by the <= 1 Hz / on-demand data policy.
    """

    def __init__(
        self,
        experiment_registry=None,
        ensemble_executor=None,
        role: str = "manager",
        run_id: str = "",
    ):
        self._experiment_registry = experiment_registry
        self._ensemble_executor = ensemble_executor
        self._role = role
        self._run_id = run_id

        self._cards: dict[str, ManagementCard] = {}
        self._figures: dict[str, ManagementFigure] = {}
        self._exports: dict[str, ExportPackage] = {}
        self._card_counter = 0
        self._figure_counter = 0
        self._export_counter = 0

    # ------------------------------------------------------------------ #
    # Data policy: <= 1 Hz or on-demand only
    # ------------------------------------------------------------------ #
    def enforce_data_policy(self, requested_hz: float | None,
                            policy: DataPolicy = "on_demand") -> tuple[bool, str]:
        """Check a requested subscription/update rate against the policy.

        Returns (allowed, reason). Management views must not tick faster than
        1 Hz unless the policy is on-demand.
        """
        if policy == "on_demand":
            return True, "on_demand"
        if requested_hz is None:
            return True, "unspecified_on_demand"
        if requested_hz <= MAX_MANAGEMENT_HZ:
            return True, f"within_policy_{MAX_MANAGEMENT_HZ}hz"
        return False, (
            f"requested {requested_hz} Hz exceeds management policy ceiling "
            f"{MAX_MANAGEMENT_HZ} Hz"
        )

    # ------------------------------------------------------------------ #
    # Caveat construction from run provenance
    # ------------------------------------------------------------------ #
    def _caveat_for_run(self, run_id: str) -> SimulationOnlyCaveat:
        caveat = SimulationOnlyCaveat(run_id=run_id, view_mode="single_run",
                                      member_count=1)
        reg = self._experiment_registry
        if reg is None:
            return caveat
        run = reg.get_run(run_id)
        if run is None:
            return caveat
        caveat.scenario_id = run.scenario_id
        caveat.seed = run.seed
        caveat.template_version = run.template_version
        caveat.manifest_hash = run.manifest_hash
        caveat.binding_id = run.binding_id or ""
        return caveat

    def _caveat_for_batch(self, batch_id: str) -> SimulationOnlyCaveat:
        caveat = SimulationOnlyCaveat(batch_id=batch_id, view_mode="ensemble",
                                      member_count=0)
        ex = self._ensemble_executor
        if ex is None:
            return caveat
        batch = ex.get_batch(batch_id)
        if batch is None:
            return caveat
        caveat.scenario_id = batch.scenario_id
        caveat.template_version = batch.template_version
        caveat.member_count = batch.member_count
        # Seed is per-member in an ensemble; report the master seed if known.
        members = ex.get_batch_members(batch_id)
        if members:
            caveat.seed = members[0].seed
        return caveat

    # ------------------------------------------------------------------ #
    # Cards
    # ------------------------------------------------------------------ #
    def create_card(
        self,
        title: str,
        value: Any,
        unit: str | None = None,
        run_id: str | None = None,
        data_policy: DataPolicy = "on_demand",
        tick: int = 0,
        sim_time_ns: int = 0,
        card_id: str | None = None,
    ) -> ManagementCard:
        """Create a management card carrying the simulation-only caveat."""
        rid = run_id or self._run_id
        caveat = self._caveat_for_run(rid) if rid else SimulationOnlyCaveat()
        cid = card_id or f"card_{self._card_counter:06d}"
        self._card_counter += 1
        card = ManagementCard(
            card_id=cid, title=title, value=value, unit=unit,
            data_policy=data_policy, last_updated_tick=tick,
            last_updated_sim_time_ns=sim_time_ns, caveat=caveat,
            live_ticking=False,
        )
        self._cards[cid] = card
        return card

    def update_card(self, card_id: str, value: Any,
                    tick: int = 0, sim_time_ns: int = 0) -> ManagementCard | None:
        card = self._cards.get(card_id)
        if card is None:
            return None
        card.value = value
        card.last_updated_tick = tick
        card.last_updated_sim_time_ns = sim_time_ns
        card.live_ticking = False  # invariant
        self._cards[card_id] = card
        return card

    def get_card(self, card_id: str) -> ManagementCard | None:
        return self._cards.get(card_id)

    def list_cards(self) -> list[ManagementCard]:
        return list(self._cards.values())

    # ------------------------------------------------------------------ #
    # Figures (single-run vs ensemble)
    # ------------------------------------------------------------------ #
    def create_figure(
        self,
        title: str,
        chart_type: str,
        run_ids: list[str] | None = None,
        batch_id: str | None = None,
        data_points: list[dict[str, Any]] | None = None,
        figure_id: str | None = None,
    ) -> ManagementFigure:
        """Create a figure with a simulation-only caveat and run/vs-ensemble mode.

        If `batch_id` is given the figure is an ensemble figure; otherwise it
        is single-run (the first run_id provides provenance).
        """
        fid = figure_id or f"fig_{self._figure_counter:06d}"
        self._figure_counter += 1

        if batch_id is not None:
            caveat = self._caveat_for_batch(batch_id)
            view_mode: ViewMode = "ensemble"
            member_count = caveat.member_count
        elif run_ids:
            caveat = self._caveat_for_run(run_ids[0])
            view_mode = "single_run"
            member_count = 1
        else:
            caveat = SimulationOnlyCaveat()
            view_mode = "single_run"
            member_count = 1

        figure = ManagementFigure(
            figure_id=fid, title=title, chart_type=chart_type,
            data_points=data_points or [], caveat=caveat,
            view_mode=view_mode, member_count=member_count, printable=True,
        )
        self._figures[fid] = figure
        return figure

    def is_ensemble(self, figure_id: str) -> bool:
        fig = self._figures.get(figure_id)
        if fig is None:
            return False
        return fig.view_mode == "ensemble"

    def get_figure(self, figure_id: str) -> ManagementFigure | None:
        return self._figures.get(figure_id)

    def list_figures(self) -> list[ManagementFigure]:
        return list(self._figures.values())

    # ------------------------------------------------------------------ #
    # Export / print — no live-ticking values
    # ------------------------------------------------------------------ #
    def export(self, fmt: str, figure_ids: list[str] | None = None,
               card_ids: list[str] | None = None,
               export_id: str | None = None) -> ExportPackage:
        """Build an export / print package.

        All values are snapshots at export time; live_ticking_values is
        invariant False so print output never shows live-ticking.
        """
        eid = export_id or f"exp_{self._export_counter:06d}"
        self._export_counter += 1

        contents: list[dict[str, Any]] = []
        for fid in (figure_ids or []):
            fig = self._figures.get(fid)
            if fig is None:
                continue
            contents.append({
                "type": "figure",
                "figure_id": fig.figure_id,
                "title": fig.title,
                "chart_type": fig.chart_type,
                "data_points": list(fig.data_points),  # snapshot, not live
                "view_mode": fig.view_mode,
                "member_count": fig.member_count,
                "caveat": {
                    "label": fig.caveat.label,
                    "scenario_id": fig.caveat.scenario_id,
                    "seed": fig.caveat.seed,
                    "model_version": fig.caveat.model_version,
                    "template_version": fig.caveat.template_version,
                    "manifest_hash": fig.caveat.manifest_hash,
                    "binding_id": fig.caveat.binding_id,
                    "run_id": fig.caveat.run_id,
                    "batch_id": fig.caveat.batch_id,
                    "view_mode": fig.caveat.view_mode,
                    "member_count": fig.caveat.member_count,
                },
                "printable": fig.printable,
            })
        for cid in (card_ids or []):
            card = self._cards.get(cid)
            if card is None:
                continue
            contents.append({
                "type": "card",
                "card_id": card.card_id,
                "title": card.title,
                "value": card.value,  # snapshot at export time
                "unit": card.unit,
                "data_policy": card.data_policy,
                "last_updated_tick": card.last_updated_tick,
                "last_updated_sim_time_ns": card.last_updated_sim_time_ns,
                "caveat": {
                    "label": card.caveat.label,
                    "scenario_id": card.caveat.scenario_id,
                    "seed": card.caveat.seed,
                    "model_version": card.caveat.model_version,
                    "template_version": card.caveat.template_version,
                    "manifest_hash": card.caveat.manifest_hash,
                    "binding_id": card.caveat.binding_id,
                    "run_id": card.caveat.run_id,
                    "batch_id": card.caveat.batch_id,
                    "view_mode": card.caveat.view_mode,
                },
            })

        # Derive a combined caveat from the first content item, else default.
        combined = SimulationOnlyCaveat()
        if contents:
            first = contents[0]["caveat"]
            combined = SimulationOnlyCaveat(
                label=first.get("label", SIMULATION_ONLY_LABEL),
                scenario_id=first.get("scenario_id", ""),
                seed=first.get("seed", 0),
                model_version=first.get("model_version", ""),
                template_version=first.get("template_version", ""),
                manifest_hash=first.get("manifest_hash", ""),
                binding_id=first.get("binding_id", ""),
                run_id=first.get("run_id", ""),
                batch_id=first.get("batch_id"),
                view_mode=first.get("view_mode", "single_run"),
                member_count=first.get("member_count", 1),
            )

        package = ExportPackage(
            export_id=eid, format=fmt, contents=contents, caveat=combined,
            live_ticking_values=False,
        )
        self._exports[eid] = package
        return package

    def render_print(self, export_id: str) -> str | None:
        """Render a print representation of an export package.

        The printed output contains simulation-only labelling and caveats, and
        never live-ticking values.
        """
        pkg = self._exports.get(export_id)
        if pkg is None:
            return None
        lines: list[str] = []
        lines.append(f"{pkg.caveat.label}")
        lines.append(f"Scenario: {pkg.caveat.scenario_id}  |  "
                     f"Seed: {pkg.caveat.seed}  |  "
                     f"Model: {pkg.caveat.model_version}  |  "
                     f"Template: {pkg.caveat.template_version}")
        if pkg.caveat.batch_id is not None:
            lines.append(f"Mode: ENSEMBLE (batch {pkg.caveat.batch_id}, "
                         f"{pkg.caveat.member_count} members)")
        else:
            lines.append(f"Mode: SINGLE RUN (run {pkg.caveat.run_id})")
        lines.append("")
        for item in pkg.contents:
            if item["type"] == "figure":
                lines.append(f"Figure: {item['title']} ({item['chart_type']})")
                lines.append(f"  mode={item['view_mode']} members={item['member_count']}")
                lines.append(f"  points={len(item['data_points'])} (snapshot, not live)")
            else:
                lines.append(f"Card: {item['title']} = {item['value']} "
                             f"{item.get('unit') or ''}")
        lines.append("")
        lines.append("NOT FOR OPERATION OF PHYSICAL EQUIPMENT — SIMULATION ONLY.")
        return "\n".join(lines)

    def get_export(self, export_id: str) -> ExportPackage | None:
        return self._exports.get(export_id)

    def get_role(self) -> str:
        return self._role


__all__ = [
    "ManagementDashboard",
    "SimulationOnlyCaveat",
    "ManagementCard",
    "ManagementFigure",
    "ExportPackage",
    "SIMULATION_ONLY_LABEL",
    "MAX_MANAGEMENT_HZ",
    "DataPolicy",
    "ViewMode",
]
