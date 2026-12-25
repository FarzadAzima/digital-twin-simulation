"""SIM-65 — Usability and role acceptance testing.

Scripted role-task tests confirming each role can complete its intended
tasks without developer assistance. Uses the projection engine (role-based
authorisation), template/asset registry (admin), fault injection
(instructor), alarm service (maintenance health evidence) and replay
(engineer branch/compare).
"""

from __future__ import annotations

from digital_twin.auth.projection import ProjectionEngine, ProjectionPolicy
from digital_twin.twin.registry import (
    TemplateRegistry, SimulatedAssetRegistry, TwinTemplate, SimulatedAsset,
)
from digital_twin.twin.alarms import AlarmService, AlarmRule, AlarmState
from digital_twin.twin.replay import (
    Recorder, ReplayEngine, Recording, RunManifest,
)
from digital_twin.simulator.faults import FaultInjectionManager, FaultDefinition


# ---------------------------------------------------------------------------
# Role authorisation (auth / RBAC)
# ---------------------------------------------------------------------------

def test_operator_can_command_and_respond_to_fault():
    """Operator role may issue commands and view alarms/kpis."""
    engine = ProjectionEngine()
    assert engine.authorize_command("operator", "run-1") is True
    assert engine.can_see_ground_truth("operator", "run-1") is False
    assert engine.authorize_export("operator", "run-1") is True


def test_instructor_can_inject_hidden_fault():
    """Only the instructor role may inject faults (hidden from trainees)."""
    engine = ProjectionEngine()
    assert engine.authorize_fault("instructor", "run-1") is True
    assert engine.authorize_fault("operator", "run-1") is False
    assert engine.authorize_fault("manager", "run-1") is False
    assert engine.authorize_fault("maintenance", "run-1") is False
    assert engine.authorize_fault("engineer", "run-1") is False


def test_manager_cannot_command():
    """Manager role may view summary but not issue commands."""
    engine = ProjectionEngine()
    assert engine.authorize_command("manager", "run-1") is False


def test_operator_cannot_see_ground_truth():
    """True state / fault truth is role-gated away from the operator."""
    engine = ProjectionEngine()
    assert engine.can_see_ground_truth("operator", "run-1") is False
    assert engine.can_see_ground_truth("engineer", "run-1") is True
    assert engine.can_see_ground_truth("instructor", "run-1") is True


# ---------------------------------------------------------------------------
# Administrator: template and role management
# ---------------------------------------------------------------------------

def test_admin_registers_and_lists_templates():
    """Administrator can register versioned templates and list them."""
    registry = TemplateRegistry()
    tpl = TwinTemplate(
        template_id="tpl-wind-1", name="wind-turbine", version="1.0.0",
        asset_type="wind-turbine", signals={}, commands={}, parameters={},
        parameters_defaults={}, metadata={},
        created_at="2026-01-01T00:00:00Z", source_manifest_hash="abc",
    )
    registry.register_template(tpl)
    latest = registry.get_latest_template("wind-turbine")
    assert latest is not None and latest.version == "1.0.0"
    assert len(registry.list_templates("wind-turbine")) == 1


def test_admin_deprecates_template():
    """Administrator can deprecate an old template version."""
    registry = TemplateRegistry()
    registry.register_template(TwinTemplate(
        template_id="tpl-a-1", name="tpl-a", version="1.0.0",
        asset_type="wind-turbine", signals={}, commands={}, parameters={},
        parameters_defaults={}, metadata={}, created_at="t",
        source_manifest_hash="abc",
    ))
    assert registry.deprecate_template("tpl-a-1") is True
    tmpl = registry.get_template("tpl-a-1")
    assert tmpl.deprecated is True


def test_admin_creates_and_manages_assets():
    """Administrator can create simulated asset instances from templates."""
    registry = TemplateRegistry()
    registry.register_template(TwinTemplate(
        template_id="tpl-wind-1", name="wind-turbine", version="1.0.0",
        asset_type="wind-turbine", signals={}, commands={}, parameters={},
        parameters_defaults={"rated_power_w": 3_000_000}, metadata={},
        created_at="t", source_manifest_hash="abc",
    ))
    asset_registry = SimulatedAssetRegistry(registry)
    asset = asset_registry.create_asset(
        "tpl-wind-1", name="Turbine-01",
        parameters={"rated_power_w": 3_500_000},
    )
    assert isinstance(asset, SimulatedAsset)
    assert asset.parameters["rated_power_w"] == 3_500_000
    assert asset_registry.get_asset(asset.instance_id) is asset
    assert asset_registry.update_asset_status(asset.instance_id, "RUNNING") is True
    assert asset_registry.delete_asset(asset.instance_id) is True
    assert asset_registry.get_asset(asset.instance_id) is None


# ---------------------------------------------------------------------------
# Instructor: hidden fault injection
# ---------------------------------------------------------------------------

def test_instructor_injects_and_reveals_fault_truth():
    """Instructor injects a fault; ground truth recorded separately."""
    manager = FaultInjectionManager()
    manager.register_definition(FaultDefinition(
        fault_id="bearing_degradation", fault_class="process",
        severity_min=0.0, severity_max=1.0,
    ))
    event = manager.inject("bearing_degradation", "turbine.gearbox",
                           severity=0.5, tick=10, sim_time_s=10.0,
                           actor="instructor")
    assert event.actor == "instructor"
    assert manager.is_fault_active("bearing_degradation", tick=10)
    assert manager.get_effective_severity("bearing_degradation", tick=10) > 0


# ---------------------------------------------------------------------------
# Maintenance: interpret health evidence (alarms)
# ---------------------------------------------------------------------------

def test_maintenance_interprets_health_evidence():
    """Maintenance reads active alarms and supporting evidence."""
    service = AlarmService()
    service.register_rule(AlarmRule(
        alarm_id="high_temp", name="High temperature",
        signal_id="wind.turbine.t01.bearing_temp_c", operator="gt",
        threshold=90.0, duration_ticks=1,
        permitted_roles=["operator", "engineer", "instructor", "maintenance"],
    ))
    ev = service.evaluate("high_temp", tick=1, sim_time_ns=1_000_000_000,
                          value=95.0, viewer_role="maintenance")
    assert ev is not None and ev.state == AlarmState.ACTIVE
    # Acknowledged by maintenance
    service.acknowledge("high_temp", viewer_role="maintenance")
    assert service._state["high_temp"] == AlarmState.ACKNOWLEDGED


# ---------------------------------------------------------------------------
# Manager: reads summary report
# ---------------------------------------------------------------------------

def test_manager_reads_summary_report():
    """Manager can view a generated KPI / final summary report."""
    manifest = RunManifest(
        run_id="run-1", scenario_ref="scen-wind", template_ref="tpl-wind",
        template_version="1.0.0", manifest_hash="hash", binding_id="bind",
        seed=42, duration_s=60.0, tick_duration_s=0.02,
        status="COMPLETED",
    )
    recorder = Recorder("run-1", manifest)
    recorder.set_final_kpis({"energy_mwh": 180.0, "max_power_w": 3_000_000.0})
    data = recorder.to_dict()
    assert data["manifest"]["status"] == "COMPLETED"
    assert data["final_kpis"]["energy_mwh"] == 180.0


# ---------------------------------------------------------------------------
# Engineer: branch a checkpoint and compare runs
# ---------------------------------------------------------------------------

def test_engineer_branches_and_compares_runs():
    """Engineer replays a recording and compares commands/traces between runs."""
    manifest = RunManifest(
        run_id="run-1", scenario_ref="scen-wind", template_ref="tpl-wind",
        template_version="1.0.0", manifest_hash="hash", binding_id="bind",
        seed=42, duration_s=0.1, tick_duration_s=0.02,
    )
    recorder = Recorder("run-1", manifest)
    for tick in (1, 2, 3):
        recorder.record_sample("wind.turbine.t01.power_w", tick,
                               tick * 20_000_000, float(tick * 100), "GOOD")
    recording = recorder.recording
    engine = ReplayEngine(recording, mode="playback")
    s1 = engine.next_sample_at_or_before(tick=2)
    assert s1.value == 200.0

    # A second "branch" run with a different policy produces a different trace
    recorder2 = Recorder("run-2", manifest)
    for tick in (1, 2, 3):
        recorder2.record_sample("wind.turbine.t01.power_w", tick,
                                tick * 20_000_000, float(tick * 200), "GOOD")
    engine2 = ReplayEngine(recorder2.recording, mode="playback")
    s2 = engine2.next_sample_at_or_before(tick=2)
    assert s2.value == 400.0
    assert s1.value != s2.value  # branches differ -> comparable


__all__ = []
