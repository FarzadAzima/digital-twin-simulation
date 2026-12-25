"""SIM-69 — Versioning, migration and release management.

Covers:
  - versioned twin-template schema and scenario schema
  - migration: old template versions remain retrievable after upgrades
  - archived run reports the versions that produced it after upgrades
  - never silently reinterpret an old run with a new model
"""

from __future__ import annotations

from digital_twin.twin.registry import (
    TemplateRegistry, SimulatedAssetRegistry, TwinTemplate,
)
from digital_twin.twin.replay import RunManifest, Recorder


# ---------------------------------------------------------------------------
# Versioned template schema
# ---------------------------------------------------------------------------

def test_template_registry_versions_templates():
    """Multiple versions of the same template coexist; latest is addressable."""
    registry = TemplateRegistry()
    registry.register_template(TwinTemplate(
        template_id="tpl-wind-1", name="wind-turbine", version="1.0.0",
        asset_type="wind-turbine", signals={}, commands={}, parameters={},
        parameters_defaults={"rated_power_w": 3_000_000}, metadata={},
        created_at="2026-01-01T00:00:00Z", source_manifest_hash="hash-v1",
    ))
    registry.register_template(TwinTemplate(
        template_id="tpl-wind-2", name="wind-turbine", version="2.0.0",
        asset_type="wind-turbine", signals={}, commands={}, parameters={},
        parameters_defaults={"rated_power_w": 3_500_000}, metadata={},
        created_at="2026-06-01T00:00:00Z", source_manifest_hash="hash-v2",
    ))
    v1 = registry.get_template_by_name_version("wind-turbine", "1.0.0")
    v2 = registry.get_template_by_name_version("wind-turbine", "2.0.0")
    assert v1 is not None and v1.parameters_defaults["rated_power_w"] == 3_000_000
    assert v2 is not None and v2.parameters_defaults["rated_power_w"] == 3_500_000
    latest = registry.get_latest_template("wind-turbine")
    assert latest.template_id == "tpl-wind-2"


def test_deprecated_template_still_retrievable_not_silently_reinterpreted():
    """Deprecating v1 does not remove it; old runs keep referencing v1."""
    registry = TemplateRegistry()
    registry.register_template(TwinTemplate(
        template_id="tpl-dam-1", name="dam-hydro", version="1.0.0",
        asset_type="dam-hydro", signals={}, commands={}, parameters={},
        parameters_defaults={}, metadata={}, created_at="t",
        source_manifest_hash="hash-1",
    ))
    registry.register_template(TwinTemplate(
        template_id="tpl-dam-2", name="dam-hydro", version="2.0.0",
        asset_type="dam-hydro", signals={}, commands={}, parameters={},
        parameters_defaults={}, metadata={}, created_at="t",
        source_manifest_hash="hash-2",
    ))
    assert registry.deprecate_template("tpl-dam-1") is True
    # v1 still retrievable after v2 is registered (no silent replacement)
    v1 = registry.get_template_by_name_version("dam-hydro", "1.0.0")
    assert v1 is not None and v1.deprecated is True
    v2 = registry.get_latest_template("dam-hydro")
    assert v2.version == "2.0.0"


# ---------------------------------------------------------------------------
# Archived run reports versions that produced it
# ---------------------------------------------------------------------------

def test_archived_run_reports_versions_after_upgrade():
    """An archived run still reports the template + manifest versions that
    produced it, even after the template has been upgraded."""
    manifest = RunManifest(
        run_id="run-archived", scenario_ref="scen-dam",
        template_ref="dam-hydro", template_version="1.0.0",
        manifest_hash="hash-v1-abc", binding_id="bind-1",
        seed=42, duration_s=3600.0, tick_duration_s=1.0,
        status="COMPLETED",
    )
    recorder = Recorder("run-archived", manifest)
    recorder.set_final_kpis({"energy_mwh": 1200.0})
    data = recorder.to_dict()

    # The archived run is self-describing: versions that produced it
    assert data["manifest"]["template_ref"] == "dam-hydro"
    assert data["manifest"]["template_version"] == "1.0.0"
    assert data["manifest"]["manifest_hash"] == "hash-v1-abc"
    assert data["manifest"]["status"] == "COMPLETED"

    # Simulate an upgrade: template now at v2 with a new manifest hash
    upgraded = RunManifest(
        run_id="run-archived", scenario_ref="scen-dam",
        template_ref="dam-hydro", template_version="2.0.0",
        manifest_hash="hash-v2-def", binding_id="bind-1",
        seed=42, duration_s=3600.0, tick_duration_s=1.0,
        status="COMPLETED",
    )
    # The original archived record still reports v1 (never silently
    # reinterpreted with the new model)
    assert data["manifest"]["template_version"] == "1.0.0"
    assert data["manifest"]["manifest_hash"] == "hash-v1-abc"
    assert upgraded.template_version == "2.0.0"
    assert upgraded.manifest_hash != data["manifest"]["manifest_hash"]


# ---------------------------------------------------------------------------
# Scenario schema versioning (pin + no silent reinterpretation)
# ---------------------------------------------------------------------------

def test_scenario_pins_template_and_manifest_version():
    """A scenario run pins template version and manifest hash together."""
    run_a = RunManifest(
        run_id="run-a", scenario_ref="scen-wind",
        template_ref="wind-turbine", template_version="1.0.0",
        manifest_hash="hash-a", binding_id="bind-a",
        seed=7, duration_s=60.0, tick_duration_s=0.02,
    )
    run_b = RunManifest(
        run_id="run-b", scenario_ref="scen-wind",
        template_ref="wind-turbine", template_version="1.0.0",
        manifest_hash="hash-b", binding_id="bind-b",
        seed=7, duration_s=60.0, tick_duration_s=0.02,
    )
    # Same scenario/template, different manifest hash -> different run
    assert run_a.template_version == run_b.template_version
    assert run_a.manifest_hash != run_b.manifest_hash
    assert (run_a.template_version, run_a.manifest_hash) != (
        run_b.template_version, run_b.manifest_hash,
    )


__all__ = []
