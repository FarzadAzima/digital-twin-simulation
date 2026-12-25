# Worked Examples

Run these end-to-end using `scripts/run_demo.py` (SIM-67 demo profile) or the
Python snippets below. All examples are simulation-only training material.

## Example 1 — Wind: rated-power limiting

```python
from digital_twin.simulator.packs.wind import (
    WindTurbineAdapter, build_manifest, WindTurbineParams,
)
from digital_twin.simulator.adapter import BoundContext

ctx = BoundContext("b1", "h", 20_000_000, 1.0, {}, "canonical", 10, None)
a = WindTurbineAdapter(build_manifest(), ctx,
                       params=WindTurbineParams(rated_power_w=3.0e6))
a.set_asset_id("t01"); a.initialise(seed=7)
a._wind_speed_ms = 20.0   # well above rated (11 m/s)
a._generator_torque_nm = 2_000_000.0
for _ in range(40):
    samples = a.step(0.02)
power = [s for s in samples if s.signal_id.endswith("power_w")][0].value
assert 0 < power <= 3.0e6  # capped at rated
print("peak power W:", power)
```

## Example 2 — Wind: cut-out and restart hysteresis

```python
a._wind_speed_ms = 26.0   # above cut-out 25 m/s
a.step(0.02)
assert str(a._state) == "parked"      # cut out
a._wind_speed_ms = 24.0               # still above restart 23
a.step(0.02)
assert str(a._state) == "parked"      # hysteresis: stays parked
a._wind_speed_ms = 22.0               # below restart
a.step(0.02)
assert str(a._state) == "parked"      # ready to start
```

## Example 3 — Dam: mass balance (conservation of water)

```python
from digital_twin.simulator.packs.dam import (
    DamAdapter, build_manifest, DamParams,
)

ctx = BoundContext("b1", "h", 1_000_000_000, 1.0, {}, "canonical", 10, None)
a = DamAdapter(build_manifest(), ctx,
               params=DamParams(seepage_coefficient_m3_s_per_m=0.0,
                                evaporation_rate_m_per_s=0.0))
a.set_asset_id("d01"); a.initialise(seed=42)
a._inflow_m3_s = 100.0
a._turbine_flow_m3_s = 0.0
a._gate_position_pct = 0.0
before = a._storage_m3
for _ in range(10):
    a.step(1.0)
after = a._storage_m3
assert abs(after - (before + 100.0 * 10)) < 1.0  # dV = Qin * dt
print("storage change m3:", after - before)
```

## Example 4 — Inject a fault and observe the alarm

```python
from digital_twin.twin.alarms import AlarmService, AlarmRule, AlarmState

service = AlarmService()
service.register_rule(AlarmRule(
    alarm_id="seepage", name="Seepage alarm",
    signal_id="dam.reservoir.d01.seepage_m3_s",
    operator="gt", threshold=5.0, duration_ticks=1,
))
# Normal seepage: no alarm
assert service.evaluate("seepage", 1, 1_000_000_000, 0.5) is None
# Elevated seepage: alarm fires
ev = service.evaluate("seepage", 2, 2_000_000_000, 6.0)
assert ev.state == AlarmState.ACTIVE
```

## Example 5 — Replay a recorded run (playback-only)

```python
from digital_twin.twin.replay import Recorder, ReplayEngine, RunManifest

manifest = RunManifest("run-1", "scen-wind", "tpl-wind", "1.0.0",
                       "hash", "bind", 42, 0.6, 0.02)
rec = Recorder("run-1", manifest)
for tick in range(1, 4):
    rec.record_sample("wind.turbine.t01.power_w", tick, tick*20_000_000,
                      float(tick*100), "GOOD")
eng = ReplayEngine(rec.recording, mode="playback")
print(eng.next_sample_at_or_before(2).value)  # 200.0
```

## Example 6 — Role authorisation (instructor vs operator)

```python
from digital_twin.auth.projection import ProjectionEngine
eng = ProjectionEngine()
assert eng.authorize_fault("instructor", "run-1") is True
assert eng.authorize_fault("operator", "run-1") is False
assert eng.can_see_ground_truth("engineer", "run-1") is True
assert eng.can_see_ground_truth("operator", "run-1") is False
```

## Interpretation checklist

For every result, confirm:
- [ ] Values are within the documented tolerances (physics guide)
- [ ] Power/generation respects rated limits
- [ ] Dam level stays within [min operating, crest]
- [ ] Alarms have supporting evidence; fault names are not leaked to operators
- [ ] Runs are reproducible with the same seed (determinism)
