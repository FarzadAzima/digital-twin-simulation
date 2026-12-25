"""Tests for SIM-49: Engineering trending workspace.

Covers: canvas trend engine with sim-time x-axis, per-series rates,
server min-max decimation, gap breaks, global cursor value table
(value/unit/quality/sample-time/interpolated flag/delta), role-filtered
signal picker, and true-vs-observed only under a negotiated debug subscription
with banner + session logging.
"""

from digital_twin.app.engineering import (
    EngineeringWorkspace,
    SignalDescriptor,
    TrendSample,
    DecimatedSeries,
    DecimatedPoint,
    CursorValue,
    DebugSubscription,
    TrueVsObservedResult,
    GlobalCursor,
    DEBUG_BANNER,
    VisibilityRoleT,
)
from digital_twin.twin.history import TwinHistory, HistorySample
from digital_twin.twin.state import TwinStateService, Quality


def _make_desc(signal_id, asset_id="asset-1", rate_hz=10.0,
               is_true_state=False, role=None):
    return SignalDescriptor(
        signal_id=signal_id, asset_id=asset_id, name=signal_id,
        unit="m/s", rate_hz=rate_hz, quantity_kind="velocity",
        role_visible=role or ["operator", "engineer", "instructor"],
        is_true_state=is_true_state,
    )


# ---------------------------------------------------------------------- #
# Signal registration / role-filtered picker
# ---------------------------------------------------------------------- #
def test_register_signal_visible_to_role():
    ws = EngineeringWorkspace(role="operator")
    desc = _make_desc("rotor.speed", role=["operator", "engineer"])
    assert ws.register_signal(desc) is True
    sigs = ws.list_signals(role="operator")
    assert len(sigs) == 1
    assert sigs[0].signal_id == "rotor.speed"


def test_role_filtered_picker_excludes_unpermitted():
    ws = EngineeringWorkspace(role="operator")
    desc = _make_desc("rotor.speed", role=["engineer", "instructor"])
    assert ws.register_signal(desc) is True
    # operator not permitted -> not listed
    assert ws.list_signals(role="operator") == []
    assert len(ws.list_signals(role="engineer")) == 1


def test_true_state_excluded_without_debug_subscription():
    ws = EngineeringWorkspace(role="engineer")
    desc = _make_desc("bearing.true_temp", is_true_state=True,
                      role=["engineer", "instructor"])
    assert ws.register_signal(desc) is False
    assert ws.list_signals(role="engineer") == []
    assert ws.list_signals(role="engineer", include_true_state=True) == []


def test_true_state_included_under_negotiated_debug():
    ws = EngineeringWorkspace(role="engineer", run_id="run-1")
    desc = _make_desc("bearing.true_temp", is_true_state=True,
                      role=["engineer", "instructor"])
    ws.enable_debug_subscription(negotiated=True, enabled_by="eng-1")
    assert ws.register_signal(desc) is True
    sigs = ws.list_signals(role="engineer", include_true_state=True)
    assert len(sigs) == 1
    assert ws.is_debug_active() is True


def test_debug_subscription_refused_when_not_negotiated():
    ws = EngineeringWorkspace(role="instructor")
    sub = ws.enable_debug_subscription(negotiated=False, enabled_by="instr-1")
    assert sub is None
    assert ws.is_debug_active() is False
    # Session log records the refusal
    log = ws.get_session_log()
    assert any(e["event"] == "debug_subscription_refused" for e in log)


def test_debug_banner_only_when_active():
    ws = EngineeringWorkspace(role="engineer")
    assert ws.get_debug_banner() is None
    ws.enable_debug_subscription(negotiated=True, enabled_by="eng-1")
    assert ws.get_debug_banner() == DEBUG_BANNER
    ws.disable_debug_subscription()
    assert ws.get_debug_banner() is None


# ---------------------------------------------------------------------- #
# Sample ingestion + decimation
# ---------------------------------------------------------------------- #
def test_feed_sample_and_decimate_basic():
    ws = EngineeringWorkspace()
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    for t in range(0, 30):
        ws.feed_sample("rotor.speed", tick=t, sim_time_ns=t * 1_000_000_000,
                       value=float(t), quality=Quality.GOOD.value)

    series = ws.decimate("rotor.speed", tick_from=0, tick_to=29, bucket_ticks=10)
    assert isinstance(series, DecimatedSeries)
    assert series.signal_id == "rotor.speed"
    assert series.bucket_ticks == 10
    assert series.tick_from == 0
    assert series.tick_to == 29
    # 3 buckets of 10 ticks
    assert len(series.points) == 3
    # Bucket 0: ticks 0-9, representative last = 9
    assert series.points[0].tick == 9
    assert series.points[0].value == 9.0
    assert series.points[0].min_value == 0.0
    assert series.points[0].max_value == 9.0
    assert series.points[0].min_tick == 0
    assert series.points[0].max_tick == 9
    assert series.points[0].sample_count == 10
    assert series.points[0].decimated is True
    assert series.points[0].gap_before is False


def test_decimate_single_sample_bucket_not_decimated():
    ws = EngineeringWorkspace()
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    ws.feed_sample("rotor.speed", tick=5, sim_time_ns=5_000_000_000, value=42.0)
    series = ws.decimate("rotor.speed", tick_from=0, tick_to=20, bucket_ticks=10)
    assert len(series.points) == 1
    assert series.points[0].decimated is False
    assert series.points[0].sample_count == 1


def test_decimate_gap_break_across_empty_buckets():
    ws = EngineeringWorkspace()
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    ws.feed_sample("rotor.speed", tick=0, sim_time_ns=0, value=1.0)
    ws.feed_sample("rotor.speed", tick=1, sim_time_ns=1_000_000_000, value=2.0)
    # gap: next sample at tick 40 (bucket width 10 -> empty buckets between)
    ws.feed_sample("rotor.speed", tick=40, sim_time_ns=40_000_000_000, value=3.0)

    series = ws.decimate("rotor.speed", tick_from=0, tick_to=50, bucket_ticks=10)
    # points: bucket0 (ticks 0-9), then gap, then bucket4 (tick 40)
    assert len(series.points) == 2
    assert series.points[0].gap_before is False
    assert series.points[1].gap_before is True


def test_decimate_unknown_signal_returns_none():
    ws = EngineeringWorkspace()
    assert ws.decimate("does.not.exist", 0, 100) is None


def test_decimate_preserves_min_max_envelope():
    ws = EngineeringWorkspace()
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    # Bucket ticks 0-9: values 5..0 (descending), min=0 at tick9, max=5 at tick0
    for t in range(0, 10):
        ws.feed_sample("rotor.speed", tick=t, sim_time_ns=t * 1_000_000_000,
                       value=float(9 - t))
    series = ws.decimate("rotor.speed", tick_from=0, tick_to=9, bucket_ticks=10)
    p = series.points[0]
    assert p.min_value == 0.0 and p.min_tick == 9
    assert p.max_value == 9.0 and p.max_tick == 0


def test_decimate_worst_quality_propagates():
    ws = EngineeringWorkspace()
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    ws.feed_sample("rotor.speed", tick=0, sim_time_ns=0, value=1.0,
                   quality=Quality.GOOD.value)
    ws.feed_sample("rotor.speed", tick=1, sim_time_ns=1_000_000_000, value=2.0,
                   quality=Quality.STALE.value)
    series = ws.decimate("rotor.speed", tick_from=0, tick_to=5, bucket_ticks=10)
    assert series.points[0].quality == Quality.STALE.value


def test_set_decimation_rejects_zero():
    ws = EngineeringWorkspace()
    try:
        ws.set_decimation(0)
        assert False, "should raise"
    except ValueError:
        pass


# ---------------------------------------------------------------------- #
# Global cursor value table
# ---------------------------------------------------------------------- #
def test_cursor_exact_sample_not_interpolated():
    ws = EngineeringWorkspace()
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    ws.feed_sample("rotor.speed", tick=10, sim_time_ns=10_000_000_000, value=50.0)
    ws.set_cursor(tick=10, sim_time_ns=10_000_000_000)
    table = ws.get_cursor_table()
    assert len(table) == 1
    cv = table[0]
    assert isinstance(cv, CursorValue)
    assert cv.value == 50.0
    assert cv.interpolated is False
    assert cv.sample_time_ns == 10_000_000_000
    assert cv.unit == "m/s"
    assert cv.quality == Quality.GOOD.value
    assert cv.delta is None  # first position, no previous


def test_cursor_interpolation_between_samples():
    ws = EngineeringWorkspace()
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    ws.feed_sample("rotor.speed", tick=0, sim_time_ns=0, value=0.0)
    ws.feed_sample("rotor.speed", tick=10, sim_time_ns=10_000_000_000, value=100.0)
    ws.set_cursor(tick=5, sim_time_ns=5_000_000_000)
    table = ws.get_cursor_table()
    cv = table[0]
    assert cv.value == 50.0
    assert cv.interpolated is True
    assert cv.sample_time_ns == 5_000_000_000


def test_cursor_delta_vs_previous_position():
    ws = EngineeringWorkspace()
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    ws.feed_sample("rotor.speed", tick=0, sim_time_ns=0, value=10.0)
    ws.feed_sample("rotor.speed", tick=10, sim_time_ns=10_000_000_000, value=20.0)

    ws.set_cursor(tick=0, sim_time_ns=0)
    ws.get_cursor_table()  # establishes previous
    ws.set_cursor(tick=10, sim_time_ns=10_000_000_000)
    table = ws.get_cursor_table()
    assert table[0].value == 20.0
    assert table[0].delta == 10.0


def test_cursor_no_data_before_first_sample():
    ws = EngineeringWorkspace()
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    ws.feed_sample("rotor.speed", tick=10, sim_time_ns=10_000_000_000, value=50.0)
    ws.set_cursor(tick=5, sim_time_ns=5_000_000_000)
    table = ws.get_cursor_table()
    # Before first sample: holds first actual sample, not interpolated
    cv = table[0]
    assert cv.value == 50.0
    assert cv.interpolated is False
    assert cv.quality == Quality.GOOD.value


def test_cursor_holds_last_sample_after_end():
    ws = EngineeringWorkspace()
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    ws.feed_sample("rotor.speed", tick=0, sim_time_ns=0, value=5.0)
    ws.set_cursor(tick=100, sim_time_ns=100_000_000_000)
    table = ws.get_cursor_table()
    cv = table[0]
    assert cv.value == 5.0
    assert cv.interpolated is False


def test_cursor_no_samples_returns_no_data():
    ws = EngineeringWorkspace()
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    ws.set_cursor(tick=5, sim_time_ns=5_000_000_000)
    table = ws.get_cursor_table()
    assert table[0].value is None
    assert table[0].quality == Quality.NO_DATA.value


def test_get_cursor_returns_global_cursor():
    ws = EngineeringWorkspace()
    ws.set_cursor(tick=7, sim_time_ns=7_000_000_000)
    c = ws.get_cursor()
    assert isinstance(c, GlobalCursor)
    assert c.tick == 7
    assert c.sim_time_ns == 7_000_000_000


# ---------------------------------------------------------------------- #
# True-vs-observed under negotiated debug subscription
# ---------------------------------------------------------------------- #
def test_true_vs_observed_not_permitted_without_debug():
    ws = EngineeringWorkspace(role="engineer", run_id="run-1")
    desc = _make_desc("bearing.temp", role=["engineer", "instructor"])
    ws.register_signal(desc)
    ws.feed_sample("bearing.temp", tick=5, sim_time_ns=5_000_000_000, value=80.0)
    ws.set_cursor(tick=5, sim_time_ns=5_000_000_000)

    result = ws.get_true_vs_observed("bearing.temp")
    assert result is not None
    assert result.permitted is False
    assert result.true_value is None
    assert result.difference is None
    assert result.session_logged is False
    assert result.debug_banner is None
    assert result.observed_value == 80.0


def test_true_vs_observed_permitted_under_debug():
    ws = EngineeringWorkspace(role="engineer", run_id="run-1")
    desc = _make_desc("bearing.temp", role=["engineer", "instructor"],
                      is_true_state=True)
    ws.enable_debug_subscription(negotiated=True, enabled_by="eng-1")
    ws.register_signal(desc)
    ws.feed_sample("bearing.temp", tick=5, sim_time_ns=5_000_000_000, value=80.0)
    ws.feed_true_state("bearing.temp", tick=5, sim_time_ns=5_000_000_000,
                       value=82.0)
    ws.set_cursor(tick=5, sim_time_ns=5_000_000_000)

    result = ws.get_true_vs_observed("bearing.temp")
    assert result.permitted is True
    assert result.observed_value == 80.0
    assert result.true_value == 82.0
    assert result.difference == 2.0  # true - observed
    assert result.session_logged is True
    assert result.debug_banner == DEBUG_BANNER
    # Session log records the read
    log = ws.get_session_log()
    assert any(e["event"] == "true_vs_observed_read" for e in log)


def test_true_vs_observed_unknown_signal_returns_none():
    ws = EngineeringWorkspace(role="engineer")
    assert ws.get_true_vs_observed("no.such.signal") is None


def test_true_state_feed_rejected_without_debug():
    ws = EngineeringWorkspace(role="engineer")
    ok = ws.feed_true_state("bearing.temp", tick=1, sim_time_ns=1_000_000_000,
                            value=99.0)
    assert ok is False


def test_disable_debug_clears_true_state_and_banner():
    ws = EngineeringWorkspace(role="engineer", run_id="run-1")
    desc = _make_desc("bearing.temp", is_true_state=True,
                      role=["engineer", "instructor"])
    ws.enable_debug_subscription(negotiated=True, enabled_by="eng-1")
    ws.register_signal(desc)
    ws.disable_debug_subscription()
    assert ws.is_debug_active() is False
    assert ws.get_debug_banner() is None


# ---------------------------------------------------------------------- #
# Backfill from injected history
# ---------------------------------------------------------------------- #
def test_backfill_from_history():
    history = TwinHistory()
    history.add_sample("rotor.speed", tick=0, sim_time_ns=0, seq=0,
                       value=10.0, quality="GOOD")
    history.add_sample("rotor.speed", tick=1, sim_time_ns=1_000_000_000, seq=1,
                       value=20.0, quality="GOOD")
    twin_state = TwinStateService()
    ws = EngineeringWorkspace(history=history, twin_state=twin_state,
                              role="operator")
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    series = ws.decimate("rotor.speed", tick_from=0, tick_to=5, bucket_ticks=10)
    assert len(series.points) == 1
    assert series.points[0].value == 20.0  # last sample


# ---------------------------------------------------------------------- #
# Accessors
# ---------------------------------------------------------------------- #
def test_get_signal_and_role():
    ws = EngineeringWorkspace(role="maintenance")
    desc = _make_desc("rotor.speed")
    ws.register_signal(desc)
    assert ws.get_signal("rotor.speed").signal_id == "rotor.speed"
    assert ws.get_role() == "maintenance"


def test_debug_subscription_dataclass_fields():
    sub = DebugSubscription(
        subscription_id="dbg_1", run_id="run-1", negotiated=True,
        enabled_at_tick=5, enabled_at_sim_time_ns=5_000_000_000,
        enabled_by="eng-1",
    )
    assert sub.active is True
    assert sub.negotiated is True
    assert sub.session_log == []
