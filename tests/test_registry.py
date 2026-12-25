"""Tests for SIM-31: Template and simulated-asset registry."""

from digital_twin.twin.registry import (
    TwinTemplate,
    SimulatedAsset,
    TemplateRegistry,
    SimulatedAssetRegistry,
)


def test_template_registry_register_and_get():
    reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-1",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={},
        parameters_defaults={},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    reg.register_template(template)
    retrieved = reg.get_template("tpl-1")
    assert retrieved is not None
    assert retrieved.template_id == "tpl-1"
    assert retrieved.name == "wind-turbine"
    assert retrieved.version == "1.0.0"


def test_template_latest_version():
    reg = TemplateRegistry()
    t1 = TwinTemplate(
        template_id="tpl-1",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={},
        parameters_defaults={},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    t2 = TwinTemplate(
        template_id="tpl-2",
        name="wind-turbine",
        version="2.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={},
        parameters_defaults={},
        metadata={},
        created_at="2024-01-02T00:00:00Z",
    )
    reg.register_template(t1)
    reg.register_template(t2)
    latest = reg.get_latest_template("wind-turbine")
    assert latest is not None
    assert latest.version == "2.0.0"


def test_template_deprecate():
    reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-1",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={},
        parameters_defaults={},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    reg.register_template(template)
    assert reg.deprecate_template("tpl-1") is True
    assert reg.get_template("tpl-1").deprecated is True
    assert reg.deprecate_template("nonexistent") is False


def test_asset_registry_create_and_get():
    template_reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-1",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={},
        parameters_defaults={"rated_power_w": 3000000.0},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    template_reg.register_template(template)

    reg = SimulatedAssetRegistry(template_reg)
    asset = reg.create_asset("tpl-1", name="turbine-01", parameters={"rated_power_w": 5000000.0})
    assert asset.instance_id is not None
    assert asset.name == "turbine-01"
    assert asset.template_id == "tpl-1"
    assert asset.template_version == "1.0.0"
    assert asset.status == "CREATED"
    assert asset.parameters["rated_power_w"] == 5000000.0

    retrieved = reg.get_asset(asset.instance_id)
    assert retrieved is not None
    assert retrieved.instance_id == asset.instance_id


def test_asset_registry_list_by_template():
    template_reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-1",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={},
        parameters_defaults={},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    template_reg.register_template(template)

    reg = SimulatedAssetRegistry(template_reg)
    reg.create_asset("tpl-1", name="turbine-01")
    reg.create_asset("tpl-1", name="turbine-02")

    assets = reg.list_assets("tpl-1")
    assert len(assets) == 2
    names = {a.name for a in assets}
    assert names == {"turbine-01", "turbine-02"}


def test_asset_status_update():
    template_reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-1",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={},
        parameters_defaults={},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    template_reg.register_template(template)

    reg = SimulatedAssetRegistry(template_reg)
    asset = reg.create_asset("tpl-1", name="turbine-01")
    assert reg.update_asset_status(asset.instance_id, "RUNNING") is True
    assert reg.get_asset(asset.instance_id).status == "RUNNING"
    assert reg.update_asset_status("nonexistent", "RUNNING") is False


def test_asset_delete():
    template_reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-1",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={},
        parameters_defaults={},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    template_reg.register_template(template)

    reg = SimulatedAssetRegistry(template_reg)
    asset = reg.create_asset("tpl-1", name="turbine-01")
    assert reg.delete_asset(asset.instance_id) is True
    assert reg.get_asset(asset.instance_id) is None
    assert reg.delete_asset(asset.instance_id) is False


def test_template_parameters_defaults_applied():
    template_reg = TemplateRegistry()
    template = TwinTemplate(
        template_id="tpl-1",
        name="wind-turbine",
        version="1.0.0",
        asset_type="wind-turbine",
        signals={},
        commands={},
        parameters={},
        parameters_defaults={"cut_in_wind_ms": 3.0, "rated_power_w": 3000000.0},
        metadata={},
        created_at="2024-01-01T00:00:00Z",
    )
    template_reg.register_template(template)

    reg = SimulatedAssetRegistry(template_reg)
    # No overrides - defaults should be used
    asset = reg.create_asset("tpl-1", name="turbine-01")
    assert asset.parameters["cut_in_wind_ms"] == 3.0
    assert asset.parameters["rated_power_w"] == 3000000.0

    # With override - override should win
    asset2 = reg.create_asset("tpl-1", name="turbine-02", parameters={"rated_power_w": 5000000.0})
    assert asset2.parameters["cut_in_wind_ms"] == 3.0
    assert asset2.parameters["rated_power_w"] == 5000000.0


__all__ = []
