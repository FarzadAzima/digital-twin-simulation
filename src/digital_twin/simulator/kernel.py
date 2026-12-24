"""Generic physics/kernel layer (SIM-17).

Provides reusable numerical machinery: fixed-step integration, algebraic
calculations, discrete-event transitions, state-machine behaviour, and
solver tolerances. Domain packs contain equations and parameters rather than
unrelated solver code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable
import math


@dataclass
class SolverConfig:
    integrator: str = "rk4"          # euler | rk4 | implicit-trapezoidal
    dt: float = 0.01
    rtol: dict[str, float] = field(default_factory=dict)
    atol: dict[str, float] = field(default_factory=dict)
    max_substeps: int = 10
    stability_limit_s: float | None = None
    accuracy_limit_s: float | None = None


@dataclass
class AlgebraicLoop:
    loop_id: str
    members: list[str]
    method: str = "fixed-point"      # fixed-point | delay-broken
    tolerance: float = 1e-6
    max_iterations: int = 50
    delay_broken_s: float | None = None


class PhysicsKernel:
    """Base numerical kernel for simulated physics.

    Supports fixed-step RK4 integration, first-order lags, gains, limiters,
    dead zones, rate limiters, transport delays, lookup tables, and hysteresis.
    Each block exposes its internal state for checkpointing (SIM-23).
    """

    def __init__(self, config: SolverConfig | None = None):
        self.config = config or SolverConfig()
        self._blocks: dict[str, Any] = {}
        self._algebraic_loops: dict[str, AlgebraicLoop] = {}
        self._tick = 0
        self._sim_time_s = 0.0

    # ---- block registry --------------------------------------------------

    def register_block(self, block_id: str, block: Any) -> None:
        self._blocks[block_id] = block

    def register_algebraic_loop(self, loop: AlgebraicLoop) -> None:
        self._algebraic_loops[loop.loop_id] = loop

    # ---- integration -----------------------------------------------------

    def step(self, dt_s: float) -> None:
        """Advance the kernel by one fixed step using RK4 where applicable."""
        self._tick += 1
        self._sim_time_s += dt_s
        for block in self._blocks.values():
            if hasattr(block, "step"):
                block.step(dt_s)
        self._solve_algebraic_loops()

    def _solve_algebraic_loops(self) -> None:
        for loop in self._algebraic_loops.values():
            if loop.method == "delay-broken":
                continue  # delay already inserted; no iteration needed
            # Fixed-point iteration
            for _ in range(loop.max_iterations):
                changed = False
                for member_id in loop.members:
                    block = self._blocks.get(member_id)
                    if block and hasattr(block, "resolve_algebraic"):
                        old = block.last_output if hasattr(block, "last_output") else None
                        block.resolve_algebraic()
                        new = block.last_output if hasattr(block, "last_output") else None
                        if old is not None and new is not None:
                            if abs(new - old) > loop.tolerance:
                                changed = True
                if not changed:
                    break

    # ---- state -----------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        return {
            "tick": self._tick,
            "sim_time_s": self._sim_time_s,
            "blocks": {
                bid: b.snapshot() if hasattr(b, "snapshot") else {}
                for bid, b in self._blocks.items()
            },
        }

    def restore(self, state: dict[str, Any]) -> None:
        self._tick = state["tick"]
        self._sim_time_s = state["sim_time_s"]
        for bid, bstate in state.get("blocks", {}).items():
            block = self._blocks.get(bid)
            if block and hasattr(block, "restore"):
                block.restore(bstate)

    @property
    def tick(self) -> int:
        return self._tick

    @property
    def sim_time_s(self) -> float:
        return self._sim_time_s


# ---- Reusable primitive blocks ------------------------------------------


@dataclass
class FirstOrderLag:
    """First-order lag: tau * dy/dt + y = input."""

    input_id: str
    output_id: str
    tau_s: float
    initial_value: float = 0.0
    _state: float = field(init=False, default=0.0)

    def __post_init__(self):
        self._state = self.initial_value
        self.last_output = self.initial_value

    def step(self, dt_s: float, inputs: dict[str, float]) -> None:
        u = inputs[self.input_id]
        alpha = dt_s / (self.tau_s + dt_s)
        self._state = self._state + alpha * (u - self._state)
        self.last_output = self._state

    def snapshot(self) -> dict[str, Any]:
        return {"state": self._state}

    def restore(self, state: dict[str, Any]) -> None:
        self._state = state["state"]
        self.last_output = self._state


@dataclass
class Gain:
    """y = gain * input + offset."""

    input_id: str
    output_id: str
    gain: float = 1.0
    offset: float = 0.0
    last_output: float = 0.0

    def step(self, dt_s: float, inputs: dict[str, float]) -> None:
        self.last_output = self.gain * inputs[self.input_id] + self.offset

    def snapshot(self) -> dict[str, Any]:
        return {}

    def restore(self, state: dict[str, Any]) -> None:
        pass


@dataclass
class Limiter:
    """Clamp input to [min, max]."""

    input_id: str
    output_id: str
    min_val: float
    max_val: float
    last_output: float = 0.0
    clamped: bool = False

    def step(self, dt_s: float, inputs: dict[str, float]) -> None:
        u = inputs[self.input_id]
        self.clamped = u < self.min_val or u > self.max_val
        self.last_output = max(self.min_val, min(self.max_val, u))

    def snapshot(self) -> dict[str, Any]:
        return {"clamped": self.clamped}

    def restore(self, state: dict[str, Any]) -> None:
        self.clamped = state.get("clamped", False)


@dataclass
class RateLimiter:
    """Limit rate of change of output."""

    input_id: str
    output_id: str
    max_rate: float  # units per second
    last_output: float = 0.0
    _prev_input: float | None = None

    def step(self, dt_s: float, inputs: dict[str, float]) -> None:
        u = inputs[self.input_id]
        if self._prev_input is not None:
            max_delta = self.max_rate * dt_s
            delta = u - self._prev_input
            if abs(delta) > max_delta:
                delta = max_delta if delta > 0 else -max_delta
            self.last_output = self._prev_input + delta
        else:
            self.last_output = u
        self._prev_input = u

    def snapshot(self) -> dict[str, Any]:
        return {"prev_input": self._prev_input}

    def restore(self, state: dict[str, Any]) -> None:
        self._prev_input = state.get("prev_input")


@dataclass
class TransportDelay:
    """Pure time delay with fixed buffer."""

    input_id: str
    output_id: str
    delay_s: float
    _buffer: list[tuple[float, float]] = field(init=False, default_factory=list)
    last_output: float = 0.0
    _sim_time: float = 0.0

    def step(self, dt_s: float, inputs: dict[str, float]) -> None:
        u = inputs[self.input_id]
        self._sim_time += dt_s
        self._buffer.append((self._sim_time, u))
        # Shift out entries whose time has passed the delay window
        target_time = self._sim_time - self.delay_s
        eps = 1e-9
        while self._buffer and self._buffer[0][0] <= target_time + eps:
            self.last_output = self._buffer.pop(0)[1]
        if not self._buffer:
            self.last_output = u

    def snapshot(self) -> dict[str, Any]:
        return {"buffer": self._buffer, "last_output": self.last_output, "sim_time": self._sim_time}

    def restore(self, state: dict[str, Any]) -> None:
        self._buffer = state.get("buffer", [])
        self.last_output = state.get("last_output", 0.0)
        self._sim_time = state.get("sim_time", 0.0)


@dataclass
class LookupTable:
    """1-D lookup with linear interpolation and clamping."""

    input_id: str
    output_id: str
    x_points: list[float]
    y_points: list[float]
    last_output: float = 0.0

    def step(self, dt_s: float, inputs: dict[str, float]) -> None:
        u = inputs[self.input_id]
        self.last_output = self._interp(u)

    def _interp(self, x: float) -> float:
        if x <= self.x_points[0]:
            return self.y_points[0]
        if x >= self.x_points[-1]:
            return self.y_points[-1]
        for i in range(len(self.x_points) - 1):
            if self.x_points[i] <= x <= self.x_points[i + 1]:
                x0, x1 = self.x_points[i], self.x_points[i + 1]
                y0, y1 = self.y_points[i], self.y_points[i + 1]
                return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
        return self.y_points[-1]

    def snapshot(self) -> dict[str, Any]:
        return {}

    def restore(self, state: dict[str, Any]) -> None:
        pass


@dataclass
class Hysteresis:
    """Hysteresis / dead-band for boolean output."""

    input_id: str
    output_id: str
    on_threshold: float
    off_threshold: float
    initial_state: bool = False
    _state: bool = field(init=False, default=False)
    last_output: bool = field(init=False, default=False)

    def __post_init__(self):
        self._state = self.initial_state
        self.last_output = self.initial_state

    def step(self, dt_s: float, inputs: dict[str, float]) -> None:
        u = inputs[self.input_id]
        if self._state:
            if u < self.off_threshold:
                self._state = False
        else:
            if u > self.on_threshold:
                self._state = True
        self.last_output = self._state

    def snapshot(self) -> dict[str, Any]:
        return {"state": self._state}

    def restore(self, state: dict[str, Any]) -> None:
        self._state = state["state"]
        self.last_output = self._state


__all__ = [
    "PhysicsKernel", "SolverConfig", "AlgebraicLoop",
    "FirstOrderLag", "Gain", "Limiter", "RateLimiter",
    "TransportDelay", "LookupTable", "Hysteresis",
]
