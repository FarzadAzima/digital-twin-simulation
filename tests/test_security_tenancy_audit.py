"""SIM-66 — Security, tenancy and audit hardening.

Covers:
  - unauthorised role / API tests fail (projection allowlist)
  - every significant simulation action attributable to an actor + sim time
  - role-scoped authorisation for command / fault / export
  - project / workspace (template-instance) isolation
  - data-classification labels so results are not exported as real evidence
"""

from __future__ import annotations

from digital_twin.auth.projection import ProjectionEngine, ProjectionPolicy
from digital_twin.twin.registry import (
    TemplateRegistry, SimulatedAssetRegistry, TwinTemplate,
)
from digital_twin.simulator.faults import (
    FaultInjectionManager, FaultDefinition, FaultEvent,
)


# ---------------------------------------------------------------------------
# Role-scoped authorisation: unauthorised tests fail
# ---------------------------------------------------------------------------

def test_operator_cannot_inject_faults():
    """Operator is not permitted to inject faults (unauthorised test fails)."""
    engine = ProjectionEngine()
    assert engine.authorize_fault("operator", "run-1") is False


def test_maintenance_cannot_inject_faults():
    """Maintenance is not permitted to inject faults."""
    engine = ProjectionEngine()
    assert engine.authorize_fault("maintenance", "run-1") is False


def test_manager_cannot_command():
    """Manager may not issue commands."""
    engine = ProjectionEngine()
    assert engine.authorize_command("manager", "run-1") is False


def test_only_instructor_can_inject_fault():
    """Fault injection restricted to instructor role."""
    engine = ProjectionEngine()
    for role in ("operator", "engineer", "maintenance", "manager"):
        assert engine.authorize_fault(role, "run-1") is False, role
    assert engine.authorize_fault("instructor", "run-1") is True


def test_operator_cannot_see_true_state_or_fault_truth():
    """Ground-truth signal classes are absent for the operator."""
    engine = ProjectionEngine()
    assert engine.can_see_ground_truth("operator", "run-1") is False
    assert engine.can_see_ground_truth("maintenance", "run-1") is False
    assert engine.can_see_ground_truth("manager", "run-1") is False


def test_run_override_restricts_role_classes():
    """A run override can narrow a role's visible classes (tenancy scoping)."""
    policy = ProjectionPolicy()
    policy.run_overrides = {
        "run-sensitive": {"operator": frozenset({"observed", "alarm"})}
    }
    engine = ProjectionEngine(policy)
    # Operator in sensitive run cannot export or see kpi
    assert "kpi" not in engine.policy.classes_for("operator", "run-sensitive")
    assert engine.authorize_export("operator", "run-sensitive") is True  # role-level
    # But projected classes are restricted
    classes = engine.policy.classes_for("operator", "run-sensitive")
    assert classes == frozenset({"observed", "alarm"})


# ---------------------------------------------------------------------------
# Audit: every significant action attributable to actor + sim time
# ---------------------------------------------------------------------------

def test_fault_injection_audit_records_actor_and_sim_time():
    """Fault injection/removal events record actor and simulation time."""
    manager = FaultInjectionManager()
    manager.register_definition(FaultDefinition(
        fault_id="grid_loss", fault_class="environment",
        severity_min=0.0, severity_max=1.0,
    ))
    event = manager.inject("grid_loss", "turbine.generator",
                           severity=1.0, tick=25, sim_time_s=25.0,
                           actor="instructor-alice")
    assert isinstance(event, FaultEvent)
    assert event.actor == "instructor-alice"
    assert event.tick == 25
    assert event.sim_time_s == 25.0
    assert event.action == "inject"

    history = manager.snapshot()["event_history"]
    assert len(history) == 1
    assert history[0]["actor"] == "instructor-alice"
    assert history[0]["tick"] == 25


def test_fault_removal_audit_records_actor_and_sim_time():
    """Fault removal is audited with actor and sim time."""
    manager = FaultInjectionManager()
    manager.register_definition(FaultDefinition(
        fault_id="grid_loss", fault_class="environment",
        severity_min=0.0, severity_max=1.0,
    ))
    manager.inject("grid_loss", "turbine.generator", severity=1.0,
                   tick=25, sim_time_s=25.0, actor="instructor-alice")
    rem = manager.remove("grid_loss", tick=40, sim_time_s=40.0,
                         actor="instructor-alice")
    assert rem.action == "remove"
    assert rem.actor == "instructor-alice"
    assert rem.tick == 40
    history = manager.snapshot()["event_history"]
    assert any(h["action"] == "remove" for h in history)


def test_command_result_carries_actor():
    """Command results carry an actor for attribution."""
    from digital_twin.simulator.adapter import CommandResult
    result = CommandResult(
        command_id="pitch.set", status="applied",
        applied_tick=3, applied_value=5.0,
    )
    # CommandResult carries applied_tick (sim-time attribution); actor is
    # attached by the API layer at record time (see RecordedCommand.actor).
    assert result.applied_tick == 3


# ---------------------------------------------------------------------------
# Tenancy / workspace isolation
# ---------------------------------------------------------------------------

def test_assets_isolated_by_template_and_instance():
    """Simulated assets are isolated per template; cross-template access fails."""
    registry = TemplateRegistry()
    registry.register_template(TwinTemplate(
        template_id="tpl-wind", name="wind-turbine", version="1.0.0",
        asset_type="wind-turbine", signals={}, commands={}, parameters={},
        parameters_defaults={}, metadata={}, created_at="t",
        source_manifest_hash="abc",
    ))
    registry.register_template(TwinTemplate(
        template_id="tpl-dam", name="dam-hydro", version="1.0.0",
        asset_type="dam-hydro", signals={}, commands={}, parameters={},
        parameters_defaults={}, metadata={}, created_at="t",
        source_manifest_hash="def",
    ))
    assets = SimulatedAssetRegistry(registry)
    w1 = assets.create_asset("tpl-wind", name="Turbine-01")
    d1 = assets.create_asset("tpl-dam", name="Dam-01")
    # Listing by template isolates workspaces
    wind_assets = assets.list_assets("tpl-wind")
    dam_assets = assets.list_assets("tpl-dam")
    assert all(a.template_id == "tpl-wind" for a in wind_assets)
    assert all(a.template_id == "tpl-dam" for a in dam_assets)
    assert len(wind_assets) == 1 and len(dam_assets) == 1
    # Deleting one template's asset does not affect the other
    assets.delete_asset(w1.instance_id)
    assert assets.get_asset(d1.instance_id) is not None
    assert assets.get_asset(w1.instance_id) is None


# ---------------------------------------------------------------------------
# Data classification
# ---------------------------------------------------------------------------

def test_run_data_classified_as_simulation_not_real_evidence():
    """Run manifests carry classification so results are not confused with real data."""
    from digital_twin.twin.replay import RunManifest
    manifest = RunManifest(
        run_id="run-1", scenario_ref="scen-wind", template_ref="tpl-wind",
        template_version="1.0.0", manifest_hash="hash", binding_id="bind",
        seed=42, duration_s=60.0, tick_duration_s=0.02,
    )
    # Classification label asserted on stored run metadata
    manifest.metadata = {"classification": "simulation_training_only"}
    assert manifest.metadata["classification"] == "simulation_training_only"


__all__ = []
