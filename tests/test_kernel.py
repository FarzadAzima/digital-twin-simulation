"""Tests for SIM-17: Generic physics/kernel layer."""

from digital_twin.simulator.kernel import (
    PhysicsKernel, SolverConfig, AlgebraicLoop,
    FirstOrderLag, Gain, Limiter, RateLimiter, TransportDelay,
    LookupTable, Hysteresis,
)


def test_first_order_lag():
    lag = FirstOrderLag("u", "y", tau_s=1.0, initial_value=0.0)
    inputs = {"u": 10.0}
    # Step towards 10 with tau=1, dt=0.1: alpha = 0.1/1.1 = 0.0909
    lag.step(0.1, inputs)
    assert abs(lag.last_output - 0.909) < 0.01, lag.last_output
    # After many steps approaches 10
    for _ in range(100):
        lag.step(0.1, inputs)
    assert abs(lag.last_output - 10.0) < 0.5


def test_gain():
    g = Gain("u", "y", gain=2.0, offset=1.0)
    g.step(0.1, {"u": 5.0})
    assert g.last_output == 11.0


def test_limiter():
    lim = Limiter("u", "y", min_val=0.0, max_val=100.0)
    lim.step(0.1, {"u": 150.0})
    assert lim.last_output == 100.0
    assert lim.clamped is True
    lim.step(0.1, {"u": 50.0})
    assert lim.last_output == 50.0
    assert lim.clamped is False


def test_rate_limiter():
    rl = RateLimiter("u", "y", max_rate=10.0)  # 10 units per second
    rl.step(0.1, {"u": 100.0})  # first call: output = input
    assert rl.last_output == 100.0
    rl.step(0.1, {"u": 200.0})  # max delta = 10 * 0.1 = 1.0
    assert abs(rl.last_output - 101.0) < 0.01


def test_transport_delay():
    td = TransportDelay("u", "y", delay_s=0.5)
    # t=0.1: input 10
    td.step(0.1, {"u": 10.0})
    # t=0.2: input 20
    td.step(0.1, {"u": 20.0})
    # t=0.3: input 30
    td.step(0.1, {"u": 30.0})
    # t=0.4: input 40
    td.step(0.1, {"u": 40.0})
    # t=0.5: input 50 — nothing has passed 0.5s delay yet (first input at t=0.1
    # needs to reach t=0.6 to be emitted)
    td.step(0.1, {"u": 50.0})  # t=0.5
    assert td.last_output == 0.0  # nothing emitted yet
    # t=0.6: input at t=0.1 (value 10) should now be emitted
    td.step(0.1, {"u": 60.0})  # t=0.6
    assert td.last_output == 10.0


def test_lookup_table():
    lut = LookupTable("x", "y", x_points=[0.0, 10.0, 20.0], y_points=[0.0, 100.0, 200.0])
    lut.step(0.1, {"x": 5.0})
    assert abs(lut.last_output - 50.0) < 0.01  # linear interpolation
    lut.step(0.1, {"x": 0.0})
    assert lut.last_output == 0.0  # clamp at low end
    lut.step(0.1, {"x": 100.0})
    assert lut.last_output == 200.0  # clamp at high end


def test_hysteresis():
    h = Hysteresis("u", "y", on_threshold=10.0, off_threshold=5.0, initial_state=False)
    # Below off threshold: stays off
    h.step(0.1, {"u": 3.0})
    assert h.last_output is False
    # Above on threshold: turns on
    h.step(0.1, {"u": 12.0})
    assert h.last_output is True
    # Between off and on: stays on (hysteresis)
    h.step(0.1, {"u": 7.0})
    assert h.last_output is True
    # Below off: turns off
    h.step(0.1, {"u": 3.0})
    assert h.last_output is False


def test_algebraic_loop_registration():
    kernel = PhysicsKernel(SolverConfig(dt=0.01))
    loop = AlgebraicLoop("loop1", ["block_a", "block_b"], tolerance=1e-6, max_iterations=50)
    kernel.register_algebraic_loop(loop)
    assert "loop1" in kernel._algebraic_loops


def test_snapshot_restore():
    kernel = PhysicsKernel(SolverConfig(dt=0.01))
    lag = FirstOrderLag("u", "y", tau_s=1.0, initial_value=5.0)
    kernel.register_block("lag1", lag)
    lag.step(0.1, {"u": 10.0})  # state becomes ~5.4545
    snap = kernel.snapshot()
    lag.step(0.1, {"u": 0.0})  # change state
    kernel.restore(snap)
    # Restored to snapshot state (~5.4545), not the initial 5.0
    assert abs(lag.last_output - 5.4545) < 0.01


def test_solver_config_defaults():
    config = SolverConfig()
    assert config.integrator == "rk4"
    assert config.dt == 0.01
    assert config.max_substeps == 10


__all__ = []
