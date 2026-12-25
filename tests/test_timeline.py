"""Tests for SIM-52: Timeline playback and event synchronisation.

Covers:
- Single TimelineController per workspace session
- Modes: LIVE_FOLLOW, PAUSED_LIVE, REPLAY_PLAY, REPLAY_SCRUB, DETACHED, COMPLETED
- Keyboard transport: Space play/pause, ,/. frame/event step, J/K/L shuttle
- Scrub to alarm time shows identical cursor state to all views
- Deep links encode runId, mode, Tsim, tick, assetId, signalIds, view
- Compare: two cursors, linkable/independent toggle, divergence marker,
  seed-mismatch warning
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from digital_twin.app.timeline import (
    SCRUB_MODES,
    CursorState,
    DeepLink,
    DivergenceEntry,
    TimelineController,
    TimelineError,
    TimelineSession,
)

# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


@dataclass
class FakeEvent:
    tick: int
    sim_time_ns: int
    event_type: str
    payload: dict[str, Any]


class FakeStore:
    """Minimal TimeStore implementation for tests."""

    def __init__(self) -> None:
        self._samples: dict[str, list[tuple[int, int, Any]]] = {}
        self._events: list[FakeEvent] = []
        self._snapshots: dict[int, dict[str, Any]] = {}

    def add_sample(self, signal_id: str, tick: int, sim_time_ns: int, value: Any) -> None:
        self._samples.setdefault(signal_id, []).append((tick, sim_time_ns, value))

    def add_event(self, tick: int, sim_time_ns: int, event_type: str = "alarm",
                  payload: dict[str, Any] | None = None) -> None:
        self._events.append(FakeEvent(tick, sim_time_ns, event_type, payload or {}))

    def add_snapshot(self, tick: int, data: dict[str, Any]) -> None:
        self._snapshots[tick] = data

    # TimeStore protocol
    def value_at(self, signal_id: str, tick: int) -> Any | None:
        best = None
        for t, _ns, v in self._samples.get(signal_id, []):
            if t <= tick and (best is None or t > best[0]):
                best = (t, v)
        return None if best is None else best[1]

    def events_in_range(self, tick_from: int, tick_to: int) -> list[Any]:
        return [e for e in self._events if tick_from <= e.tick <= tick_to]

    def snapshot_at(self, tick: int) -> dict[str, Any] | None:
        if tick in self._snapshots:
            return self._snapshots[tick]
        ticks = sorted(self._snapshots)
        for t in reversed(ticks):
            if t <= tick:
                return self._snapshots[t]
        return None


class FakeClock:
    """Minimal SimTimeAuthority implementation for tests."""

    def __init__(self, tick: int = 0, dt_ns: int = 1_000_000_000,
                 speed_factor: float = 1.0, paused: bool = False) -> None:
        self._tick = tick
        self._dt_ns = dt_ns
        self._speed_factor = speed_factor
        self._paused = paused

    @property
    def tick(self) -> int:
        return self._tick

    @property
    def sim_time_ns(self) -> int:
        return self._tick * self._dt_ns

    @property
    def dt_ns(self) -> int:
        return self._dt_ns

    @property
    def speed_factor(self) -> float:
        return self._speed_factor

    @property
    def paused(self) -> bool:
        return self._paused


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def collect_states(controller: TimelineController) -> list[CursorState]:
    states: list[CursorState] = []
    controller.subscribe(states.append)
    return states


# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------


def test_mode_transitions_play_pause_toggle() -> None:
    ctl = TimelineController("s1", "run-1", tick_min=0, tick_max=100)
    assert ctl.mode == "REPLAY_SCRUB"
    assert ctl.paused is True

    ctl.play()
    assert ctl.mode == "REPLAY_PLAY"
    assert ctl.paused is False

    ctl.pause()
    assert ctl.mode == "REPLAY_SCRUB"
    assert ctl.paused is True

    ctl.toggle()
    assert ctl.mode == "REPLAY_PLAY"
    ctl.toggle()
    assert ctl.mode == "REPLAY_SCRUB"


def test_live_follow_uses_clock() -> None:
    clock = FakeClock(tick=7, dt_ns=1_000_000_000)
    ctl = TimelineController("s1", "run-1", clock=clock, tick_min=0, tick_max=100)
    ctl.play()  # clock present -> LIVE_FOLLOW
    assert ctl.mode == "LIVE_FOLLOW"

    clock._tick = 13
    ctl.advance()
    assert ctl.tick == 13
    assert ctl.sim_time_ns == 13 * 1_000_000_000


def test_paused_live_holds_cursor() -> None:
    clock = FakeClock(tick=5)
    ctl = TimelineController("s1", "run-1", clock=clock, tick_min=0, tick_max=100)
    ctl.set_tick(5)  # sync cursor to the clock's initial tick
    ctl.play()
    ctl.pause()
    assert ctl.mode == "PAUSED_LIVE"

    clock._tick = 9
    ctl.advance()  # PAUSED_LIVE must not follow the clock
    assert ctl.tick == 5


def test_all_modes_are_valid() -> None:
    for mode in (
        "LIVE_FOLLOW", "PAUSED_LIVE", "REPLAY_PLAY", "REPLAY_SCRUB",
        "DETACHED", "COMPLETED",
    ):
        ctl = TimelineController("s1", "run-1")
        ctl.set_mode(mode)  # type: ignore[arg-type]
        assert ctl.mode == mode


def test_unknown_mode_raises() -> None:
    ctl = TimelineController("s1", "run-1")
    try:
        ctl.set_mode("BOGUS")  # type: ignore[arg-type]
    except TimelineError:
        pass
    else:
        raise AssertionError("expected TimelineError for unknown mode")


# ---------------------------------------------------------------------------
# Scrubbing
# ---------------------------------------------------------------------------


def test_scrub_to_tick_and_sim_time() -> None:
    ctl = TimelineController("s1", "run-1", tick_min=0, tick_max=100, dt_ns=2_000_000_000)
    ctl.set_tick(25)
    assert ctl.tick == 25
    assert ctl.sim_time_ns == 25 * 2_000_000_000

    ctl.set_sim_time(60_000_000_000)  # 60s / 2s per tick = tick 30
    assert ctl.tick == 30

    # Clamping
    ctl.set_tick(9999)
    assert ctl.tick == 100
    ctl.set_tick(-5)
    assert ctl.tick == 0


def test_scrub_to_alarm_notifies_all_views_identically() -> None:
    store = FakeStore()
    store.add_event(tick=42, sim_time_ns=42_000_000_000, event_type="alarm",
                    payload={"alarm_id": "temp.high"})

    ctl = TimelineController("s1", "run-1", store=store, tick_min=0, tick_max=100)
    view_a: list[CursorState] = []
    view_b: list[CursorState] = []
    view_c: list[CursorState] = []
    ctl.subscribe(view_a.append)
    ctl.subscribe(view_b.append)
    ctl.subscribe(view_c.append)

    ctl.scrub_to_alarm(42)

    assert ctl.tick == 42
    # Every view receives the identical cursor state.
    assert [s.tick for s in view_a] == [s.tick for s in view_b] == [s.tick for s in view_c]
    assert view_a[-1].tick == 42
    assert view_b[-1].tick == 42
    assert view_c[-1].tick == 42
    assert view_a[-1] == view_b[-1] == view_c[-1]


# ---------------------------------------------------------------------------
# Keyboard transport
# ---------------------------------------------------------------------------


def test_space_play_pause() -> None:
    ctl = TimelineController("s1", "run-1", tick_min=0, tick_max=100)
    ctl.press_key(" ")  # REPLAY_SCRUB -> REPLAY_PLAY
    assert ctl.mode == "REPLAY_PLAY"
    ctl.press_key(" ")  # REPLAY_PLAY -> REPLAY_SCRUB
    assert ctl.mode == "REPLAY_SCRUB"


def test_comma_period_frame_step() -> None:
    ctl = TimelineController("s1", "run-1", tick_min=0, tick_max=100)
    ctl.set_tick(10)
    ctl.press_key(".")  # forward one frame
    assert ctl.tick == 11
    ctl.press_key(",")  # back one frame
    assert ctl.tick == 10


def test_shift_comma_period_event_step() -> None:
    store = FakeStore()
    store.add_event(tick=10, sim_time_ns=1_000_000_000 * 10)
    store.add_event(tick=25, sim_time_ns=1_000_000_000 * 25)
    store.add_event(tick=40, sim_time_ns=1_000_000_000 * 40)

    ctl = TimelineController("s1", "run-1", store=store, tick_min=0, tick_max=100)
    ctl.set_tick(20)
    ctl.press_key(".", modifiers=frozenset({"shift"}))  # next event after 20 -> 25
    assert ctl.tick == 25
    ctl.press_key(".", modifiers=frozenset({"shift"}))  # next event after 25 -> 40
    assert ctl.tick == 40
    ctl.press_key(",", modifiers=frozenset({"shift"}))  # prev event before 40 -> 25
    assert ctl.tick == 25


def test_shuttle_jkl() -> None:
    ctl = TimelineController("s1", "run-1", tick_min=0, tick_max=100)
    ctl.set_tick(10)

    ctl.press_key("j")  # reverse speed 1, auto-advances in play mode
    assert ctl.shuttle_speed == -1
    ctl.press_key("j")  # reverse speed 2
    assert ctl.shuttle_speed == -2

    ctl.press_key("k")  # stop
    assert ctl.shuttle_speed == 0
    assert ctl.mode in SCRUB_MODES  # K pauses (PAUSED_LIVE)

    ctl.press_key("l")  # forward speed 1 -> enters play, auto-advances
    assert ctl.shuttle_speed == 1
    ctl.press_key("l")  # forward speed 2
    assert ctl.shuttle_speed == 2
    ctl.press_key("l")  # forward speed 3
    assert ctl.shuttle_speed == 3

    # Each press auto-advanced the cursor in the play mode:
    # 10 -1 -2 +1 +2 +3 = 13
    assert ctl.tick == 13

    # A manual advance applies the shuttle again.
    ctl._advance_shuttle()
    assert ctl.tick == 16  # 13 + 3


# ---------------------------------------------------------------------------
# Time-travel reads at cursor
# ---------------------------------------------------------------------------


def test_value_at_and_events_at_cursor() -> None:
    store = FakeStore()
    store.add_sample("rotor.speed", tick=5, sim_time_ns=5_000_000_000, value=12.5)
    store.add_sample("rotor.speed", tick=10, sim_time_ns=1_000_000_000 * 10, value=18.0)
    store.add_event(tick=10, sim_time_ns=1_000_000_000 * 10, event_type="alarm")

    ctl = TimelineController("s1", "run-1", store=store, tick_min=0, tick_max=100)
    ctl.bind(signal_ids=("rotor.speed",))
    ctl.set_tick(8)
    # Time-travel: last sample at or before tick 8 is tick 5.
    assert ctl.value_at("rotor.speed") == 12.5
    assert ctl.values_at() == {"rotor.speed": 12.5}

    ctl.set_tick(10)
    assert ctl.value_at("rotor.speed") == 18.0
    events = ctl.events_at_cursor()
    assert len(events) == 1
    assert events[0].tick == 10


# ---------------------------------------------------------------------------
# Deep links
# ---------------------------------------------------------------------------


def test_deep_link_round_trip() -> None:
    ctl = TimelineController(
        "s1", "run-42", tick_min=0, tick_max=1000, dt_ns=1_000_000_000, seed=7
    )
    ctl.set_mode("REPLAY_PLAY")  # type: ignore[arg-type]
    ctl.set_tick(123)
    ctl.bind(asset_id="wind-1", signal_ids=("rotor.speed", "bearing.temp"),
             view="schematic")

    link = ctl.deep_link()
    url = link.to_url()
    assert "runId=run-42" in url
    assert "mode=REPLAY_PLAY" in url
    assert "Tsim=123000000000" in url
    assert "tick=123" in url
    assert "assetId=wind-1" in url
    assert "rotor.speed" in url and "bearing.temp" in url
    assert "view=schematic" in url
    assert "seed=7" in url

    # Decode on a fresh controller.
    ctl2 = TimelineController("s2", "other")
    ctl2.from_deep_link(url)
    assert ctl2.run_id == "run-42"
    assert ctl2.mode == "REPLAY_PLAY"
    assert ctl2.tick == 123
    assert ctl2.sim_time_ns == 123_000_000_000
    assert ctl2.asset_id == "wind-1"
    assert ctl2.signal_ids == ("rotor.speed", "bearing.temp")
    assert ctl2.view == "schematic"
    assert ctl2.seed == 7


def test_deep_link_from_url_minimal() -> None:
    link = DeepLink.from_url(
        "digitaltwin://timeline?runId=r&mode=REPLAY_SCRUB&tick=5&view=map"
    )
    assert link.run_id == "r"
    assert link.mode == "REPLAY_SCRUB"
    assert link.tick == 5
    assert link.view == "map"
    assert link.signal_ids == ()
    assert link.asset_id is None


# ---------------------------------------------------------------------------
# Compare
# ---------------------------------------------------------------------------


def test_compare_two_cursors_linked() -> None:
    store = FakeStore()
    store.add_sample("temp", tick=10, sim_time_ns=1_000_000_000 * 10, value=20.0)
    store.add_sample("temp", tick=20, sim_time_ns=1_000_000_000 * 20, value=30.0)

    ctl = TimelineController("s1", "run-a", store=store, tick_min=0, tick_max=100, seed=1)
    ctl.set_compare_cursor_b(run_id="run-b", tick=20, seed=1)

    assert ctl.compare.linked is True
    ctl.toggle_compare_link()
    assert ctl.compare.linked is False


def test_compare_link_tracks_cursor_a() -> None:
    ctl = TimelineController("s1", "run-a", tick_min=0, tick_max=100)
    ctl.set_compare_cursor_b(run_id="run-b", tick=99)
    assert ctl.compare.cursor_b_tick == 99
    assert ctl.compare.linked is True  # default: linked

    # First toggle turns linking OFF: B keeps its own tick.
    ctl.toggle_compare_link()
    assert ctl.compare.linked is False
    assert ctl.compare.cursor_b_tick == 99

    # Second toggle turns linking ON: B re-syncs to cursor A.
    ctl.toggle_compare_link()
    assert ctl.compare.linked is True
    assert ctl.compare.cursor_b_tick == ctl.tick  # == 0

    # While linked, moving A drags B.
    ctl.set_tick(42)
    assert ctl.compare.cursor_b_tick == 42


def test_divergence_marker() -> None:
    store_a = FakeStore()
    store_a.add_sample("temp", tick=10, sim_time_ns=1_000_000_000 * 10, value=20.0)
    store_a.add_sample("temp", tick=20, sim_time_ns=1_000_000_000 * 20, value=30.0)
    store_a.add_sample("vib", tick=10, sim_time_ns=1_000_000_000 * 10, value=1.0)

    store_b = FakeStore()
    store_b.add_sample("temp", tick=10, sim_time_ns=1_000_000_000 * 10, value=20.0)
    store_b.add_sample("temp", tick=20, sim_time_ns=1_000_000_000 * 20, value=99.0)  # diverged
    store_b.add_sample("vib", tick=10, sim_time_ns=1_000_000_000 * 10, value=1.0)   # same

    ctl = TimelineController("s1", "run-a", store=store_a, tick_min=0, tick_max=100)
    ctl.bind(signal_ids=("temp", "vib"))
    ctl.set_tick(20)
    ctl.set_compare_cursor_b(run_id="run-b", tick=20, seed=1)

    entries = ctl.divergence(signal_ids=("temp", "vib"), store_b=store_b)
    by_id = {e.signal_id: e for e in entries}
    assert by_id["temp"].diverged is True
    assert by_id["temp"].value_a == 30.0
    assert by_id["temp"].value_b == 99.0
    assert by_id["vib"].diverged is False
    assert by_id["vib"].value_a == 1.0
    assert by_id["vib"].value_b == 1.0

    assert ctl.has_divergence(signal_ids=("temp", "vib"), store_b=store_b) is True
    assert ctl.has_divergence(signal_ids=("vib",), store_b=store_b) is False


def test_divergence_entry_type() -> None:
    e = DivergenceEntry(signal_id="x", value_a=1, value_b=2, diverged=True,
                        both_present=True)
    assert e.signal_id == "x"
    assert e.diverged is True


def test_seed_mismatch_warning() -> None:
    ctl = TimelineController("s1", "run-a", tick_min=0, tick_max=100, seed=1)
    ctl.set_compare_cursor_b(run_id="run-b", tick=10, seed=2)
    warn = ctl.seed_mismatch_warning()
    assert warn is not None
    assert "Seed-mismatch" in warn

    # Matching seeds -> no warning
    ctl.set_compare_cursor_b(run_id="run-a", tick=10, seed=1)
    assert ctl.seed_mismatch_warning() is None


def test_compare_independent_ticks() -> None:
    ctl = TimelineController("s1", "run-a", tick_min=0, tick_max=100)
    ctl.set_tick(5)
    ctl.set_compare_cursor_b(run_id="run-b", tick=50)
    ctl.toggle_compare_link()  # independent
    assert ctl.compare.linked is False
    ctl.set_tick(6)
    assert ctl.compare.cursor_b_tick == 50  # B does not follow A


# ---------------------------------------------------------------------------
# Session registry
# ---------------------------------------------------------------------------


def test_session_single_controller_per_session() -> None:
    TimelineSession.clear()
    store = FakeStore()
    c1 = TimelineSession.get("sess-1", "run-1", store=store)
    c2 = TimelineSession.get("sess-1", "run-1", store=store)
    assert c1 is c2  # same session -> same controller

    c3 = TimelineSession.get("sess-2", "run-1", store=store)
    assert c3 is not c1  # different session -> different controller
    TimelineSession.clear()


def test_session_get_without_create() -> None:
    TimelineSession.clear()
    assert TimelineSession.get("missing", "run-1", create=False) is None
    TimelineSession.clear()


# ---------------------------------------------------------------------------
# Completion boundary
# ---------------------------------------------------------------------------


def test_play_reaches_completed_at_max_tick() -> None:
    ctl = TimelineController("s1", "run-1", tick_min=0, tick_max=5)
    ctl.set_mode("REPLAY_PLAY")  # type: ignore[arg-type]
    ctl.set_tick(4)
    ctl.advance()  # 4 -> 5 (max) -> COMPLETED
    assert ctl.mode == "COMPLETED"
    assert ctl.completed is True
    assert ctl.tick == 5

