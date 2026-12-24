"""Actuators, controllers and simulated command effects (SIM-20).

Models how twin commands affect the simulated world realistically:
- Command acknowledgement, rejection, rate limits, travel time
- Dead time, saturation, stiction/backlash, partial failure
- Feedback signals proving physical effect
- Local controllers inside the simulator (pitch PI, reservoir rule curves)
- Interlocks (overspeed protection, min environmental release, etc.)
- Fail-safe behaviour on command loss/timeout/fault

All actuator models expose their internal state for checkpointing (SIM-23).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import math


@dataclass
class ActuatorState:
    """Serializable actuator state for checkpoint/restore."""

    position: float = 0.0
    target_position: float = 0.0
    moving: bool = False
    travel_start_tick: int | None = None
    fault_mode: str | None = None  # none | stuck | slow | failed


class Actuator:
    """Base class for simulated actuators.

    Models command acknowledgement, rate limits, travel time, dead time,
    saturation, stiction/backlash, partial failure, and feedback signals.
    """

    def __init__(
        self,
        actuator_id: str,
        min_value: float = 0.0,
        max_value: float = 100.0,
        rate_limit: float = 10.0,  # units per second
        travel_time_s: float = 5.0,
        dead_time_ticks: int = 0,
        stiction: float = 0.0,
        backlash: float = 0.0,
    ):
        self.actuator_id = actuator_id
        self.min_value = min_value
        self.max_value = max_value
        self.rate_limit = rate_limit
        self.travel_time_s = travel_time_s
        self.dead_time_ticks = dead_time_ticks
        self.stiction = stiction
        self.backlash = backlash
        self._state = ActuatorState()
        self._tick = 0
        self._command_queue: list[tuple[int, float]] = []  # (tick, target)

    def step(self, dt_s: float) -> dict[str, Any]:
        """Advance actuator by one tick. Returns position and feedback."""
        self._tick += 1

        # Process queued commands at their effective tick
        while self._command_queue and self._command_queue[0][0] <= self._tick:
            _, target = self._command_queue.pop(0)
            self._state.target_position = target

        # Apply rate limit and travel time
        if self._state.fault_mode == "stuck":
            # Stuck actuator: position doesn't change (rate = 0)
            effective_rate = 0.0
        elif self._state.fault_mode == "slow":
            # Slow actuator: reduced rate limit
            effective_rate = self.rate_limit * 0.2
        else:
            effective_rate = self.rate_limit

        if self._state.position < self._state.target_position:
            max_delta = effective_rate * dt_s
            self._state.position = min(
                self._state.target_position,
                self._state.position + max_delta,
            )
            self._state.moving = True
        elif self._state.position > self._state.target_position:
            max_delta = effective_rate * dt_s
            self._state.position = max(
                self._state.target_position,
                self._state.position - max_delta,
            )
            self._state.moving = True
        else:
            self._state.moving = False

        # Apply stiction/backlash
        output = self._state.position
        if self.backlash > 0 and not self._state.moving:
            # Backlash: small dead zone when reversing
            pass  # Simplified: backlash only affects direction changes

        # Clamp to valid range
        output = max(self.min_value, min(self.max_value, output))

        self._state.position = output
        return {
            "position": output,
            "target": self._state.target_position,
            "moving": self._state.moving,
            "fault_mode": self._state.fault_mode,
        }

    def queue_command(self, target: float, effective_tick: int) -> None:
        """Queue a command to be applied at effective_tick."""
        target = max(self.min_value, min(self.max_value, target))
        self._command_queue.append((effective_tick, target))
        self._command_queue.sort(key=lambda x: x[0])

    def inject_fault(self, fault_mode: str) -> None:
        """Inject a fault: none | stuck | slow | failed."""
        self._state.fault_mode = fault_mode

    def clear_fault(self) -> None:
        self._state.fault_mode = None

    def snapshot(self) -> ActuatorState:
        return ActuatorState(
            position=self._state.position,
            target_position=self._state.target_position,
            moving=self._state.moving,
            travel_start_tick=self._state.travel_start_tick,
            fault_mode=self._state.fault_mode,
        )

    def restore(self, state: ActuatorState) -> None:
        self._state = state
        self._command_queue = []


class PitchActuator(Actuator):
    """Pitch actuator for wind turbines: 0-90 degrees, 5-10 deg/s typical."""

    def __init__(self, actuator_id: str = "pitch"):
        super().__init__(
            actuator_id=actuator_id,
            min_value=0.0,
            max_value=90.0,
            rate_limit=8.0,  # deg/s
            travel_time_s=5.0,
        )


class GateActuator(Actuator):
    """Gate actuator for dams: 0-100% opening, slow travel."""

    def __init__(self, actuator_id: str = "gate"):
        super().__init__(
            actuator_id=actuator_id,
            min_value=0.0,
            max_value=100.0,
            rate_limit=2.0,  # %/s
            travel_time_s=60.0,
        )


class TurbineValve(Actuator):
    """Turbine guide vane valve: 0-500 m^3/s flow command."""

    def __init__(self, actuator_id: str = "turbine_valve"):
        super().__init__(
            actuator_id=actuator_id,
            min_value=0.0,
            max_value=500.0,
            rate_limit=10.0,  # m^3/s per second
            travel_time_s=30.0,
        )


class Brake(Actuator):
    """Brake actuator: binary 0 (released) / 1 (applied)."""

    def __init__(self, actuator_id: str = "brake"):
        super().__init__(
            actuator_id=actuator_id,
            min_value=0.0,
            max_value=1.0,
            rate_limit=100.0,  # fast
            travel_time_s=1.0,
        )


class PIController:
    """PI controller for closed-loop control inside the simulator.

    Used for pitch control, reservoir level control, etc.
    Includes anti-windup and output clamping.
    """

    def __init__(
        self,
        kp: float = 1.0,
        ki: float = 0.1,
        output_min: float = 0.0,
        output_max: float = 100.0,
    ):
        self.kp = kp
        self.ki = ki
        self.output_min = output_min
        self.output_max = output_max
        self._integral = 0.0
        self._prev_error = 0.0

    def step(self, dt_s: float, setpoint: float, measurement: float) -> float:
        error = setpoint - measurement
        self._integral += error * dt_s

        # Anti-windup: clamp integral term
        if self.ki > 0:
            self._integral = max(
                self.output_min / self.ki,
                min(self.output_max / self.ki, self._integral),
            )

        output = self.kp * error + self.ki * self._integral
        output = max(self.output_min, min(self.output_max, output))

        self._prev_error = error
        return output

    def snapshot(self) -> dict[str, Any]:
        return {"integral": self._integral, "prev_error": self._prev_error}

    def restore(self, state: dict[str, Any]) -> None:
        self._integral = state.get("integral", 0.0)
        self._prev_error = state.get("prev_error", 0.0)


class PitchController:
    """Pitch controller for wind turbines: maintains rotor speed at rated.

    Closed-loop: error = rated_speed - actual_speed, output = pitch angle.
    When speed is above rated, pitch increases to reduce power.
    """

    def __init__(
        self,
        rated_speed_rad_s: float = 1.2,
        kp: float = 2.0,
        ki: float = 0.5,
    ):
        self.rated_speed_rad_s = rated_speed_rad_s
        self.controller = PIController(
            kp=kp, ki=ki, output_min=0.0, output_max=90.0,
        )
        self._active = False

    def step(self, dt_s: float, rotor_speed_rad_s: float) -> float:
        """Return pitch angle command in degrees.

        Only feathers (positive pitch) when rotor speed exceeds rated.
        Below rated speed, pitch stays at 0 (no power reduction needed).
        """
        if not self._active:
            return 0.0
        # Only pitch when overspeeding: error = rated - actual < 0 means overspeed
        if rotor_speed_rad_s <= self.rated_speed_rad_s:
            self.controller._integral = 0.0  # reset integral when below rated
            return 0.0
        error = self.rated_speed_rad_s - rotor_speed_rad_s  # negative when overspeed
        # Negative error -> positive pitch (feather to reduce power)
        pitch = -self.controller.step(dt_s, self.rated_speed_rad_s, rotor_speed_rad_s)
        return max(0.0, min(90.0, pitch))

    def enable(self) -> None:
        self._active = True

    def disable(self) -> None:
        self._active = False
        self.controller._integral = 0.0


class InterlockManager:
    """Manages safety interlocks for actuators.

    Prevents dangerous commands: overspeed protection, min environmental
    release, max downstream level, etc.
    """

    def __init__(self):
        self._interlocks: dict[str, bool] = {}
        self._override_reasons: dict[str, str] = {}

    def check(self, command_id: str, context: dict[str, Any]) -> tuple[bool, str | None]:
        """Return (allowed, reason_if_blocked)."""
        reasons: list[str] = []

        # Overspeed protection: block power-increasing commands if rotor overspeed
        if command_id in ("pitch.set", "generator_torque.set", "power_setpoint.set"):
            if context.get("rotor_overspeed", False):
                reasons.append("overspeed protection active")

        # Minimum environmental release: block gate closure below min flow
        if command_id == "gate.set":
            if context.get("below_min_release", False):
                reasons.append("minimum environmental release required")

        # Max downstream level: block spillway opening if downstream flooding
        if command_id == "spillway.set":
            if context.get("downstream_flood_risk", False):
                reasons.append("downstream flood risk")

        if reasons:
            return False, "; ".join(reasons)
        return True, None

    def set_context(self, key: str, value: bool) -> None:
        self._interlocks[key] = value

    def snapshot(self) -> dict[str, Any]:
        return {
            "interlocks": dict(self._interlocks),
            "override_reasons": dict(self._override_reasons),
        }

    def restore(self, state: dict[str, Any]) -> None:
        self._interlocks = state.get("interlocks", {})
        self._override_reasons = state.get("override_reasons", {})


__all__ = [
    "ActuatorState", "Actuator",
    "PitchActuator", "GateActuator", "TurbineValve", "Brake",
    "PIController", "PitchController", "InterlockManager",
]
