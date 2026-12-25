"""SIM-67 demo: run the reference wind and dam scenarios end-to-end.

This is a standalone demonstration that the simulator runtime can execute the
reference wind and dam scenarios. It is used by the `demo` docker-compose
profile and can be run locally from any directory (no PYTHONPATH needed):

    python scripts/run_demo.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Bootstrap the import path so this works from any cwd without PYTHONPATH:
# add <repo>/src (this file lives in <repo>/scripts/).
_SRC = Path(__file__).resolve().parents[1] / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from digital_twin.simulator.packs.wind import (
    WindTurbineAdapter, build_manifest as build_wind_manifest,
    WindTurbineParams,
)
from digital_twin.simulator.packs.dam import (
    DamAdapter, build_manifest as build_dam_manifest, DamParams,
)
from digital_twin.simulator.adapter import BoundContext


def wind_ctx() -> BoundContext:
    return BoundContext(
        binding_id="demo-wind", manifest_hash="demo",
        tick_duration_ns=20_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )


def dam_ctx() -> BoundContext:
    return BoundContext(
        binding_id="demo-dam", manifest_hash="demo",
        tick_duration_ns=1_000_000_000, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )


def run_wind_scenario() -> dict:
    """Reference wind scenario: start -> generate -> gust -> cut-out."""
    adapter = WindTurbineAdapter(build_wind_manifest(), wind_ctx(),
                                 params=WindTurbineParams(
                                     cut_in_wind_ms=3.0, rated_wind_ms=11.0,
                                     cut_out_wind_ms=25.0,
                                     restart_wind_ms=23.0,
                                     rated_power_w=3.0e6,
                                 ))
    adapter.set_asset_id("t01")
    adapter.initialise(seed=7)

    def power() -> float:
        samples = adapter.step(0.02)
        return [s for s in samples if s.signal_id.endswith("power_w")][0].value

    # 1. Below cut-in -> parked, no power
    adapter._wind_speed_ms = 2.0
    adapter.step(0.02)
    assert str(adapter._state) == "parked"

    # 2. Ramped up to above rated -> generating, power capped at rated
    adapter._wind_speed_ms = 14.0
    adapter._generator_torque_nm = 1_500_000.0
    peak = 0.0
    for _ in range(60):
        peak = max(peak, power())
    assert 0 < peak <= 3.0e6 + 1e-6, peak

    # 3. Gust above cut-out -> cut out, power zero
    adapter._wind_speed_ms = 26.0
    adapter.step(0.02)
    assert str(adapter._state) == "parked"
    assert power() == 0.0

    return {
        "scenario": "wind",
        "asset": "t01",
        "peak_power_w": peak,
        "final_state": str(adapter._state),
        "ticks": adapter._tick,
    }


def run_dam_scenario() -> dict:
    """Reference dam scenario: sustained inflow raises level, gates release."""
    adapter = DamAdapter(build_dam_manifest(), dam_ctx(),
                         params=DamParams(
                             seepage_coefficient_m3_s_per_m=0.0,
                             evaporation_rate_m_per_s=0.0,
                         ))
    adapter.set_asset_id("d01")
    adapter.initialise(seed=42)
    adapter._turbine_flow_m3_s = 0.0
    adapter._gate_position_pct = 0.0
    adapter._spillway_position_pct = 0.0
    adapter._downstream_level_m = 360.0
    adapter._inflow_m3_s = 300.0

    initial_level = adapter._level_m
    for _ in range(120):
        adapter.step(1.0)

    # Level rises under sustained inflow but stays below crest
    assert adapter._level_m > initial_level
    assert adapter._level_m <= 428.0 + 1e-6

    # Open gate to release; level response
    adapter._gate_position_pct = 80.0
    level_before_release = adapter._level_m
    for _ in range(60):
        adapter.step(1.0)

    return {
        "scenario": "dam",
        "asset": "d01",
        "initial_level_m": initial_level,
        "peak_level_m": level_before_release,
        "final_level_m": adapter._level_m,
        "ticks": adapter._tick,
    }


def main() -> None:
    wind = run_wind_scenario()
    dam = run_dam_scenario()
    print("SIM-67 demo results:")
    print(f"  wind : {wind}")
    print(f"  dam  : {dam}")
    print("Demo complete: wind and dam scenarios ran end-to-end.")


if __name__ == "__main__":
    main()
