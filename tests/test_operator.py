"""Tests for SIM-48: Live operator console.

Covers:
- Quality / staleness rendering per signal
- Full command lifecycle widgets (intent / ACKed / feedback distinct)
- Command lifecycle: DRAFT → VALIDATING → QUEUED → ACCEPTED → APPLIED →
  COMPLETED | REJECTED | TIMED_OUT | SUPERSEDED
- No command capability in replay sessions
"""

from __future__ import annotations

from digital_twin.app.operator import (
    CommandWidget,
    MimicSignal,
    OperatorConsole,
    PLAYBACK_MODES,
    QUALITY_COLOR,
    QUALITY_OPACITY,
    TERMINAL_STATUSES,
    LIFECYCLE_STAGE,
)
from digital_twin.twin.state import Quality


# ---------------------------------------------------------------------------
# Signals / quality rendering
# ---------------------------------------------------------------------------


def test_register_and_set_signal():
    console = OperatorConsole(run_id="run-1", role="operator")
    sig = console.register_signal("rotor.speed", "wind-1", "el-speed",
                                  unit="rpm")
    assert isinstance(sig, MimicSignal)
    assert sig.signal_id == "rotor.speed"
    assert sig.element_id == "el-speed"

    console.set_signal("rotor.speed", 12.5, tick=10, sim_time_ns=10_000_000_000,
                       quality=Quality.GOOD.value, unit="rpm")
    sig = console.signal("rotor.speed")
    assert sig.value == 12.5
    assert sig.tick == 10
    assert sig.unit == "rpm"


def test_signal_render_good():
    console = OperatorConsole(run_id="run-1")
    console.register_signal("a", "asset", "el-a")
    console.set_signal("a", 1.0, tick=1, sim_time_ns=1_000_000_000,
                       quality=Quality.GOOD.value)
    render = console.signal_render("a")
    assert render is not None
    assert render["quality"] == Quality.GOOD.value
    assert render["stale"] is False
    assert render["held_paused"] is False
    assert render["color"] == QUALITY_COLOR[Quality.GOOD.value]
    assert render["opacity"] == QUALITY_OPACITY[Quality.GOOD.value]


def test_signal_render_stale():
    console = OperatorConsole(run_id="run-1")
    console.register_signal("a", "asset", "el-a")
    console.set_signal("a", 1.0, tick=1, sim_time_ns=1_000_000_000,
                       quality=Quality.STALE.value)
    render = console.signal_render("a")
    assert render["stale"] is True
    assert render["opacity"] == QUALITY_OPACITY[Quality.STALE.value]


def test_signal_render_held_paused_not_stale():
    console = OperatorConsole(run_id="run-1")
    console.register_signal("a", "asset", "el-a")
    console.set_signal("a", 1.0, tick=1, sim_time_ns=1_000_000_000,
                       quality=Quality.HELD_PAUSED.value)
    render = console.signal_render("a")
    assert render["stale"] is False   # held is not stale
    assert render["held_paused"] is True
    assert render["color"] == QUALITY_COLOR[Quality.HELD_PAUSED.value]


def test_signal_render_disconnected_red():
    console = OperatorConsole(run_id="run-1")
    console.register_signal("a", "asset", "el-a")
    console.set_signal("a", 1.0, tick=1, sim_time_ns=1_000_000_000,
                       quality=Quality.SIMULATOR_DISCONNECTED.value)
    render = console.signal_render("a")
    assert render["stale"] is True
    assert render["color"] == QUALITY_COLOR[Quality.SIMULATOR_DISCONNECTED.value]


def test_signal_render_unknown_signal_returns_none():
    console = OperatorConsole(run_id="run-1")
    assert console.signal_render("nope") is None


def test_render_signals_all():
    console = OperatorConsole(run_id="run-1")
    console.register_signal("a", "asset", "el-a")
    console.register_signal("b", "asset", "el-b")
    out = console.render_signals()
    assert set(out.keys()) == {"a", "b"}


def test_quality_colors_and_opacity_defined():
    for q in Quality:
        assert q.value in QUALITY_COLOR
        assert q.value in QUALITY_OPACITY


# ---------------------------------------------------------------------------
# SVG mimic
# ---------------------------------------------------------------------------


def test_default_svg_mimic():
    console = OperatorConsole(run_id="run-1")
    svg = console.svg_mimic()
    assert "<svg" in svg
    assert "SIMULATION ONLY" in svg


def test_set_svg_mimic():
    console = OperatorConsole(run_id="run-1")
    custom = '<svg><text id="el-a"/></svg>'
    console.set_svg_mimic(custom)
    assert console.svg_mimic() == custom


def test_mimic_payload():
    console = OperatorConsole(run_id="run-1")
    console.register_signal("a", "asset", "el-a")
    console.set_signal("a", 1.0, tick=1, sim_time_ns=1_000_000_000,
                       quality=Quality.GOOD.value)
    payload = console.mimic_payload()
    assert "svg" in payload
    assert "signals" in payload
    assert "a" in payload["signals"]
    assert payload["signals"]["a"]["quality"] == Quality.GOOD.value


# ---------------------------------------------------------------------------
# Command gating: no command capability in replay sessions
# ---------------------------------------------------------------------------


def test_command_enabled_in_live():
    console = OperatorConsole(run_id="run-1", timeline_mode="LIVE_FOLLOW")
    assert console.command_enabled is True


def test_command_disabled_in_all_playback_modes():
    for mode in PLAYBACK_MODES:
        console = OperatorConsole(run_id="run-1", timeline_mode=mode)  # type: ignore[arg-type]
        assert console.command_enabled is False, mode


def test_command_mutations_raise_in_replay():
    console = OperatorConsole(run_id="run-1", timeline_mode="REPLAY_PLAY")  # type: ignore[arg-type]
    try:
        console.draft_command("cmd", "pitch.set", "turbine.pitch", 15.0,
                              "deg", effective_tick=10)
    except PermissionError:
        pass
    else:
        raise AssertionError("expected PermissionError in replay")


def test_command_disabled_when_set_to_replay():
    console = OperatorConsole(run_id="run-1", timeline_mode="LIVE_FOLLOW")
    console.set_timeline_mode("REPLAY_SCRUB")  # type: ignore[arg-type]
    assert console.command_enabled is False


# ---------------------------------------------------------------------------
# Command lifecycle
# ---------------------------------------------------------------------------


def test_lifecycle_draft_to_completed():
    console = OperatorConsole(run_id="run-1")
    w = console.draft_command("cmd-1", "pitch.set", "turbine.pitch",
                              15.0, "deg", effective_tick=10, actor="op1")
    assert w.status == "DRAFT"
    assert w.intent == 15.0
    assert w.acked is None
    assert w.feedback is None
    assert w.lifecycle_stage == "intent"

    console.submit_command("cmd-1")
    assert w.status == "VALIDATING"

    console.queue_command("cmd-1")
    assert w.status == "QUEUED"

    console.accept_command("cmd-1")
    assert w.status == "ACCEPTED"
    assert w.acked == 15.0
    assert w.lifecycle_stage == "acked"

    console.apply_command("cmd-1", 15.0, 10)
    assert w.status == "APPLIED"
    assert w.feedback == 15.0
    assert w.applied_tick == 10
    assert w.lifecycle_stage == "applied"

    console.complete_command("cmd-1")
    assert w.status == "COMPLETED"
    assert w.is_terminal is True
    assert w.lifecycle_stage == "completed"


def test_lifecycle_stages_mapping():
    assert LIFECYCLE_STAGE["DRAFT"] == "intent"
    assert LIFECYCLE_STAGE["ACCEPTED"] == "acked"
    assert LIFECYCLE_STAGE["APPLIED"] == "applied"
    assert LIFECYCLE_STAGE["COMPLETED"] == "completed"


def test_command_range_rejection():
    console = OperatorConsole(run_id="run-1")
    console.draft_command("cmd-1", "pitch.set", "turbine.pitch",
                          15.0, "deg", effective_tick=10)
    w = console.draft_command("cmd-2", "pitch.set", "turbine.pitch",
                              200.0, "deg", effective_tick=10)
    # cmd-1 submitted (different command) so cmd-2 stays DRAFT and rejectable.
    console.submit_command("cmd-1")
    console.reject_command("cmd-2", "value above range_max")
    assert w.status == "REJECTED"
    assert w.reason == "value above range_max"
    assert w.is_terminal is True
    # intent retained even when rejected.
    assert w.intent == 200.0


def test_command_timeout():
    console = OperatorConsole(run_id="run-1")
    w = console.draft_command("cmd-3", "pitch.set", "turbine.pitch",
                              15.0, "deg", effective_tick=10)
    console.submit_command("cmd-3")
    console.queue_command("cmd-3")
    console.timeout_command("cmd-3")
    assert w.status == "TIMED_OUT"
    assert w.reason == "command not applied within deadline"
    assert w.is_terminal is True


def test_command_superseded():
    console = OperatorConsole(run_id="run-1")
    w = console.draft_command("cmd-4", "pitch.set", "turbine.pitch",
                              15.0, "deg", effective_tick=10)
    console.submit_command("cmd-4")
    console.queue_command("cmd-4")
    console.accept_command("cmd-4")
    console.supersede_command("cmd-4")
    assert w.status == "SUPERSEDED"
    assert w.is_terminal is True


def test_reject_restores_acked_state_with_reason():
    console = OperatorConsole(run_id="run-1")
    w = console.draft_command("cmd-5", "pitch.set", "turbine.pitch",
                              15.0, "deg", effective_tick=10)
    console.submit_command("cmd-5")
    console.queue_command("cmd-5")
    console.accept_command("cmd-5")
    console.reject_command("cmd-5", "interlock not satisfied")
    assert w.status == "REJECTED"
    assert w.reason == "interlock not satisfied"
    assert w.acked == 15.0  # ACKed state retained


def test_invalid_transition_raises():
    console = OperatorConsole(run_id="run-1")
    w = console.draft_command("cmd-6", "pitch.set", "turbine.pitch",
                              15.0, "deg", effective_tick=10)
    # Cannot complete a DRAFT command directly.
    try:
        console.complete_command("cmd-6")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for invalid transition")
    # Still DRAFT.
    assert console.command("cmd-6").status == "DRAFT"


def test_unknown_command_raises():
    console = OperatorConsole(run_id="run-1")
    try:
        console.submit_command("does-not-exist")
    except KeyError:
        pass
    else:
        raise AssertionError("expected KeyError for unknown command")


def test_terminal_command_cannot_mutate():
    console = OperatorConsole(run_id="run-1")
    w = console.draft_command("cmd-7", "pitch.set", "turbine.pitch",
                              15.0, "deg", effective_tick=10)
    console.reject_command("cmd-7", "bad")
    assert w.is_terminal is True
    try:
        console.apply_command("cmd-7", 99.0, 10)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for terminal command")


# ---------------------------------------------------------------------------
# Sync from backend CommandService
# ---------------------------------------------------------------------------


class _FakeRecord:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def test_sync_from_service_backend_to_widget():
    console = OperatorConsole(run_id="run-1")
    record = _FakeRecord(
        command_id="cmd-svc", command_def_id="pitch.set",
        target_component_ref="turbine.pitch", value=15.0, unit="deg",
        status="APPLIED", reason=None, effective_tick=10,
        applied_tick=10, applied_value=15.0, actor="op1",
    )
    w = console.sync_from_service(record)
    assert w.status == "APPLIED"
    assert w.intent == 15.0
    assert w.feedback == 15.0
    assert w.acked == 15.0
    assert w.applied_tick == 10

    # Sync again updates status.
    record.status = "COMPLETED"
    console.sync_from_service(record)
    assert console.command("cmd-svc").status == "COMPLETED"


def test_commands_list():
    console = OperatorConsole(run_id="run-1")
    console.draft_command("a", "pitch.set", "t", 1.0, "deg", effective_tick=1)
    console.draft_command("b", "pitch.set", "t", 2.0, "deg", effective_tick=2)
    ids = sorted(c.command_id for c in console.commands())
    assert ids == ["a", "b"]
