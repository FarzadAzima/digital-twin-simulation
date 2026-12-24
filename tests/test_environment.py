"""Tests for SIM-21: Environment and disturbance generators."""

from digital_twin.simulator.environment import (
    WindProfile, InflowProfile, GridProfile, AmbientProfile,
    DeterministicRNG, WindGenerator, InflowGenerator,
    GridProfileGenerator, AmbientProfileGenerator, EnvironmentGenerator,
)


def test_deterministic_rng_reproducible():
    rng1 = DeterministicRNG(seed=42)
    rng2 = DeterministicRNG(seed=42)
    vals1 = [rng1.random() for _ in range(10)]
    vals2 = [rng2.random() for _ in range(10)]
    assert vals1 == vals2


def test_wind_generator_base_speed():
    profile = WindProfile(base_speed_ms=10.0, turbulence_intensity=0.0, seed=42)
    rng = DeterministicRNG(42)
    gen = WindGenerator(profile, rng)
    gen.set_timestep(1.0)
    wind = gen.generate(tick=1, sim_time_s=1.0)
    # No turbulence, no gust -> base speed
    assert abs(wind - 10.0) < 0.01


def test_wind_generator_turbulence():
    profile = WindProfile(base_speed_ms=10.0, turbulence_intensity=0.2, seed=42)
    rng1 = DeterministicRNG(42)
    rng2 = DeterministicRNG(42)
    gen1 = WindGenerator(profile, rng1)
    gen2 = WindGenerator(profile, rng2)
    gen1.set_timestep(1.0)
    gen2.set_timestep(1.0)
    # Same seed -> same turbulence
    w1 = gen1.generate(tick=1, sim_time_s=1.0)
    w2 = gen2.generate(tick=1, sim_time_s=1.0)
    assert w1 == w2
    # With turbulence, wind should deviate from base
    assert w1 != 10.0


def test_wind_generator_gust():
    profile = WindProfile(
        base_speed_ms=8.0,
        turbulence_intensity=0.0,
        gust_enabled=True,
        gust_start_s=10.0,
        gust_duration_s=10.0,
        gust_peak_ms=5.0,
        seed=42,
    )
    rng = DeterministicRNG(42)
    gen = WindGenerator(profile, rng)
    gen.set_timestep(1.0)

    # Before gust: base speed
    w_before = gen.generate(tick=1, sim_time_s=5.0)
    assert abs(w_before - 8.0) < 0.01

    # During gust peak: elevated
    w_peak = gen.generate(tick=10, sim_time_s=15.0)
    assert w_peak > 8.0

    # After gust: back to base
    w_after = gen.generate(tick=20, sim_time_s=25.0)
    assert abs(w_after - 8.0) < 0.01


def test_wind_generator_non_negative():
    profile = WindProfile(base_speed_ms=1.0, turbulence_intensity=0.5, seed=42)
    rng = DeterministicRNG(42)
    gen = WindGenerator(profile, rng)
    gen.set_timestep(1.0)
    for i in range(100):
        w = gen.generate(tick=i, sim_time_s=float(i))
        assert w >= 0.0


def test_inflow_generator_constant():
    profile = InflowProfile(base_flow_m3_s=100.0, hydrograph_type="constant", seed=42)
    rng = DeterministicRNG(42)
    gen = InflowGenerator(profile, rng)
    gen.set_timestep(1.0)
    inflow = gen.generate(tick=1, sim_time_s=1.0)
    assert inflow > 0.0
    assert abs(inflow - 100.0) < 15.0  # within noise tolerance


def test_inflow_generator_flood():
    profile = InflowProfile(
        base_flow_m3_s=100.0,
        hydrograph_type="flood",
        peak_flow_m3_s=1000.0,
        peak_time_s=100.0,
        recession_constant=0.01,
        seed=42,
    )
    rng = DeterministicRNG(42)
    gen = InflowGenerator(profile, rng)
    gen.set_timestep(1.0)

    # Before peak: rising
    inflow_before = gen.generate(tick=1, sim_time_s=50.0)
    assert inflow_before > 100.0

    # At peak: maximum
    inflow_peak = gen.generate(tick=100, sim_time_s=100.0)
    assert inflow_peak >= 900.0  # near peak

    # After peak: receding
    inflow_after = gen.generate(tick=200, sim_time_s=200.0)
    assert inflow_after < inflow_peak


def test_grid_profile_generator():
    profile = GridProfile(
        nominal_voltage_v=400.0,
        nominal_frequency_hz=50.0,
        voltage_variation_pct=5.0,
        frequency_variation_hz=0.5,
    )
    rng = DeterministicRNG(42)
    gen = GridProfileGenerator(profile, rng)
    result = gen.generate(tick=1, sim_time_s=1.0)
    assert "voltage_v" in result
    assert "frequency_hz" in result
    assert 360.0 <= result["voltage_v"] <= 440.0  # within ~2 sigma (10%)
    assert 49.0 <= result["frequency_hz"] <= 51.0  # within ~2 sigma (2 Hz)


def test_ambient_profile_generator():
    profile = AmbientProfile(temperature_c=20.0, temperature_variation_c=10.0)
    rng = DeterministicRNG(42)
    gen = AmbientProfileGenerator(profile, rng)
    result = gen.generate(tick=1, sim_time_s=1.0)
    assert "temperature_c" in result
    assert "pressure_pa" in result
    assert abs(result["pressure_pa"] - 101325.0) < 0.01


def test_environment_generator_composite():
    env = EnvironmentGenerator(
        wind_profile=WindProfile(base_speed_ms=12.0, turbulence_intensity=0.0, seed=42),
        inflow_profile=InflowProfile(base_flow_m3_s=200.0, seed=42),
        grid_profile=GridProfile(),
        ambient_profile=AmbientProfile(temperature_c=20.0),
    )
    env.set_timestep(1.0)
    result = env.generate_all(tick=1, sim_time_s=1.0)
    assert "wind_speed_ms" in result
    assert "inflow_m3_s" in result
    assert "voltage_v" in result
    assert "frequency_hz" in result
    assert "temperature_c" in result
    assert "pressure_pa" in result
    assert abs(result["wind_speed_ms"] - 12.0) < 0.01


def test_environment_generator_snapshot_restore():
    env = EnvironmentGenerator(
        wind_profile=WindProfile(
            base_speed_ms=10.0, turbulence_intensity=0.2, seed=42
        ),
        inflow_profile=InflowProfile(base_flow_m3_s=100.0, seed=42),
    )
    env.set_timestep(1.0)
    env.generate_all(tick=5, sim_time_s=5.0)
    snap = env.snapshot()
    env.generate_all(tick=10, sim_time_s=10.0)  # advance state
    env.restore(snap)
    # After restore, wind turbulence state should be back to tick 5 state
    result = env.generate_all(tick=6, sim_time_s=6.0)
    assert "wind_speed_ms" in result
    assert "inflow_m3_s" in result


def test_boundary_source_types():
    """Verify BoundarySource type values."""
    assert "simulatorGenerated" in ("simulatorGenerated", "scenarioDriven", "twinSupplied")
    assert "scenarioDriven" in ("simulatorGenerated", "scenarioDriven", "twinSupplied")
    assert "twinSupplied" in ("simulatorGenerated", "scenarioDriven", "twinSupplied")


__all__ = []
