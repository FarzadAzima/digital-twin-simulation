"""Tests for SIM-40: Scenario catalogue and builder."""

from digital_twin.twin.registry import TwinTemplate, TemplateRegistry
from digital_twin.scenario.format import Scenario
from digital_twin.scenario.catalogue import (
    ScenarioCatalogue,
    ScenarioBuilder,
    ScenarioPreset,
    ScenarioValidationResult,
)


def test_scenario_catalogue_register_and_get():
    catalogue = ScenarioCatalogue()
    preset = ScenarioPreset(
        preset_id="preset-1",
        name="normal-wind",
        description="Normal wind operation",
        asset_type="wind-turbine",
        template_id="tpl-wind",
        parameters={"wind_speed_ms": 8.0},
        initial_conditions={},
        disturbances=[],
        faults=[],
        created_at="2024-01-01T00:00:00Z",
        tags=["normal", "wind"],
    )
    catalogue.register_preset(preset)
    retrieved = catalogue.get_preset("preset-1")
    assert retrieved is not None
    assert retrieved.name == "normal-wind"
    assert retrieved.asset_type == "wind-turbine"


def test_scenario_catalogue_get_by_name():
    catalogue = ScenarioCatalogue()
    preset = ScenarioPreset(
        preset_id="preset-1",
        name="normal-wind",
        description="Normal wind",
        asset_type="wind-turbine",
        template_id="tpl-wind",
        parameters={},
        initial_conditions={},
        disturbances=[],
        faults=[],
        created_at="2024-01-01T00:00:00Z",
        tags=[],
    )
    catalogue.register_preset(preset)
    retrieved = catalogue.get_preset_by_name("normal-wind")
    assert retrieved is not None
    assert retrieved.preset_id == "preset-1"


def test_scenario_catalogue_list_filtered():
    catalogue = ScenarioCatalogue()
    p1 = ScenarioPreset(
        preset_id="p1", name="p1", description="d", asset_type="wind-turbine",
        template_id="tpl-wind", parameters={}, initial_conditions={},
        disturbances=[], faults=[], created_at="t", tags=[]
    )
    p2 = ScenarioPreset(
        preset_id="p2", name="p2", description="d", asset_type="dam-hydro",
        template_id="tpl-dam", parameters={}, initial_conditions={},
        disturbances=[], faults=[], created_at="t", tags=[]
    )
    catalogue.register_preset(p1)
    catalogue.register_preset(p2)

    wind_presets = catalogue.list_presets(asset_type="wind-turbine")
    assert len(wind_presets) == 1
    assert wind_presets[0].name == "p1"

    all_presets = catalogue.list_presets()
    assert len(all_presets) == 2


def test_scenario_catalogue_approve():
    catalogue = ScenarioCatalogue()
    preset = ScenarioPreset(
        preset_id="p1", name="p1", description="d", asset_type="wind-turbine",
        template_id="tpl-wind", parameters={}, initial_conditions={},
        disturbances=[], faults=[], created_at="t", tags=[]
    )
    catalogue.register_preset(preset)
    assert catalogue.approve_preset("p1") is True
    assert catalogue.get_preset("p1").is_approved is True
    assert catalogue.approve_preset("nonexistent") is False


def test_scenario_builder_create():
    template_reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-wind",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={"rated_power_w": 3000000.0},
        parameters_defaults={"rated_power_w": 3000000.0},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    template_reg.register_template(template)

    catalogue = ScenarioCatalogue()
    builder = ScenarioBuilder(template_reg, catalogue)

    scenario = builder.create_scenario("tpl-wind", name="my-scenario")
    assert scenario["scenario_id"] is not None
    assert scenario["name"] == "my-scenario"
    assert scenario["template_id"] == "tpl-wind"
    assert scenario["template_version"] == "1.0.0"
    assert scenario["parameters"]["rated_power_w"] == 3000000.0


def test_scenario_builder_with_overrides():
    template_reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-wind",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={"rated_power_w": 3000000.0},
        parameters_defaults={"rated_power_w": 3000000.0},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    template_reg.register_template(template)

    catalogue = ScenarioCatalogue()
    builder = ScenarioBuilder(template_reg, catalogue)

    scenario = builder.create_scenario(
        "tpl-wind",
        name="custom",
        overrides={"rated_power_w": 5000000.0, "duration_s": 7200.0},
    )
    assert scenario["parameters"]["rated_power_w"] == 5000000.0
    assert scenario["duration_s"] == 7200.0


def test_scenario_builder_validate_valid():
    template_reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-wind",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={"rated_power_w": 3000000.0},
        parameters_defaults={"rated_power_w": 3000000.0},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    template_reg.register_template(template)

    catalogue = ScenarioCatalogue()
    builder = ScenarioBuilder(template_reg, catalogue)

    scenario = builder.create_scenario("tpl-wind", name="valid")
    result = builder.validate_scenario(scenario)
    assert result.valid is True
    assert len(result.errors) == 0


def test_scenario_builder_validate_invalid():
    template_reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-wind",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={"rated_power_w": 3000000.0},
        parameters_defaults={"rated_power_w": 3000000.0},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    template_reg.register_template(template)

    catalogue = ScenarioCatalogue()
    builder = ScenarioBuilder(template_reg, catalogue)

    scenario = builder.create_scenario("tpl-wind", name="invalid")
    scenario["duration_s"] = -1.0
    result = builder.validate_scenario(scenario)
    assert result.valid is False
    assert any("duration_s" in e for e in result.errors)


def test_scenario_builder_duplicate():
    template_reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-wind",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={"rated_power_w": 3000000.0},
        parameters_defaults={"rated_power_w": 3000000.0},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    template_reg.register_template(template)

    catalogue = ScenarioCatalogue()
    builder = ScenarioBuilder(template_reg, catalogue)

    scenario = builder.create_scenario("tpl-wind", name="original")
    duplicate = builder.duplicate_scenario(scenario, new_name="copy")
    assert duplicate["name"] == "copy"
    assert scenario["scenario_id"] != duplicate["scenario_id"]
    assert duplicate["template_id"] == scenario["template_id"]


def test_scenario_builder_save_preset():
    template_reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-wind",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={"rated_power_w": 3000000.0},
        parameters_defaults={"rated_power_w": 3000000.0},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    template_reg.register_template(template)

    catalogue = ScenarioCatalogue()
    builder = ScenarioBuilder(template_reg, catalogue)

    scenario = builder.create_scenario("tpl-wind", name="preset-scenario")
    preset = builder.save_preset(
        scenario, name="my-preset", description="A preset",
        asset_type="wind-turbine", tags=["test"]
    )
    assert preset.preset_id is not None
    assert preset.name == "my-preset"
    assert preset.description == "A preset"
    assert preset.asset_type == "wind-turbine"

    retrieved = catalogue.get_preset(preset.preset_id)
    assert retrieved is not None
    assert retrieved.name == "my-preset"


__all__ = []
