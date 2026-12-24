"""Sensor/measurement layer (SIM-19).

Converts hidden simulated truth into realistic observed telemetry. Each sensor
models: bias, gain error, noise, drift, first-order lag, transport delay,
quantisation, dropout/stuck/spike behaviour, saturation, and quality flags.

Engineering/debug views may expose true values; operator views must use
observed values by default (SIM-10 classification).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import math


@dataclass
class SensorModel:
    """Parameters for a single sensor channel."""

    measured_variable: str       # true variable being measured
    sample_period_s: float       # sampling period
    range_min: float
    range_max: float
    resolution: float            # quantisation step
    bias: float = 0.0            # constant offset
    gain_error: float = 0.0      # fractional gain error (e.g. 0.02 = +2%)
    noise_sigma: float = 0.0     # std dev of white noise
    noise_spectrum: str = "white"  # white | coloured
    drift_rate: float = 0.0      # drift per second
    lag_tau_s: float = 0.0       # first-order sensor lag
    transport_delay_s: float = 0.0  # pure delay
    dropout_probability: float = 0.0
    spike_probability: float = 0.0
    stuck_probability: float = 0.0
    saturation_min: float | None = None
    saturation_max: float | None = None
    effective_bandwidth_hz: float | None = None  # for anti-alias guidance


@dataclass
class SensorState:
    """Running state of a sensor model."""

    lag_state: float = 0.0
    drift_accum: float = 0.0
    last_value: float | None = None
    last_tick: int | None = None
    stuck_value: float | None = None
    stuck_until_tick: int | None = None
    dropout_until_tick: int | None = None


class Sensor:
    """A single sensor channel that wraps a true value and produces observed
    telemetry with realistic imperfections."""

    def __init__(self, signal_id: str, model: SensorModel, rng: Any):
        self.signal_id = signal_id
        self.model = model
        self.rng = rng  # random generator with gauss/uniform methods
        self.state = SensorState()
        self._tick = 0

    def sample(
        self,
        true_value: float,
        tick: int,
        sim_time_s: float,
    ) -> tuple[float, str]:
        """Return (observed_value, quality_flag)."""

        self._tick = tick
        model = self.model
        dt = model.sample_period_s

        # ---- stuck fault ----
        if (
            self.state.stuck_value is not None
            and self.state.stuck_until_tick is not None
            and tick <= self.state.stuck_until_tick
        ):
            return self.state.stuck_value, "STUCK"

        # ---- dropout ----
        if (
            self.state.dropout_until_tick is not None
            and tick <= self.state.dropout_until_tick
        ):
            return float("nan"), "DROPPED_OUT"

        # ---- randomly enter stuck / dropout ----
        if self.rng.random() < model.stuck_probability:
            self.state.stuck_value = true_value
            self.state.stuck_until_tick = tick + max(1, int(1.0 / dt))
            return self.state.stuck_value, "STUCK"

        if self.rng.random() < model.dropout_probability:
            self.state.dropout_until_tick = tick + max(1, int(0.5 / dt))
            return float("nan"), "DROPPED_OUT"

        # ---- sensor lag (first-order) ----
        if model.lag_tau_s > 0 and dt > 0:
            alpha = dt / (model.lag_tau_s + dt)
            self.state.lag_state += alpha * (true_value - self.state.lag_state)
            filtered = self.state.lag_state
        else:
            filtered = true_value

        # ---- drift ----
        if model.drift_rate != 0 and dt > 0:
            self.state.drift_accum += model.drift_rate * dt
            filtered += self.state.drift_accum

        # ---- bias + gain error ----
        observed = filtered * (1.0 + model.gain_error) + model.bias

        # ---- noise ----
        if model.noise_sigma > 0:
            observed += self.rng.gauss(0.0, model.noise_sigma)

        # ---- quantisation ----
        if model.resolution and model.resolution > 0:
            observed = round(observed / model.resolution) * model.resolution

        # ---- range check / saturation ----
        quality = "GOOD"
        if observed < model.range_min or observed > model.range_max:
            quality = "OUT_OF_RANGE"
        if model.saturation_min is not None and observed < model.saturation_min:
            observed = model.saturation_min
            quality = "SATURATED_LOW"
        if model.saturation_max is not None and observed > model.saturation_max:
            observed = model.saturation_max
            quality = "SATURATED_HIGH"

        self.state.last_value = observed
        self.state.last_tick = tick
        return observed, quality


class SensorSuite:
    """Manages multiple sensors for a simulated asset."""

    def __init__(self, rng: Any):
        self.rng = rng
        self._sensors: dict[str, Sensor] = {}

    def add_sensor(self, signal_id: str, model: SensorModel) -> None:
        self._sensors[signal_id] = Sensor(signal_id, model, self.rng)

    def sample_all(
        self,
        true_values: dict[str, float],
        tick: int,
        sim_time_s: float,
    ) -> dict[str, tuple[float, str]]:
        results: dict[str, tuple[float, str]] = {}
        for signal_id, sensor in self._sensors.items():
            true_val = true_values.get(signal_id)
            if true_val is None:
                results[signal_id] = (float("nan"), "NO_DATA")
            else:
                results[signal_id] = sensor.sample(true_val, tick, sim_time_s)
        return results

    def snapshot(self) -> dict[str, Any]:
        return {
            sid: {
                "lag_state": s.state.lag_state,
                "drift_accum": s.state.drift_accum,
                "last_value": s.state.last_value,
                "last_tick": s.state.last_tick,
                "stuck_value": s.state.stuck_value,
                "stuck_until_tick": s.state.stuck_until_tick,
                "dropout_until_tick": s.state.dropout_until_tick,
            }
            for sid, s in self._sensors.items()
        }

    def restore(self, snap: dict[str, Any]) -> None:
        for sid, sdata in snap.items():
            sensor = self._sensors.get(sid)
            if sensor:
                sensor.state.lag_state = sdata.get("lag_state", 0.0)
                sensor.state.drift_accum = sdata.get("drift_accum", 0.0)
                sensor.state.last_value = sdata.get("last_value")
                sensor.state.last_tick = sdata.get("last_tick")
                sensor.state.stuck_value = sdata.get("stuck_value")
                sensor.state.stuck_until_tick = sdata.get("stuck_until_tick")
                sensor.state.dropout_until_tick = sdata.get("dropout_until_tick")


__all__ = [
    "SensorModel", "SensorState", "Sensor", "SensorSuite",
]
