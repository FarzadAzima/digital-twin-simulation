"""Environment and disturbance generators (SIM-21).

Supplies realistic time-varying boundary inputs to simulated assets:
- Deterministic profiles: step, ramp, sine, time-series import
- Stochastic processes: Kaimal/Mann turbulence, gusts, inflow hydrographs
- Ambient conditions: temperature, grid frequency/voltage
- Each generator is seedable and recordable for reproducibility

Boundary input ownership is declared per input: simulatorGenerated,
scenarioDriven, or twinSupplied.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal
import math


BoundarySource = Literal["simulatorGenerated", "scenarioDriven", "twinSupplied"]


@dataclass
class WindProfile:
    """Wind speed profile: base + turbulence + gusts."""

    base_speed_ms: float = 8.0
    turbulence_intensity: float = 0.15  # IEC TI class
    integral_scale_m: float = 340.0
    gust_enabled: bool = False
    gust_start_s: float = 0.0
    gust_duration_s: float = 0.0
    gust_peak_ms: float = 0.0
    seed: int = 42


@dataclass
class InflowProfile:
    """Reservoir inflow hydrograph."""

    base_flow_m3_s: float = 100.0
    hydrograph_type: str = "constant"  # constant | flood | drought | seasonal
    peak_flow_m3_s: float = 0.0
    peak_time_s: float = 0.0
    recession_constant: float = 0.1
    seed: int = 42


@dataclass
class GridProfile:
    """Grid voltage/frequency profile."""

    nominal_voltage_v: float = 400.0
    nominal_frequency_hz: float = 50.0
    voltage_variation_pct: float = 0.0
    frequency_variation_hz: float = 0.0


@dataclass
class AmbientProfile:
    """Ambient conditions: temperature, pressure, etc."""

    temperature_c: float = 15.0
    temperature_variation_c: float = 5.0
    pressure_pa: float = 101325.0


class DeterministicRNG:
    """Simple deterministic random number generator for reproducible simulations."""

    def __init__(self, seed: int = 42):
        self._state = seed & 0x7fffffff

    def random(self) -> float:
        """Return random float in [0, 1)."""
        self._state = (self._state * 1103515245 + 12345) & 0x7fffffff
        return self._state / 0x7fffffff

    def gauss(self, mu: float, sigma: float) -> float:
        """Box-Muller transform for normally distributed random numbers."""
        u1 = self.random()
        u2 = self.random()
        if u1 == 0:
            u1 = 1e-10
        z = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
        return mu + sigma * z

    def uniform(self, a: float, b: float) -> float:
        return a + (b - a) * self.random()


class WindGenerator:
    """Generates wind speed time series: base + Kaimal turbulence + gusts."""

    def __init__(self, profile: WindProfile, rng: DeterministicRNG | None = None):
        self.profile = profile
        self.rng = rng or DeterministicRNG(profile.seed)
        self._tick = 0
        self._dt_s = 0.0
        self._turbulence_state = 0.0  # first-order filter state

    def set_timestep(self, dt_s: float) -> None:
        self._dt_s = dt_s

    def generate(self, tick: int, sim_time_s: float) -> float:
        """Generate wind speed at given tick/sim time. Returns m/s."""
        self._tick = tick
        dt = self._dt_s

        # Base wind speed
        base = self.profile.base_speed_ms

        # Kaimal turbulence: first-order filtered white noise
        if self.profile.turbulence_intensity > 0 and dt > 0:
            sigma_u = self.profile.turbulence_intensity * base
            # First-order filter: d(state)/dt = (-state + noise) / integral_time
            integral_time = self.profile.integral_scale_m / max(base, 1.0)
            alpha = dt / (integral_time + dt)
            noise = self.rng.gauss(0.0, sigma_u)
            self._turbulence_state += alpha * (noise - self._turbulence_state)
            turbulence = self._turbulence_state
        else:
            turbulence = 0.0

        # Gust: deterministic ramp up and down
        gust = 0.0
        if self.profile.gust_enabled:
            gust_start = self.profile.gust_start_s
            gust_end = gust_start + self.profile.gust_duration_s
            if gust_start <= sim_time_s <= gust_end:
                # Ramp up then ramp down (triangular gust)
                progress = (sim_time_s - gust_start) / self.profile.gust_duration_s
                if progress < 0.5:
                    gust = self.profile.gust_peak_ms * (2 * progress)
                else:
                    gust = self.profile.gust_peak_ms * (2 * (1 - progress))

        wind_speed = base + turbulence + gust
        return max(0.0, wind_speed)

    def snapshot(self) -> dict[str, Any]:
        return {
            "tick": self._tick,
            "turbulence_state": self._turbulence_state,
        }

    def restore(self, state: dict[str, Any]) -> None:
        self._tick = state.get("tick", 0)
        self._turbulence_state = state.get("turbulence_state", 0.0)


class InflowGenerator:
    """Generates reservoir inflow: base + hydrograph + stochastic variation."""

    def __init__(self, profile: InflowProfile, rng: DeterministicRNG | None = None):
        self.profile = profile
        self.rng = rng or DeterministicRNG(profile.seed + 1000)
        self._tick = 0
        self._dt_s = 0.0

    def set_timestep(self, dt_s: float) -> None:
        self._dt_s = dt_s

    def generate(self, tick: int, sim_time_s: float) -> float:
        """Generate inflow at given tick/sim time. Returns m^3/s."""
        self._tick = tick
        base = self.profile.base_flow_m3_s
        dt = self._dt_s

        # Hydrograph component
        hydrograph = 0.0
        p = self.profile
        if p.hydrograph_type == "flood":
            # Rising limb then recession
            if sim_time_s < p.peak_time_s:
                # Rising: linear to peak
                hydrograph = (p.peak_flow_m3_s - base) * (sim_time_s / p.peak_time_s)
            else:
                # Recession: exponential decay from peak
                t_after_peak = sim_time_s - p.peak_time_s
                hydrograph = base + (p.peak_flow_m3_s - base) * math.exp(
                    -p.recession_constant * t_after_peak
                )
        elif p.hydrograph_type == "seasonal":
            # Sinusoidal seasonal variation
            period = 86400.0 * 30.0  # 30-day period
            hydrograph = base * (1.0 + 0.3 * math.sin(2 * math.pi * sim_time_s / period))
        else:
            # Constant
            hydrograph = base

        # Stochastic variation
        noise = 0.0
        if self.rng and dt > 0:
            noise = self.rng.gauss(0.0, base * 0.05)  # 5% noise

        inflow = max(0.0, hydrograph + noise)
        return inflow

    def snapshot(self) -> dict[str, Any]:
        return {"tick": self._tick}

    def restore(self, state: dict[str, Any]) -> None:
        self._tick = state.get("tick", 0)


class GridProfileGenerator:
    """Generates grid voltage and frequency variations."""

    def __init__(self, profile: GridProfile, rng: DeterministicRNG | None = None):
        self.profile = profile
        self.rng = rng or DeterministicRNG(seed=42)
        self._tick = 0

    def generate(self, tick: int, sim_time_s: float) -> dict[str, float]:
        """Generate grid conditions. Returns {voltage_v, frequency_hz}."""
        self._tick = tick
        voltage = self.profile.nominal_voltage_v
        frequency = self.profile.nominal_frequency_hz

        if self.profile.voltage_variation_pct > 0:
            noise = self.rng.gauss(0.0, self.profile.voltage_variation_pct / 100.0)
            voltage *= (1.0 + noise)

        if self.profile.frequency_variation_hz > 0:
            noise = self.rng.gauss(0.0, self.profile.frequency_variation_hz)
            frequency += noise

        return {"voltage_v": voltage, "frequency_hz": frequency}

    def snapshot(self) -> dict[str, Any]:
        return {"tick": self._tick}

    def restore(self, state: dict[str, Any]) -> None:
        self._tick = state.get("tick", 0)


class AmbientProfileGenerator:
    """Generates ambient conditions: temperature, pressure."""

    def __init__(self, profile: AmbientProfile, rng: DeterministicRNG | None = None):
        self.profile = profile
        self.rng = rng or DeterministicRNG(seed=42 + 2000)
        self._tick = 0

    def generate(self, tick: int, sim_time_s: float) -> dict[str, float]:
        """Generate ambient conditions. Returns {temperature_c, pressure_pa}."""
        self._tick = tick
        temp = self.profile.temperature_c

        if self.profile.temperature_variation_c > 0:
            # Daily temperature cycle (24-hour period)
            daily = self.profile.temperature_variation_c * math.sin(
                2 * math.pi * sim_time_s / 86400.0
            )
            noise = self.rng.gauss(0.0, 1.0)
            temp += daily + noise

        return {"temperature_c": temp, "pressure_pa": self.profile.pressure_pa}

    def snapshot(self) -> dict[str, Any]:
        return {"tick": self._tick}

    def restore(self, state: dict[str, Any]) -> None:
        self._tick = state.get("tick", 0)


class EnvironmentGenerator:
    """Composite environment generator: wind, inflow, grid, ambient.

    Owns all boundary inputs declared as simulatorGenerated in the manifest.
    """

    def __init__(
        self,
        wind_profile: WindProfile | None = None,
        inflow_profile: InflowProfile | None = None,
        grid_profile: GridProfile | None = None,
        ambient_profile: AmbientProfile | None = None,
    ):
        self.wind = WindGenerator(wind_profile) if wind_profile else None
        self.inflow = InflowGenerator(inflow_profile) if inflow_profile else None
        self.grid = GridProfileGenerator(grid_profile) if grid_profile else None
        self.ambient = AmbientProfileGenerator(ambient_profile) if ambient_profile else None
        self._dt_s = 0.0

    def set_timestep(self, dt_s: float) -> None:
        self._dt_s = dt_s
        if self.wind:
            self.wind.set_timestep(dt_s)
        if self.inflow:
            self.inflow.set_timestep(dt_s)

    def generate_all(self, tick: int, sim_time_s: float) -> dict[str, Any]:
        """Generate all environment inputs at given tick/sim time."""
        result: dict[str, Any] = {}
        if self.wind:
            result["wind_speed_ms"] = self.wind.generate(tick, sim_time_s)
        if self.inflow:
            result["inflow_m3_s"] = self.inflow.generate(tick, sim_time_s)
        if self.grid:
            result.update(self.grid.generate(tick, sim_time_s))
        if self.ambient:
            result.update(self.ambient.generate(tick, sim_time_s))
        return result

    def snapshot(self) -> dict[str, Any]:
        return {
            "wind": self.wind.snapshot() if self.wind else None,
            "inflow": self.inflow.snapshot() if self.inflow else None,
            "grid": self.grid.snapshot() if self.grid else None,
            "ambient": self.ambient.snapshot() if self.ambient else None,
        }

    def restore(self, state: dict[str, Any]) -> None:
        if self.wind and state.get("wind"):
            self.wind.restore(state["wind"])
        if self.inflow and state.get("inflow"):
            self.inflow.restore(state["inflow"])
        if self.grid and state.get("grid"):
            self.grid.restore(state["grid"])
        if self.ambient and state.get("ambient"):
            self.ambient.restore(state["ambient"])


__all__ = [
    "WindProfile", "InflowProfile", "GridProfile", "AmbientProfile",
    "DeterministicRNG", "WindGenerator", "InflowGenerator",
    "GridProfileGenerator", "AmbientProfileGenerator", "EnvironmentGenerator",
    "BoundarySource",
]
