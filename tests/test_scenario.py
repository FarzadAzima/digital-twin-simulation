"""Tests for SIM-39: Declarative scenario format."""

from digital_twin.scenario.format import Scenario, DisturbanceProfile


def test_scenario_valid():
    s = Scenario(
        scenario_id="scen-1",
        template_ref="wind-turbine",
        template_version="1.0.0",
        duration_s=3600.0,
        tick_duration_s=0.01,
        seed=42,
    )
    errors = s.validate()
    assert errors == []


def test_scenario_rejects_credential_parameter():
    s = Scenario(
        scenario_id="scen-2",
        template_ref="wind-turbine",
        template_version="1.0.0",
        duration_s=3600.0,
        tick_duration_s=0.01,
        seed=42,
        parameters={"db_password": "secret123"},
    )
    errors = s.validate()
    assert any("credential" in e for e in errors)


def test_scenario_rejects_absolute_path():
    s = Scenario(
        scenario_id="scen-3",
        template_ref="wind-turbine",
        template_version="1.0.0",
        duration_s=3600.0,
        tick_duration_s=0.01,
        seed=42,
        parameters={"model_path": "/usr/local/model.bin"},
    )
    errors = s.validate()
    assert any("absolute path" in e for e in errors)


def test_scenario_rejects_invalid_duration():
    s = Scenario(
        scenario_id="scen-4",
        template_ref="wind-turbine",
        template_version="1.0.0",
        duration_s=0.0,
        tick_duration_s=0.01,
        seed=42,
    )
    errors = s.validate()
    assert any("duration_s" in e for e in errors)


def test_scenario_round_trip():
    s = Scenario(
        scenario_id="scen-5",
        template_ref="dam-hydro",
        template_version="2.0.0",
        duration_s=7200.0,
        tick_duration_s=1.0,
        seed=99,
        fidelity_class="L2",
        parameters={"gate_opening": 0.5},
    )
    d = s.to_dict()
    s2 = Scenario.from_dict(d)
    assert s2.scenario_id == s.scenario_id
    assert s2.fidelity_class == "L2"
    assert s2.parameters == {"gate_opening": 0.5}
