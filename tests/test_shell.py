"""Tests for SIM-46: Application shell and navigation.

Covers:
- RunWorkspaceSession binds one runId + entitlements + TimelineController mode
- Deep links encode runId, mode, Tsim, assetId, signalIds, view
- Persistent header: mode banner (LIVE/PAUSED/REPLAY/DETACHED/BRANCH/COMPARE),
  sim clock, lag/resync state
- No global singleton clock/connection/cursor (sessions keyed by session_id)
- Command enabled/disabled by timeline mode (no commands in replay)
"""

from __future__ import annotations

from digital_twin.app.shell import (
    AppShell,
    COMMAND_DISABLED_MODES,
    Entitlements,
    HeaderState,
    LagResyncState,
    MODE_BANNER,
    Role,
    RunWorkspaceSession,
)
from digital_twin.app.timeline import TimelineController


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_shell() -> AppShell:
    return AppShell()


def make_session(
    shell: AppShell | None = None,
    session_id: str = "sess-1",
    run_id: str = "run-1",
    role: Role = "operator",
) -> RunWorkspaceSession:
    shell = shell or make_shell()
    return shell.create_workspace_session(
        session_id=session_id, run_id=run_id, role=role,
    )


# ---------------------------------------------------------------------------
# Session / binding
# ---------------------------------------------------------------------------


def test_session_binds_run_id_and_mode():
    session = make_session(run_id="run-42", role="engineer")
    assert session.run_id == "run-42"
    assert session.role == "engineer"
    assert isinstance(session.controller, TimelineController)
    assert session.controller.run_id == "run-42"
    # Default mode is REPLAY_SCRUB (a scrub mode).
    assert session.controller.mode == "REPLAY_SCRUB"


def test_session_has_entitlements():
    session = make_session(role="operator")
    ent = session.entitlements
    assert ent.run_id == "run-1"
    assert ent.role == "operator"
    assert ent.session_id == "sess-1"
    assert ent.can_command is True
    assert ent.can_export is True
    assert ent.can_fault is False


def test_no_global_singleton_sessions_are_isolated():
    shell = make_shell()
    s1 = shell.create_workspace_session("s1", "run-a", role="operator")
    s2 = shell.create_workspace_session("s2", "run-b", role="engineer")
    assert s1 is not s2
    assert s1.run_id == "run-a"
    assert s2.run_id == "run-b"
    assert s1.controller.run_id == "run-a"
    assert s2.controller.run_id == "run-b"
    # Each session has its own controller/cursor — no shared cursor.
    s1.controller.set_tick(10)
    assert s2.controller.tick == 0


def test_duplicate_session_raises():
    shell = make_shell()
    shell.create_workspace_session("s1", "run-1")
    try:
        shell.create_workspace_session("s1", "run-1")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for duplicate session")


def test_get_unknown_session_returns_none():
    shell = make_shell()
    assert shell.get_session("nope") is None


def test_remove_session():
    shell = make_shell()
    shell.create_workspace_session("s1", "run-1")
    assert shell.session_count() == 1
    shell.remove_session("s1")
    assert shell.session_count() == 0
    assert shell.get_session("s1") is None


# ---------------------------------------------------------------------------
# Entitlements / command gating
# ---------------------------------------------------------------------------


def test_entitlements_allows():
    ent = Entitlements(run_id="r", role="operator", session_id="s")
    assert ent.allows("command") is True
    assert ent.allows("export") is True
    assert ent.allows("fault") is False

    ent2 = Entitlements(run_id="r", role="instructor", session_id="s",
                        can_fault=True, can_command=False)
    assert ent2.allows("fault") is True
    assert ent2.allows("command") is False


def test_command_enabled_in_live_mode():
    session = make_session(role="operator")
    session.controller.set_mode("LIVE_FOLLOW")  # type: ignore[arg-type]
    assert session.command_enabled is True


def test_command_disabled_in_replay_mode():
    session = make_session(role="operator")
    session.controller.set_mode("REPLAY_PLAY")  # type: ignore[arg-type]
    assert session.command_enabled is False


def test_command_disabled_in_scrub_mode():
    session = make_session(role="operator")
    session.controller.set_mode("REPLAY_SCRUB")  # type: ignore[arg-type]
    assert session.command_enabled is False


def test_command_disabled_in_detached_mode():
    session = make_session(role="operator")
    session.controller.set_mode("DETACHED")  # type: ignore[arg-type]
    assert session.command_enabled is False


def test_command_disabled_in_completed_mode():
    session = make_session(role="operator")
    session.controller.set_mode("COMPLETED")  # type: ignore[arg-type]
    assert session.command_enabled is False


def test_command_disabled_when_entitlement_revoked():
    session = make_session(role="operator")
    session.entitlements.can_command = False
    assert session.command_enabled is False


# ---------------------------------------------------------------------------
# Deep links
# ---------------------------------------------------------------------------


def test_deep_link_encodes_run_mode_tsim_asset_signal_view():
    session = make_session(run_id="run-9", role="operator")
    session.controller.set_mode("REPLAY_PLAY")  # type: ignore[arg-type]
    session.controller.set_tick(123)
    session.controller.bind(
        asset_id="wind-1",
        signal_ids=("rotor.speed", "gen.temp"),
        view="schematic",
    )
    url = session.deep_link()
    assert "runId=run-9" in url
    assert "mode=REPLAY_PLAY" in url
    assert "Tsim=123000000000" in url
    assert "tick=123" in url
    assert "assetId=wind-1" in url
    assert "rotor.speed" in url and "gen.temp" in url
    assert "view=schematic" in url


def test_open_deep_link_round_trip():
    session = make_session(run_id="run-9")
    session.controller.set_mode("REPLAY_PLAY")  # type: ignore[arg-type]
    session.controller.set_tick(123)
    session.controller.bind(asset_id="wind-1", signal_ids=("rotor.speed",),
                            view="chart")
    url = session.deep_link()

    # Fresh session applies the deep link.
    session2 = make_session(session_id="sess-2", run_id="other")
    state = session2.open_deep_link(url)
    assert state.run_id == "run-9"
    assert state.mode == "REPLAY_PLAY"
    assert state.tick == 123
    assert state.asset_id == "wind-1"
    assert state.signal_ids == ("rotor.speed",)
    assert state.view == "chart"


def test_deep_link_via_shell():
    shell = make_shell()
    session = shell.create_workspace_session("s1", "run-1")
    session.controller.set_tick(5)
    url = shell.deep_link("s1")
    assert url is not None and "runId=run-1" in url
    assert shell.deep_link("missing") is None


# ---------------------------------------------------------------------------
# Persistent header
# ---------------------------------------------------------------------------


def test_header_mode_banner_live():
    session = make_session(role="operator")
    session.controller.set_mode("LIVE_FOLLOW")  # type: ignore[arg-type]
    header = session.header_state()
    assert isinstance(header, HeaderState)
    assert header.mode_banner == "LIVE"
    assert header.timeline_mode == "LIVE_FOLLOW"
    assert header.run_id == "run-1"
    assert header.session_id == "sess-1"
    assert header.command_enabled is True


def test_header_mode_banner_paused():
    session = make_session()
    session.controller.set_mode("LIVE_FOLLOW")  # type: ignore[arg-type]
    session.controller.pause()  # PAUSED_LIVE
    assert session.controller.mode == "PAUSED_LIVE"
    header = session.header_state()
    assert header.mode_banner == "PAUSED"


def test_header_mode_banner_replay():
    session = make_session()
    session.controller.set_mode("REPLAY_PLAY")  # type: ignore[arg-type]
    assert session.header_state().mode_banner == "REPLAY"


def test_header_mode_banner_detached():
    session = make_session()
    session.controller.set_mode("DETACHED")  # type: ignore[arg-type]
    assert session.header_state().mode_banner == "DETACHED"


def test_header_mode_banner_completed():
    session = make_session()
    session.controller.set_mode("COMPLETED")  # type: ignore[arg-type]
    assert session.header_state().mode_banner == "COMPLETED"


def test_header_mode_banner_compare_and_branch():
    session = make_session()
    session.set_compare(True)
    assert session.header_state().mode_banner == "COMPARE"
    assert session.header_state().compare_active is True

    session.set_compare(False)
    session.set_branch(True)
    assert session.header_state().mode_banner == "BRANCH"
    assert session.header_state().branch_active is True


def test_header_sim_clock():
    session = make_session()
    session.controller.set_tick(25)
    header = session.header_state()
    assert header.tick == 25
    assert header.sim_time_ns == 25 * 1_000_000_000
    assert header.dt_ns == 1_000_000_000


def test_header_command_enabled_reflects_mode():
    session = make_session(role="operator")
    session.controller.set_mode("LIVE_FOLLOW")  # type: ignore[arg-type]
    assert session.header_state().command_enabled is True
    session.controller.set_mode("REPLAY_PLAY")  # type: ignore[arg-type]
    assert session.header_state().command_enabled is False


# ---------------------------------------------------------------------------
# Lag / resync state
# ---------------------------------------------------------------------------


def test_set_lag_updates_header():
    session = make_session()
    session.set_lag(140.0, resyncing=True, connected=True)
    header = session.header_state()
    assert header.lag.lag_ms == 140.0
    assert header.lag.resyncing is True
    assert header.lag.connected is True


def test_set_resynced_clears_resyncing():
    session = make_session()
    session.set_lag(50.0, resyncing=True)
    session.set_resynced(tick=100)
    assert session.lag.resyncing is False
    assert session.lag.last_resync_tick == 100
    assert session.lag.clock_drift_ticks == 0


def test_set_drift():
    session = make_session()
    session.set_drift(3)
    assert session.lag.clock_drift_ticks == 3


def test_mode_banner_cover_all_modes():
    expected = {
        "LIVE_FOLLOW": "LIVE",
        "PAUSED_LIVE": "PAUSED",
        "REPLAY_PLAY": "REPLAY",
        "REPLAY_SCRUB": "REPLAY",
        "DETACHED": "DETACHED",
        "COMPLETED": "COMPLETED",
    }
    assert MODE_BANNER == expected


def test_command_disabled_modes_are_replay_detached_completed():
    assert COMMAND_DISABLED_MODES == frozenset(
        {"REPLAY_PLAY", "REPLAY_SCRUB", "DETACHED", "COMPLETED"}
    )


def test_header_via_shell():
    shell = make_shell()
    shell.create_workspace_session("s1", "run-1", role="engineer")
    header = shell.header("s1")
    assert header is not None
    assert header.role == "engineer"
    assert shell.header("missing") is None


def test_require_session_raises():
    shell = make_shell()
    try:
        shell.require_session("missing")
    except KeyError:
        pass
    else:
        raise AssertionError("expected KeyError for unknown session")
