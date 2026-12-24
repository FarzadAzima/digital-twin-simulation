"""Tests for SIM-37: Calculated properties, KPIs and derived alarms."""

from digital_twin.twin.kpi import KPIService, KPIFormula, KPIType


def test_kpi_instantaneous_computation():
    svc = KPIService()
    svc.register_formula(KPIFormula(
        kpi_id="power.instant",
        name="Instantaneous Power",
        kpi_type=KPIType.INSTANTANEOUS,
        signal_ids=["turbine_power"],
        formula="turbine_power",
        unit="kW",
    ))
    svc.feed_input("turbine_power", tick=10, sim_time_ns=100_000_000, value=2500.0)
    result = svc.compute("power.instant", tick=10, sim_time_ns=100_000_000,
                         input_qualities={"turbine_power": "GOOD"})
    assert result.value == 2500.0
    assert result.quality == "GOOD"
    assert result.formula_version == "1.0.0"


def test_kpi_stale_on_bad_input_quality():
    svc = KPIService()
    svc.register_formula(KPIFormula(
        kpi_id="level.alert",
        name="Level Alert",
        kpi_type=KPIType.INSTANTANEOUS,
        signal_ids=["dam_level"],
        formula="dam_level",
        unit="m",
    ))
    svc.feed_input("dam_level", tick=10, sim_time_ns=100_000_000, value=410.0)
    result = svc.compute("level.alert", tick=10, sim_time_ns=100_000_000,
                         input_qualities={"dam_level": "STALE"})
    assert result.quality == "STALE"
    assert result.value == 410.0  # still computed but quality degraded


def test_kpi_insufficient_data_when_missing_input():
    svc = KPIService()
    svc.register_formula(KPIFormula(
        kpi_id="energy.total",
        name="Total Energy",
        kpi_type=KPIType.CUMULATIVE,
        signal_ids=["turbine_energy"],
        formula="turbine_energy",
        unit="kWh",
    ))
    # No input fed
    result = svc.compute("energy.total", tick=10, sim_time_ns=100_000_000,
                         input_qualities={})
    assert result.value is None
    assert result.quality == "INSUFFICIENT_DATA"


def test_kpi_history_retained():
    svc = KPIService()
    svc.register_formula(KPIFormula(
        kpi_id="power.instant",
        name="Power",
        kpi_type=KPIType.INSTANTANEOUS,
        signal_ids=["turbine_power"],
        formula="turbine_power",
        unit="kW",
    ))
    for i, v in enumerate([100.0, 200.0, 300.0], start=1):
        svc.feed_input("turbine_power", tick=i, sim_time_ns=i * 10_000_000, value=v)
        svc.compute("power.instant", tick=i, sim_time_ns=i * 10_000_000,
                    input_qualities={"turbine_power": "GOOD"})
    history = svc.history("power.instant")
    assert len(history) == 3
    assert history[-1].value == 300.0


def test_kpi_compound_formula():
    svc = KPIService()
    svc.register_formula(KPIFormula(
        kpi_id="net_power",
        name="Net Power",
        kpi_type=KPIType.INSTANTANEOUS,
        signal_ids=["gen_power", "aux_power"],
        formula="gen_power - aux_power",
        unit="kW",
    ))
    svc.feed_input("gen_power", tick=1, sim_time_ns=10_000_000, value=1000.0)
    svc.feed_input("aux_power", tick=1, sim_time_ns=10_000_000, value=50.0)
    result = svc.compute("net_power", tick=1, sim_time_ns=10_000_000,
                         input_qualities={"gen_power": "GOOD", "aux_power": "GOOD"})
    assert result.value == 950.0
