# Fault Catalogue Guide

Faults modify **physical parameters** (not signal hacks) so coupled signals
respond consistently. Ground-truth fault records are separate from twin-side
detection, so detection delay and false-alarm rate can be measured.

## Fault classes
- `process` — physics parameters (bearing friction, gate efficiency, turbine efficiency)
- `sensor` — measurement (bias, drift, dropout, stuck)
- `actuator` — actuator behaviour (stuck, slow)
- `environment` — boundary inputs (inflow multiplier, wind bias)

## Onset profiles
- `step` — full severity immediately
- `ramp` — severity grows toward max with a time constant
- `exponential` — severity decays from max

## Wind turbine faults

| Fault | Class | Signature signals | Min detectable |
|---|---|---|---|
| bearing_degradation | process | bearing_temp_c, nacelle_vibration_mm_s | 0.2 |
| gearbox_overheating | process | gearbox_temp_c, bearing_temp_c | 0.15 |
| blade_imbalance | process | nacelle_vibration_mm_s, rotor_speed_rad_s | 0.1 |
| pitch_actuator_stuck | actuator | pitch_deg | 0.1 |
| pitch_actuator_slow | actuator | pitch_deg | 0.05 |
| yaw_misalignment | process | yaw_deg, power_w | 5.0 deg |
| anemometer_drift | sensor | wind_speed_ms | 0.5 m/s |
| vibration_sensor_dropout | sensor | nacelle_vibration_mm_s | 0.5 |
| grid_loss | environment | grid_status, power_w | 0.5 |

## Dam / hydro faults

| Fault | Class | Signature signals | Min detectable |
|---|---|---|---|
| gate_stuck | actuator | gate_position_pct | 0.1 |
| gate_slow | actuator | gate_position_pct | 0.1 |
| seepage_increase | process | seepage_m3_s, level_m | 0.2 |
| sensor_drift | sensor | level_m | 0.5 m |
| sensor_dropout | sensor | level_m | 0.5 |
| turbine_cavitation | process | turbine_vibration_mm_s, power_w | 0.2 |
| sediment_efficiency_loss | process | power_w, turbine_flow_m3_s | 0.05 |
| excessive_vibration | process | turbine_vibration_mm_s | 0.3 |
| flood_inflow | environment | inflow_m3_s, level_m | 1.5 |

## Alarms and detection

Alarms are rule-based (threshold / rate-of-change / duration / hysteresis)
and role-gated. Diagnostics carry confidence + supporting evidence and never
name the injected fault (ground truth is role-gated to engineer/instructor).

Example: a "High reservoir level" alarm fires when `level_m > 415` for the
configured duration; a diagnostic might report "confidence: medium, evidence:
[level_m, inflow_m3_s]" without naming `gate_stuck` or `flood_inflow`.

## Testing faults

Every catalogue fault has a test case demonstrating its intended signature
and alarm/detection behaviour (`tests/test_sensors_faults_alarms.py`). Sensor
noise/bias/drift/dropout are tested statistically against specification.
