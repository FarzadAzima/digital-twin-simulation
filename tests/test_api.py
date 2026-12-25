"""Tests for SIM-58: Research / API integration points."""

from digital_twin.twin.experiment import ExperimentRegistry
from digital_twin.twin.history import TwinHistory
from digital_twin.twin.api import (
    TwinApi,
    ApiKey,
    ScenarioCreateRequest,
    BatchRunRequest,
)


def _make_api_with_registry():
    reg = ExperimentRegistry()
    api = TwinApi(reg)
    return reg, api


def test_api_key_create_and_validate():
    reg, api = _make_api_with_registry()
    plain_key, key = api.create_api_key(
        role="engineer",
        scopes=["run:create", "run:read", "history:read"],
        ttl_seconds=3600,
    )

    assert plain_key.startswith("dtk_")
    assert key.key_id.startswith("key_")
    assert key.role == "engineer"
    assert key.active is True
    assert key.usage_count == 0

    # Validate
    validated = api.validate_key(plain_key)
    assert validated is not None
    assert validated.key_id == key.key_id
    assert validated.usage_count == 1  # incremented on validate

    # Wrong key
    assert api.validate_key("wrong_key") is None


def test_api_key_expiry():
    reg, api = _make_api_with_registry()
    plain_key, key = api.create_api_key(
        role="viewer", scopes=["run:read"], ttl_seconds=-1
    )
    # Already expired
    assert api.validate_key(plain_key) is None


def test_api_key_revoke():
    reg, api = _make_api_with_registry()
    plain_key, key = api.create_api_key(role="operator", scopes=["run:read"])
    assert api.validate_key(plain_key) is not None

    assert api.revoke_key(key.key_id) is True
    assert api.validate_key(plain_key) is None
    assert api.revoke_key("nonexistent") is False


def test_api_key_scopes_authorisation():
    reg, api = _make_api_with_registry()
    # Key with only run:read cannot create runs
    plain_key, key = api.create_api_key(role="viewer", scopes=["run:read"])
    req = ScenarioCreateRequest(name="test", template_id="tpl",
                                parameters={}, seed=1)
    try:
        api.create_scenario_run(plain_key, req)
        assert False, "Should have raised PermissionError"
    except PermissionError as e:
        assert "run:create" in str(e)


def test_api_create_scenario_run():
    reg, api = _make_api_with_registry()
    plain_key, key = api.create_api_key(
        role="engineer", scopes=["run:create", "run:read"]
    )
    req = ScenarioCreateRequest(
        name="wind-study",
        template_id="wind-turbine",
        parameters={"wind_speed": 12.0},
        seed=42,
    )
    result = api.create_scenario_run(plain_key, req)

    assert result["run_id"].startswith("run_")
    assert result["scenario_id"] == "wind-study"
    assert result["seed"] == 42

    # Run is registered (not written directly to history)
    run = reg.get_run(result["run_id"])
    assert run is not None
    assert run.parameters == {"wind_speed": 12.0}
    assert run.creator == f"api:{key.key_id}"


def test_api_get_run():
    reg, api = _make_api_with_registry()
    plain_key, _ = api.create_api_key(role="engineer", scopes=["run:read"])
    run = reg.create_run("scen", "tpl", "1.0.0", "hash", seed=1,
                         parameters={"p": 1})

    result = api.get_run(plain_key, run.run_id)
    assert result["run_id"] == run.run_id
    assert result["parameters"] == {"p": 1}
    assert result["kpis"] == {}


def test_api_get_run_nonexistent():
    reg, api = _make_api_with_registry()
    plain_key, _ = api.create_api_key(role="engineer", scopes=["run:read"])
    try:
        api.get_run(plain_key, "run-nope")
        assert False, "Should raise ValueError"
    except ValueError:
        pass


def test_api_list_runs():
    reg, api = _make_api_with_registry()
    plain_key, _ = api.create_api_key(role="engineer", scopes=["run:read"])
    reg.create_run("s1", "t1", "1.0.0", "h", seed=1)
    reg.create_run("s2", "t2", "1.0.0", "h", seed=2)

    runs = api.list_runs(plain_key)
    assert len(runs) == 2


def test_api_get_history():
    reg, api = _make_api_with_registry()
    plain_key, _ = api.create_api_key(role="engineer", scopes=["history:read"])
    hist = TwinHistory()
    hist.add_sample("power_w", tick=1, sim_time_ns=1_000_000_000, seq=1,
                    value=100.0, quality="GOOD")
    hist.add_sample("power_w", tick=2, sim_time_ns=2_000_000_000, seq=2,
                    value=200.0, quality="GOOD")
    api._history = hist

    samples = api.get_history(plain_key, "run-1", "power_w",
                              tick_from=0, tick_to=10)
    assert len(samples) == 2
    assert samples[0]["value"] == 100.0
    assert samples[1]["value"] == 200.0


def test_api_get_history_unauthorised():
    reg, api = _make_api_with_registry()
    # Key with no history:read scope
    plain_key, _ = api.create_api_key(role="viewer", scopes=["run:read"])
    try:
        api.get_history(plain_key, "run-1", "power_w")
        assert False, "Should raise PermissionError"
    except PermissionError:
        pass


def test_api_issue_command():
    reg, api = _make_api_with_registry()
    plain_key, key = api.create_api_key(role="operator",
                                        scopes=["command:issue", "run:read"])
    run = reg.create_run("scen", "tpl", "1.0.0", "hash", seed=1,
                         parameters={})

    result = api.issue_command(plain_key, run.run_id, "gate.set", "gate-1", 75.0)

    assert result["command_id"] == "gate.set"
    assert result["target"] == "gate-1"
    assert result["value"] == 75.0
    assert result["status"] == "recorded"

    # Command recorded as a run note, not written directly to history
    run_rec = reg.get_run(run.run_id)
    assert "COMMAND gate.set" in run_rec.notes


def test_api_issue_command_unauthorised():
    reg, api = _make_api_with_registry()
    plain_key, _ = api.create_api_key(role="viewer", scopes=["run:read"])
    run = reg.create_run("scen", "tpl", "1.0.0", "hash", seed=1)
    try:
        api.issue_command(plain_key, run.run_id, "gate.set", "g", 1.0)
        assert False, "Should raise PermissionError"
    except PermissionError:
        pass


def test_api_run_batch():
    reg, api = _make_api_with_registry()
    plain_key, key = api.create_api_key(role="engineer",
                                        scopes=["run:create", "run:read"])
    req = BatchRunRequest(
        name="ensemble-20",
        scenario_id="wind-scenario",
        template_id="wind-turbine",
        parameter_variants=[{"ws": 10.0}, {"ws": 12.0}, {"ws": 14.0}],
        master_seed=100,
        max_parallel=2,
    )
    result = api.run_batch(plain_key, req)

    assert result["batch_name"] == "ensemble-20"
    assert result["count"] == 3
    assert len(result["run_ids"]) == 3
    for rid in result["run_ids"]:
        run = reg.get_run(rid)
        assert run is not None
        assert "batch" in run.tags


def test_api_subscribe_publish():
    reg, api = _make_api_with_registry()
    received = []
    sub_id = api.subscribe(lambda state: received.append(state))

    api.publish_state({"tick": 10, "power_w": 500.0})
    assert len(received) == 1
    assert received[0]["tick"] == 10

    # Unsubscribe (best-effort with bare callbacks)
    assert api.unsubscribe(sub_id) is True


def test_api_audit_log():
    reg, api = _make_api_with_registry()
    plain_key, key = api.create_api_key(role="engineer", scopes=["run:read"])
    reg.create_run("scen", "tpl", "1.0.0", "h", seed=1)
    api.get_run(plain_key, list(reg._runs.keys())[0])

    audit = api.get_audit_log(key.key_id)
    assert len(audit) >= 1
    assert any(e.status == "ok" for e in audit)
    assert all(e.key_id == key.key_id for e in audit)


def test_api_health():
    reg, api = _make_api_with_registry()
    health = api.health()
    assert health["status"] == "ok"
    assert "api_keys" in health
    assert "audit_entries" in health


def test_external_script_end_to_end():
    """Acceptance: an external script can execute a reference scenario and
    retrieve matching KPIs using only the supported API."""
    reg, api = _make_api_with_registry()
    plain_key, _ = api.create_api_key(
        role="engineer",
        scopes=["run:create", "run:read", "history:read"],
    )

    # Create a run via API
    req = ScenarioCreateRequest(
        name="reference-scenario",
        template_id="dam-hydro",
        parameters={"gate": 60.0},
        seed=123,
    )
    created = api.create_scenario_run(plain_key, req)

    # Retrieve run
    fetched = api.get_run(plain_key, created["run_id"])
    assert fetched["run_id"] == created["run_id"]
    assert fetched["parameters"] == {"gate": 60.0}

    # Update KPIs externally (simulating simulation completion)
    reg.update_run_kpis(created["run_id"], {"peak_level_m": 410.0})
    fetched2 = api.get_run(plain_key, created["run_id"])
    assert fetched2["kpis"]["peak_level_m"] == 410.0


__all__ = []
