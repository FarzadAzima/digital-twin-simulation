"""Tests for SIM-19: Sensor/measurement layer."""

import math
from digital_twin.simulator.sensors import SensorModel, Sensor, SensorSuite


class DeterministicRNG:
    """Deterministic RNG for reproducible tests."""

    def __init__(self, seed=42):
        self.seed = seed
        self._state = seed

    def random(self):
        self._state = (self._state * 1103515245 + 12345) & 0x7fffffff
        return self._state / 0x7fffffff

    def gauss(self, mu, sigma):
        # Simple deterministic approximation
        r = self.random()
        return mu + sigma * (r - 0.5) * 2.0


def test_sensor_accurate_when_no_noise():
    model = SensorModel(
        measured_variable="temperature",
        sample_period_s=1.0,
        range_min=0.0,
        range_max=100.0,
        resolution=0.1,
        bias=0.0,
        gain_error=0.0,
        noise_sigma=0.0,
        drift_rate=0.0,
        lag_tau_s=0.0,
        transport_delay_s=0.0,
    )
    rng = DeterministicRNG()
    sensor = Sensor("temp1", model, rng)
    value, quality = sensor.sample(25.0, tick=1, sim_time_s=1.0)
    assert abs(value - 25.0) < 0.01
    assert quality == "GOOD"


def test_sensor_bias_and_gain():
    model = SensorModel(
        measured_variable="temperature",
        sample_period_s=1.0,
        range_min=0.0,
        range_max=100.0,
        resolution=0.01,
        bias=2.0,
        gain_error=0.1,  # +10%
        noise_sigma=0.0,
        drift_rate=0.0,
        lag_tau_s=0.0,
        transport_delay_s=0.0,
    )
    rng = DeterministicRNG()
    sensor = Sensor("temp1", model, rng)
    value, _ = sensor.sample(100.0, tick=1, sim_time_s=1.0)
    # 100 * 1.1 + 2 = 112
    assert abs(value - 112.0) < 0.01


def test_sensor_out_of_range():
    model = SensorModel(
        measured_variable="level",
        sample_period_s=1.0,
        range_min=0.0,
        range_max=10.0,
        resolution=0.01,
        bias=0.0,
        gain_error=0.0,
        noise_sigma=0.0,
        drift_rate=0.0,
        lag_tau_s=0.0,
        transport_delay_s=0.0,
    )
    rng = DeterministicRNG()
    sensor = Sensor("level1", model, rng)
    value, quality = sensor.sample(15.0, tick=1, sim_time_s=1.0)
    assert quality == "OUT_OF_RANGE"


def test_sensor_saturation():
    model = SensorModel(
        measured_variable="level",
        sample_period_s=1.0,
        range_min=0.0,
        range_max=10.0,
        resolution=0.01,
        bias=0.0,
        gain_error=0.0,
        noise_sigma=0.0,
        drift_rate=0.0,
        lag_tau_s=0.0,
        transport_delay_s=0.0,
        saturation_min=0.0,
        saturation_max=10.0,
    )
    rng = DeterministicRNG()
    sensor = Sensor("level1", model, rng)
    value, quality = sensor.sample(15.0, tick=1, sim_time_s=1.0)
    assert value == 10.0
    assert quality == "SATURATED_HIGH"


def test_sensor_quantisation():
    model = SensorModel(
        measured_variable="level",
        sample_period_s=1.0,
        range_min=0.0,
        range_max=100.0,
        resolution=1.0,  # quantise to whole numbers
        bias=0.0,
        gain_error=0.0,
        noise_sigma=0.0,
        drift_rate=0.0,
        lag_tau_s=0.0,
        transport_delay_s=0.0,
    )
    rng = DeterministicRNG()
    sensor = Sensor("level1", model, rng)
    value, _ = sensor.sample(25.7, tick=1, sim_time_s=1.0)
    assert value == 26.0  # round(25.7/1)*1 = 26


def test_sensor_lag():
    model = SensorModel(
        measured_variable="temp",
        sample_period_s=0.1,
        range_min=0.0,
        range_max=100.0,
        resolution=0.01,
        bias=0.0,
        gain_error=0.0,
        noise_sigma=0.0,
        drift_rate=0.0,
        lag_tau_s=1.0,  # 1 second lag
        transport_delay_s=0.0,
    )
    rng = DeterministicRNG()
    sensor = Sensor("temp1", model, rng)
    # Step input from 0 to 100
    v1, _ = sensor.sample(0.0, tick=1, sim_time_s=0.1)
    assert v1 == 0.0
    v2, _ = sensor.sample(100.0, tick=2, sim_time_s=0.2)
    # With tau=1, dt=0.1: alpha = 0.1/1.1 = 0.0909
    # state = 0 + 0.0909*(100-0) = 9.09
    assert abs(v2 - 9.09) < 0.1


def test_sensor_suite():
    suite = SensorSuite(DeterministicRNG())
    suite.add_sensor("s1", SensorModel(
        measured_variable="temp",
        sample_period_s=1.0,
        range_min=0.0,
        range_max=100.0,
        resolution=0.1,
    ))
    suite.add_sensor("s2", SensorModel(
        measured_variable="pressure",
        sample_period_s=1.0,
        range_min=0.0,
        range_max=10.0,
        resolution=0.01,
    ))
    results = suite.sample_all({"s1": 25.0, "s2": 5.0}, tick=1, sim_time_s=1.0)
    assert "s1" in results
    assert "s2" in results
    assert abs(results["s1"][0] - 25.0) < 0.01
    assert abs(results["s2"][0] - 5.0) < 0.01
    assert results["s1"][1] == "GOOD"
    assert results["s2"][1] == "GOOD"


def test_sensor_no_data():
    suite = SensorSuite(DeterministicRNG())
    suite.add_sensor("s1", SensorModel(
        measured_variable="temp",
        sample_period_s=1.0,
        range_min=0.0,
        range_max=100.0,
        resolution=0.1,
    ))
    # Don't provide true value for s1
    results = suite.sample_all({}, tick=1, sim_time_s=1.0)
    assert results["s1"][1] == "NO_DATA"


def test_sensor_snapshot_restore():
    suite = SensorSuite(DeterministicRNG())
    suite.add_sensor("s1", SensorModel(
        measured_variable="temp",
        sample_period_s=1.0,
        range_min=0.0,
        range_max=100.0,
        resolution=0.1,
        drift_rate=1.0,  # drift 1 unit per second
    ))
    suite.sample_all({"s1": 50.0}, tick=1, sim_time_s=1.0)
    snap = suite.snapshot()
    suite.sample_all({"s1": 50.0}, tick=2, sim_time_s=2.0)  # drift accumulates
    suite.restore(snap)
    # After restore, drift should be back to snapshot state
    results = suite.sample_all({"s1": 50.0}, tick=3, sim_time_s=3.0)
    assert results["s1"][1] == "GOOD"


__all__ = []
