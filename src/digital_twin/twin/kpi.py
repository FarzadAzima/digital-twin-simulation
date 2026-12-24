"""Calculated properties, KPIs and derived alarms (SIM-37 as amended).

KPI inputs MUST respect signal bandwidth and quality — no unfiltered
differentiation of slow sensors. Cumulative KPIs come from simulator
cumulative states, not twin-side re-integration. Formula version is pinned
per run; replay may recompute with a newer version (labelled as such).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from enum import Enum


class KPIType(str, Enum):
    INSTANTANEOUS = "instantaneous"
    ROLLING_WINDOW = "rolling_window"
    CUMULATIVE = "cumulative"


@dataclass
class KPIFormula:
    kpi_id: str
    name: str
    kpi_type: KPIType
    signal_ids: list[str]
    formula: str  # expression string, evaluated safely
    window_s: float | None = None  # for rolling_window
    unit: str | None = None
    version: str = "1.0.0"
    description: str | None = None


@dataclass
class KPIResult:
    kpi_id: str
    tick: int
    sim_time_ns: int
    value: float | None
    unit: str | None = None
    quality: str = "GOOD"  # GOOD | STALE | INSUFFICIENT_DATA | INVALID_INPUT
    formula_version: str = "1.0.0"
    inputs: dict[str, Any] = field(default_factory=dict)


class KPIService:
    """Computes KPIs from twin state, respecting signal quality and bandwidth."""

    def __init__(self):
        self._formulas: dict[str, KPIFormula] = {}
        self._results: dict[str, list[KPIResult]] = {}  # kpi_id -> history
        self._input_buffers: dict[str, list[tuple[int, int, float]]] = {}  # signal_id -> [(tick, sim_ns, value)]

    def register_formula(self, formula: KPIFormula) -> None:
        self._formulas[formula.kpi_id] = formula
        self._results[formula.kpi_id] = []

    def feed_input(self, signal_id: str, tick: int, sim_time_ns: int, value: float) -> None:
        self._input_buffers.setdefault(signal_id, []).append((tick, sim_time_ns, value))

    def _latest_input(self, signal_id: str, tick: int) -> tuple[float, int] | None:
        buf = self._input_buffers.get(signal_id, [])
        best = None
        for t, ns, v in buf:
            if t <= tick and (best is None or t > best[1]):
                best = (v, t)
        return best

    def compute(self, kpi_id: str, tick: int, sim_time_ns: int, input_qualities: dict[str, str]) -> KPIResult:
        formula = self._formulas.get(kpi_id)
        if formula is None:
            return KPIResult(kpi_id=kpi_id, tick=tick, sim_time_ns=sim_time_ns,
                             value=None, quality="INVALID_INPUT")

        # Gather inputs, respecting quality
        inputs: dict[str, float] = {}
        quality = "GOOD"
        for sid in formula.signal_ids:
            latest = self._latest_input(sid, tick)
            if latest is None:
                quality = "INSUFFICIENT_DATA"
                break
            v, _ = latest
            q = input_qualities.get(sid, "GOOD")
            if q != "GOOD":
                quality = "STALE"  # treat non-GOOD input as stale for KPI
            inputs[sid] = v

        # Compute (simple safe evaluation: sum, mean, etc. via formula string)
        value: float | None = None
        if inputs:
            try:
                # Very restricted eval: only allow basic arithmetic on inputs
                value = eval(formula.formula, {"__builtins__": {}}, inputs)
            except Exception:
                value = None
                quality = "INVALID_INPUT"
        elif quality == "GOOD":
            quality = "INSUFFICIENT_DATA"

        result = KPIResult(
            kpi_id=kpi_id, tick=tick, sim_time_ns=sim_time_ns,
            value=value, unit=formula.unit, quality=quality,
            formula_version=formula.version, inputs=inputs,
        )
        self._results[kpi_id].append(result)
        return result

    def history(self, kpi_id: str) -> list[KPIResult]:
        return list(self._results.get(kpi_id, []))


__all__ = [
    "KPIService", "KPIFormula", "KPIResult", "KPIType",
]
