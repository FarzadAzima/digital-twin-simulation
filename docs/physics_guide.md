# Model / Physics Guide

Physics models for each domain pack. All values are **simulated truth**; observed
signals come from the sensor model layer.

## Wind turbine pack (`src/digital_twin/simulator/packs/wind.py`)

### Equations
- Swept area: `A = pi * r^2` (r = 40 m)
- Available wind power: `P_wind = 0.5 * rho * A * v^3` (rho = 1.225 kg/m3)
- Tip-speed ratio: `lambda = omega * r / v`
- Power coefficient: `Cp = 0.45 * (1 - |lambda - 7| / 12)`, clamped to [0, 0.593] (Betz limit)
- Yaw loss: `cos^2(yaw_error)`
- Aerodynamic power: `P_aero = P_wind * Cp * yaw_loss`
- Rotor dynamics: `J * d(omega)/dt = Q_aero - Q_gen - twist_torque`
- Electrical power: `P = Q_rotor * omega * eta_drivetrain * eta_generator`, capped at `rated_power_w` (3 MW)

### Operating state machine
`parked -> starting -> generating -> curtailed -> fault_stop -> emergency_stop`
- Cut-in: 3 m/s; rated: 11 m/s; cut-out: 25 m/s; restart: 23 m/s (hysteresis)

### Default parameters
| Parameter | Value | Unit |
|---|---|---|
| rotor_radius_m | 40.0 | m |
| cut_in_wind_ms | 3.0 | m/s |
| rated_wind_ms | 11.0 | m/s |
| cut_out_wind_ms | 25.0 | m/s |
| restart_wind_ms | 23.0 | m/s |
| rated_power_w | 3.0e6 | W |
| air_density_kg_m3 | 1.225 | kg/m3 |

### Known deviation (SME review)
Yaw loss uses a simple cos^2 law; real losses depend on turbulence intensity
(acceptable at L2 fidelity).

## Dam / hydro pack (`src/digital_twin/simulator/packs/dam.py`)

### Equations
- Storage-level: `V(h) = a*h^2 + b*h + c` (monotone; analytical inverse)
- Mass balance: `dV/dt = Qin - Qout - losses`
- Gate / spillway flow: `Q = Cd * width * opening * sqrt(2 * g * head)`
- Head: `head = level - downstream_level`
- Power: `P = 1000 * 9.81 * Q_turbine * head * eta_turbine * eta_generator`
- Seepage: `Q_seep = coeff * level * (1 + severity * 10)`

### Default parameters
| Parameter | Value | Unit |
|---|---|---|
| storage_a / b / c | 1e6 / 5e6 / 1e8 | m^3 |
| min_operating_level_m | 380.0 | m a.s.l. |
| max_operating_level_m | 420.0 | m a.s.l. |
| dam_crest_m | 428.0 | m a.s.l. |
| datum_elevation_m | 350.0 | m a.s.l. |
| turbine_max_flow_m3_s | 500.0 | m3/s |
| turbine_efficiency | 0.90 | — |
| generator_efficiency | 0.96 | — |
| spillway_cd | 0.6 | — |
| spillway_width_m | 50.0 | m |

### Alarms
High level (>415 m), low level (<385 m), freeboard (<5 m to crest),
discharge capacity (>1000 m3/s), seepage (>5 m3/s), level rise (>0.5 m/h).

### Known deviation (SME review)
Downstream level is held constant; true wave routing deferred to L3.

## Generic components (`components.py`)
Reservoir, valve/gate (orifice), rotating inertia, thermal mass, generator,
PI controller — reusable blocks for composing domain packs.

## Kernel (`kernel.py`)
Fixed-step RK4 integrator, first-order lags, gains, limiters, rate limiters,
transport delays, lookup tables, hysteresis; each block exposes state for
checkpoint/restore.
