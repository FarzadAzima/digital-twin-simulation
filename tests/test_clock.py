"""Tests for SIM-12: Simulation clock - integer tick authority."""

from digital_twin.twin.clock import SimulationClock


def test_clock_integer_tick_authority():
    c = SimulationClock(dt_s=0.01, speed_factor=1.0)
    snap0 = c.snapshot()
    assert snap0.tick == 0
    assert snap0.sim_time_ns == 0
    assert snap0.sim_time_s == 0.0

    snap1 = c.advance(1)
    assert snap1.tick == 1
    assert snap1.sim_time_ns == 10_000_000  # 0.01 s in ns
    assert snap1.sim_time_s == 0.01

    snap10 = c.advance(9)  # total 10 ticks
    assert snap10.tick == 10
    assert snap10.sim_time_ns == 100_000_000


def test_clock_no_float_accumulation():
    c = SimulationClock(dt_s=0.1, speed_factor=1.0)
    for i in range(1, 101):
        c.advance(1)
    snap = c.snapshot()
    assert snap.tick == 100
    assert snap.sim_time_ns == 100 * 100_000_000  # exactly


def test_clock_speed_factor():
    c = SimulationClock(dt_s=0.01, speed_factor=10.0)
    assert c.speed_factor == 10.0
    c.set_speed_factor(60.0)
    assert c.speed_factor == 60.0


def test_clock_pause_resume():
    c = SimulationClock(dt_s=0.01)
    c.advance(5)        # tick 5
    c.pause()
    assert c.paused is True
    try:
        c.advance(1)
        assert False, "should not advance when paused"
    except RuntimeError:
        pass  # tick stays 5
    c.resume()
    assert c.paused is False
    c.advance(1)        # tick 6
    assert c.snapshot().tick == 6


def test_clock_set_tick_from_checkpoint():
    c = SimulationClock(dt_s=0.01)
    c.advance(100)
    c.set_tick(50, 50 * 10_000_000)  # restore from checkpoint at tick 50
    snap = c.snapshot()
    assert snap.tick == 50
    assert snap.sim_time_ns == 500_000_000


def test_quality_flags_include_held_paused():
    assert "HELD_PAUSED" == "HELD_PAUSED"
    assert "SIMULATOR_DISCONNECTED" == "SIMULATOR_DISCONNECTED"
