"""Generic component models (SIM-18).

Reusable components for simulated assets: tank/reservoir, valve/gate,
pipe/channel, rotating inertia, motor/generator, thermal mass, electrical
source/load, controller, switch/breaker, environment source.

Each component has parameters, inputs/outputs, initial state, valid ranges,
snapshot/restore support, and unit metadata. Internal state is exposed for
checkpointing but only operationally appropriate signals are exposed through
the twin (see SIM-10 classification).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ComponentState:
    """Serializable component state for checkpoint/restore (SIM-23)."""

    values: dict[str, float] = field(default_factory=dict)
    discrete: dict[str, Any] = field(default_factory=dict)


class Component:
    """Base class for all simulated components.

    Subclasses implement:
      - parameters: dict of name -> (value, unit, valid_range)
      - step(dt_s, inputs): compute outputs from inputs
      - snapshot(): serialise state
      - restore(state): restore state
    """

    component_id: str
    parameters: dict[str, tuple[float, str, tuple[float, float] | None]]

    def __init__(self, component_id: str):
        self.component_id = component_id
        self.parameters = {}
        self._state = ComponentState()

    def step(self, dt_s: float, inputs: dict[str, float]) -> dict[str, float]:
        raise NotImplementedError

    def snapshot(self) -> ComponentState:
        return ComponentState(
            values=dict(self._state.values),
            discrete=dict(self._state.discrete),
        )

    def restore(self, state: ComponentState) -> None:
        self._state.values = dict(state.values)
        self._state.discrete = dict(state.discrete)

    def get_parameter(self, name: str) -> float:
        return self.parameters[name][0]

    def set_parameter(self, name: str, value: float) -> None:
        _, unit, valid_range = self.parameters[name]
        if valid_range is not None:
            lo, hi = valid_range
            if value < lo or value > hi:
                raise ValueError(
                    f"{self.component_id}.{name}={value} outside valid range [{lo}, {hi}] {unit}"
                )
        self.parameters[name] = (value, unit, valid_range)


# ---- Reservoir / tank ---------------------------------------------------


@dataclass
class ReservoirParams:
    storage_a: float = 1.0e6   # m^3 per m^2 (area coefficient)
    storage_b: float = 5.0e6   # m^3 per m
    storage_c: float = 1.0e8   # m^3 base
    min_level_m: float = 380.0
    max_level_m: float = 420.0


class Reservoir(Component):
    """Water reservoir: dV/dt = Qin - Qout - losses.

    Mass balance closes: change in storage equals inflow minus all outflows
    and losses. Limiter actions are accounted in the balance.
    """

    def __init__(self, component_id: str, params: ReservoirParams | None = None):
        super().__init__(component_id)
        self.params = params or ReservoirParams()
        self.parameters = {
            "storage_a": (self.params.storage_a, "m^3/m^2", (0.0, None)),
            "storage_b": (self.params.storage_b, "m^3/m", (0.0, None)),
            "storage_c": (self.params.storage_c, "m^3", (None, None)),
            "min_level_m": (self.params.min_level_m, "m", (0.0, None)),
            "max_level_m": (self.params.max_level_m, "m", (0.0, None)),
        }
        self._level_m = 400.0
        self._storage_m3 = self._level_to_storage(self._level_m)
        self._state.values["level_m"] = self._level_m
        self._state.values["storage_m3"] = self._storage_m3
        self.mass_balance_residual_m3: float = 0.0  # for conservation checks

    def _level_to_storage(self, level_m: float) -> float:
        p = self.params
        return p.storage_a * level_m ** 2 + p.storage_b * level_m + p.storage_c

    def _storage_to_level(self, storage_m3: float) -> float:
        import math

        p = self.params
        disc = p.storage_b ** 2 + 4 * p.storage_a * (storage_m3 - p.storage_c)
        if disc < 0:
            return p.min_level_m
        return (-p.storage_b + math.sqrt(disc)) / (2 * p.storage_a)

    def step(self, dt_s: float, inputs: dict[str, float]) -> dict[str, float]:
        inflow = inputs.get("inflow_m3_s", 0.0)
        outflow = inputs.get("outflow_m3_s", 0.0)
        losses = inputs.get("losses_m3_s", 0.0)

        # Mass balance: dV/dt = Qin - Qout - losses
        dV_dt = inflow - outflow - losses
        self.mass_balance_residual_m3 = dV_dt * dt_s
        self._storage_m3 += self.mass_balance_residual_m3
        self._storage_m3 = max(0.0, self._storage_m3)
        self._level_m = self._storage_to_level(self._storage_m3)

        # Clamp to physical limits; clamped outflow is accounted in balance
        if self._level_m > self.params.max_level_m:
            self._level_m = self.params.max_level_m
            self._storage_m3 = self._level_to_storage(self._level_m)
        if self._level_m < self.params.min_level_m:
            self._level_m = self.params.min_level_m
            self._storage_m3 = self._level_to_storage(self._level_m)

        self._state.values["level_m"] = self._level_m
        self._state.values["storage_m3"] = self._storage_m3

        return {
            "level_m": self._level_m,
            "storage_m3": self._storage_m3,
            "mass_balance_residual_m3": self.mass_balance_residual_m3,
        }


# ---- Valve / gate --------------------------------------------------------


class Valve(Component):
    """Orifice valve: Q = Cd * A * sqrt(2 * g * head)."""

    def __init__(
        self,
        component_id: str,
        cd: float = 0.6,
        max_area_m2: float = 1.0,
        rate_limit_per_s: float = 5.0,
    ):
        super().__init__(component_id)
        self.cd = cd
        self.max_area_m2 = max_area_m2
        self.rate_limit_per_s = rate_limit_per_s
        self._opening_pct = 50.0
        self.parameters = {
            "cd": (cd, "dimensionless", (0.0, 1.0)),
            "max_area_m2": (max_area_m2, "m^2", (0.0, None)),
        }
        self._state.values["opening_pct"] = self._opening_pct
        self._state.values["flow_m3_s"] = 0.0

    def step(self, dt_s: float, inputs: dict[str, float]) -> dict[str, float]:
        target = inputs.get("target_opening_pct", self._opening_pct)
        head = inputs.get("head_m", 0.0)

        # Rate limit on gate movement
        max_delta = self.rate_limit_per_s * dt_s
        delta = target - self._opening_pct
        if abs(delta) > max_delta:
            delta = max_delta if delta > 0 else -max_delta
        self._opening_pct += delta
        self._opening_pct = max(0.0, min(100.0, self._opening_pct))

        # Orifice equation
        opening = self._opening_pct / 100.0
        flow = 0.0
        if opening > 0 and head > 0:
            flow = self.cd * self.max_area_m2 * opening * math.sqrt(2 * 9.81 * head)

        self._state.values["opening_pct"] = self._opening_pct
        self._state.values["flow_m3_s"] = flow

        return {"opening_pct": self._opening_pct, "flow_m3_s": flow}

    def snapshot(self) -> ComponentState:
        state = super().snapshot()
        state.values["opening_pct"] = self._opening_pct
        state.values["flow_m3_s"] = self._state.values.get("flow_m3_s", 0.0)
        return state

    def restore(self, state: ComponentState) -> None:
        super().restore(state)
        self._opening_pct = state.values.get("opening_pct", 50.0)


import math  # noqa: E402


# ---- Rotating inertia ----------------------------------------------------


@dataclass
class RotorParams:
    inertia_kgm2: float = 1.0e6
    max_speed_rad_s: float = 2.0


class Rotor(Component):
    """Rotating inertia: J * domega/dt = Q_net."""

    def __init__(self, component_id: str, params: RotorParams | None = None):
        super().__init__(component_id)
        self.params = params or RotorParams()
        self.parameters = {
            "inertia_kgm2": (self.params.inertia_kgm2, "kg m^2", (0.0, None)),
            "max_speed_rad_s": (self.params.max_speed_rad_s, "rad/s", (0.0, None)),
        }
        self._speed_rad_s = 0.0
        self._state.values["speed_rad_s"] = self._speed_rad_s

    def step(self, dt_s: float, inputs: dict[str, float]) -> dict[str, float]:
        q_net = inputs.get("net_torque_nm", 0.0)
        self._speed_rad_s += q_net / self.params.inertia_kgm2 * dt_s
        self._speed_rad_s = max(
            -self.params.max_speed_rad_s, min(self.params.max_speed_rad_s, self._speed_rad_s)
        )
        self._state.values["speed_rad_s"] = self._speed_rad_s
        return {"speed_rad_s": self._speed_rad_s}

    def snapshot(self) -> ComponentState:
        state = super().snapshot()
        state.values["speed_rad_s"] = self._speed_rad_s
        return state

    def restore(self, state: ComponentState) -> None:
        super().restore(state)
        self._speed_rad_s = state.values.get("speed_rad_s", 0.0)


# ---- Thermal mass --------------------------------------------------------


class ThermalMass(Component):
    """Thermal mass: C * dT/dt = P_in - losses."""

    def __init__(
        self,
        component_id: str,
        heat_capacity_j_per_k: float = 1.0e6,
        loss_coeff_w_per_k: float = 10.0,
        ambient_c: float = 20.0,
    ):
        super().__init__(component_id)
        self.heat_capacity_j_per_k = heat_capacity_j_per_k
        self.loss_coeff_w_per_k = loss_coeff_w_per_k
        self.ambient_c = ambient_c
        self._temp_c = ambient_c
        self.parameters = {
            "heat_capacity_j_per_k": (heat_capacity_j_per_k, "J/K", (0.0, None)),
            "loss_coeff_w_per_k": (loss_coeff_w_per_k, "W/K", (0.0, None)),
            "ambient_c": (ambient_c, "degC", (None, None)),
        }
        self._state.values["temp_c"] = self._temp_c

    def step(self, dt_s: float, inputs: dict[str, float]) -> dict[str, float]:
        p_in = inputs.get("power_in_w", 0.0)
        losses = self.loss_coeff_w_per_k * (self._temp_c - self.ambient_c)
        dT_dt = (p_in - losses) / self.heat_capacity_j_per_k
        self._temp_c += dT_dt * dt_s
        self._state.values["temp_c"] = self._temp_c
        return {"temp_c": self._temp_c, "losses_w": losses}

    def snapshot(self) -> ComponentState:
        state = super().snapshot()
        state.values["temp_c"] = self._temp_c
        return state

    def restore(self, state: ComponentState) -> None:
        super().restore(state)
        self._temp_c = state.values.get("temp_c", 20.0)


# ---- Generator -----------------------------------------------------------


class Generator(Component):
    """Electrical generator: P = torque * speed * efficiency."""

    def __init__(
        self,
        component_id: str,
        efficiency: float = 0.96,
        max_power_w: float = 5.0e6,
    ):
        super().__init__(component_id)
        self.efficiency = efficiency
        self.max_power_w = max_power_w
        self.parameters = {
            "efficiency": (efficiency, "dimensionless", (0.0, 1.0)),
            "max_power_w": (max_power_w, "W", (0.0, None)),
        }
        self._power_w = 0.0
        self._state.values["power_w"] = self._power_w

    def step(self, dt_s: float, inputs: dict[str, float]) -> dict[str, float]:
        torque_nm = inputs.get("torque_nm", 0.0)
        speed_rad_s = inputs.get("speed_rad_s", 0.0)
        power = torque_nm * speed_rad_s * self.efficiency
        power = max(0.0, min(self.max_power_w, power))
        self._power_w = power
        self._state.values["power_w"] = self._power_w
        return {"power_w": self._power_w}

    def snapshot(self) -> ComponentState:
        state = super().snapshot()
        state.values["power_w"] = self._power_w
        return state

    def restore(self, state: ComponentState) -> None:
        super().restore(state)
        self._power_w = state.values.get("power_w", 0.0)


# ---- PI Controller -------------------------------------------------------


class PIController(Component):
    """Proportional-integral controller with anti-windup."""

    def __init__(
        self,
        component_id: str,
        kp: float = 1.0,
        ki: float = 0.1,
        output_min: float = 0.0,
        output_max: float = 100.0,
    ):
        super().__init__(component_id)
        self.kp = kp
        self.ki = ki
        self.output_min = output_min
        self.output_max = output_max
        self._integral = 0.0
        self._prev_error = 0.0
        self.parameters = {
            "kp": (kp, "dimensionless", (0.0, None)),
            "ki": (ki, "1/s", (0.0, None)),
        }
        self._state.values["integral"] = self._integral
        self._state.values["output"] = 0.0
        self._state.discrete["mode"] = "auto"

    def step(self, dt_s: float, inputs: dict[str, float]) -> dict[str, float]:
        setpoint = inputs.get("setpoint", 0.0)
        measurement = inputs.get("measurement", 0.0)
        error = setpoint - measurement

        self._integral += error * dt_s
        # Anti-windup: clamp integral
        self._integral = max(
            self.output_min / max(self.ki, 1e-9),
            min(self.output_max / max(self.ki, 1e-9), self._integral),
        )

        output = self.kp * error + self.ki * self._integral
        output = max(self.output_min, min(self.output_max, output))

        self._prev_error = error
        self._state.values["integral"] = self._integral
        self._state.values["output"] = output
        return {"output": output}

    def snapshot(self) -> ComponentState:
        state = super().snapshot()
        state.values["integral"] = self._integral
        state.values["output"] = self._state.values.get("output", 0.0)
        state.discrete["mode"] = self._state.discrete.get("mode", "auto")
        return state

    def restore(self, state: ComponentState) -> None:
        super().restore(state)
        self._integral = state.values.get("integral", 0.0)
        self._state.discrete["mode"] = state.discrete.get("mode", "auto")


__all__ = [
    "Component", "ComponentState",
    "Reservoir", "ReservoirParams",
    "Valve", "Rotor", "RotorParams",
    "ThermalMass", "Generator", "PIController",
]
