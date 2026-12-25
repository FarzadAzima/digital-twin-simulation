"""Timeline playback and event synchronisation (SIM-52).

A single :class:`TimelineController` owns the shared simulation-time cursor for
a workspace session. Every view (chart, schematic, map, KPI, event list) reads
from the same cursor, so scrubbing to an alarm time shows identical state
everywhere. Deep links encode the full cursor state
(runId, mode, Tsim, tick, assetId, signalIds, view).

A compare mode tracks two cursors (linkable/independent) with a divergence
marker and a seed-mismatch warning.

The controller is dependency-injected: it never simulates physics itself. It
accepts a :class:`TimeStore` (samples/events/snapshots, e.g. :class:`TwinHistory`)
and a :class:`SimTimeAuthority` (the run clock, e.g. :class:`SimulationClock`),
both defined structurally so the controller is easy to unit test with fakes.

Keyboard transport is exposed through :meth:`press_key`:
    Space            play / pause
    ,   .            step back / forward one frame (tick)
    Shift+,  Shift+. step to previous / next event
    J   K   L        shuttle reverse / stop / forward (speed builds on repeat)
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar, Literal, Protocol, runtime_checkable
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

__all__ = [
    "CompareState",
    "CursorState",
    "DeepLink",
    "DivergenceEntry",
    "KeyEvent",
    "SimTimeAuthority",
    "TimeStore",
    "TimelineController",
    "TimelineError",
    "TimelineMode",
    "TimelineSession",
]

# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------

TimelineMode = Literal[
    "LIVE_FOLLOW",      # cursor locked to the live clock; advances with simulation
    "PAUSED_LIVE",      # live run paused; cursor held at current tick
    "REPLAY_PLAY",      # replaying a recording; cursor advances automatically
    "REPLAY_SCRUB",     # replay paused; user-controlled cursor
    "DETACHED",         # cursor not tied to any run/clock
    "COMPLETED",        # playback reached the end of the recording
]

PLAY_MODES = ("LIVE_FOLLOW", "REPLAY_PLAY")
SCRUB_MODES = ("PAUSED_LIVE", "REPLAY_SCRUB", "DETACHED")


class TimelineError(Exception):
    """Raised for invalid timeline operations."""


# ---------------------------------------------------------------------------
# Structural dependencies (dependency injection, no hard twin import)
# ---------------------------------------------------------------------------


@runtime_checkable
class TimeStore(Protocol):
    """Read-only historical twin store.

    Implemented by :class:`TwinHistory` (and fakes in tests).
    """

    def value_at(self, signal_id: str, tick: int) -> Any | None:  # pragma: no cover - protocol
        """Last known value of *signal_id* at or before *tick* (time-travel)."""
        ...

    def events_in_range(self, tick_from: int, tick_to: int) -> list[Any]:  # pragma: no cover
        """Events with tick in [tick_from, tick_to]."""
        ...

    def snapshot_at(self, tick: int) -> dict[str, Any] | None:  # pragma: no cover
        """Full state snapshot at or before *tick*."""
        ...


@runtime_checkable
class SimTimeAuthority(Protocol):
    """Simulation time authority (single writer per run)."""

    @property
    def tick(self) -> int:  # pragma: no cover - protocol
        ...

    @property
    def sim_time_ns(self) -> int:  # pragma: no cover - protocol
        ...

    @property
    def dt_ns(self) -> int:  # pragma: no cover - protocol
        ...

    @property
    def speed_factor(self) -> float:  # pragma: no cover - protocol
        ...

    @property
    def paused(self) -> bool:  # pragma: no cover - protocol
        ...


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CursorState:
    """Immutable snapshot of the shared cursor. Broadcast to all views."""

    run_id: str
    mode: TimelineMode
    tick: int
    sim_time_ns: int
    asset_id: str | None = None
    signal_ids: tuple[str, ...] = ()
    view: str = "chart"
    seed: int | None = None
    completed: bool = False


@dataclass(frozen=True)
class DeepLink:
    """A deep link encoding the complete cursor state."""

    run_id: str
    mode: TimelineMode
    tick: int
    sim_time_ns: int
    asset_id: str | None
    signal_ids: tuple[str, ...]
    view: str
    seed: int | None = None

    # ---- serialisation -----------------------------------------------------

    def to_url(self, base: str = "digitaltwin://timeline") -> str:
        query: dict[str, list[str]] = {
            "runId": [self.run_id],
            "mode": [self.mode],
            "Tsim": [str(self.sim_time_ns)],
            "tick": [str(self.tick)],
            "view": [self.view],
        }
        if self.asset_id:
            query["assetId"] = [self.asset_id]
        if self.signal_ids:
            query["signalIds"] = [",".join(self.signal_ids)]
        if self.seed is not None:
            query["seed"] = [str(self.seed)]
        return urlunparse((base, "", "", "", urlencode(query, doseq=True), ""))

    @classmethod
    def from_url(cls, url: str) -> DeepLink:
        parsed = urlparse(url)
        params = parse_qs(parsed.query, keep_blank_values=True)

        def first(name: str, default: Any = None) -> Any:
            vals = params.get(name)
            return vals[0] if vals else default

        tick = int(first("tick", "0"))
        sim_time_ns = int(first("Tsim", str(tick)))  # fall back to tick when absent
        mode = first("mode", "REPLAY_SCRUB")
        if mode not in PLAY_MODES and mode not in SCRUB_MODES and mode != "COMPLETED":
            mode = "REPLAY_SCRUB"  # type: ignore[assignment]
        signal_ids_raw = first("signalIds", "")
        signal_ids = tuple(
            s for s in signal_ids_raw.split(",") if s
        ) if signal_ids_raw else ()
        seed_raw = first("seed")
        seed = int(seed_raw) if seed_raw is not None else None
        return cls(
            run_id=first("runId", ""),
            mode=mode,  # type: ignore[arg-type]
            tick=tick,
            sim_time_ns=sim_time_ns,
            asset_id=first("assetId") or None,
            signal_ids=signal_ids,
            view=first("view", "chart"),
            seed=seed,
        )


@dataclass(frozen=True)
class KeyEvent:
    """A keyboard transport event."""

    key: str  # e.g. " ", ",", ".", "j", "k", "l"
    modifiers: frozenset[str] = field(default_factory=frozenset)

    @property
    def shift(self) -> bool:
        return "shift" in self.modifiers


@dataclass(frozen=True)
class DivergenceEntry:
    """Result of comparing one signal between two cursors."""

    signal_id: str
    value_a: Any
    value_b: Any
    diverged: bool
    both_present: bool


@dataclass
class CompareState:
    """State of the two-cursor compare view."""

    cursor_b_run_id: str
    cursor_b_tick: int
    cursor_b_mode: TimelineMode = "REPLAY_SCRUB"
    cursor_b_seed: int | None = None
    linked: bool = True  # when True, cursor_b tracks cursor_a's tick

    def seed_mismatch_warning(self, seed_a: int | None) -> str | None:
        """Return a warning string when the two runs are not comparable."""
        if seed_a is None and self.cursor_b_seed is None:
            return None
        if seed_a is None or self.cursor_b_seed is None:
            return "Seed-mismatch warning: one cursor has no seed — comparison may be invalid."
        if seed_a != self.cursor_b_seed or self.cursor_b_run_id != self.cursor_b_run_id:
            return (
                "Seed-mismatch warning: cursors come from different runs/seeds — "
                "divergence may reflect different simulation seeds, not a model change."
            )
        return None


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------


class TimelineController:
    """Single source of truth for the simulation-time cursor in a session.

    Parameters
    ----------
    session_id:
        Workspace session id. Exactly one controller exists per session
        (see :class:`TimelineSession`).
    run_id:
        Run this cursor is attached to.
    store:
        TimeStore supplying samples/events/snapshots. May be None for a
        detached cursor.
    clock:
        SimTimeAuthority driving LIVE_FOLLOW / PAUSED_LIVE. May be None.
    tick_min, tick_max:
        Inclusive bounds the cursor is clamped to.
    dt_ns:
        Default tick duration in nanoseconds (used when no clock is present and
        for converting sim_time <-> tick).
    seed:
        Optional simulation seed of the attached run.
    """

    def __init__(
        self,
        session_id: str,
        run_id: str,
        *,
        store: TimeStore | None = None,
        clock: SimTimeAuthority | None = None,
        tick_min: int = 0,
        tick_max: int = 10_000_000,
        dt_ns: int = 1_000_000_000,
        seed: int | None = None,
    ) -> None:
        self.session_id = session_id
        self.run_id = run_id
        self._store = store
        self._clock = clock
        self._tick_min = tick_min
        self._tick_max = tick_max
        self._dt_ns = dt_ns
        self._seed = seed

        # Derive dt_ns from clock when available (authoritative).
        if clock is not None:
            self._dt_ns = clock.dt_ns

        self._mode: TimelineMode = "REPLAY_SCRUB"
        self._tick = tick_min
        self._paused = True
        # Shuttle speed: negative = reverse, zero = stopped, positive = forward.
        # Magnitude grows with repeated J/L presses.
        self._shuttle_speed = 0

        # Bound asset / signals / view — part of the cursor deep link.
        self._asset_id: str | None = None
        self._signal_ids: tuple[str, ...] = ()
        self._view: str = "chart"

        # Subscribers notified on every cursor change (chart, schematic, map,
        # KPI, event list all receive the identical CursorState).
        self._subscribers: list[Callable[[CursorState], None]] = []

        # Compare cursor B.
        self._compare = CompareState(
            cursor_b_run_id=run_id,
            cursor_b_tick=tick_min,
        )

        self._completed = False

    # ------------------------------------------------------------------ #
    # Core cursor
    # ------------------------------------------------------------------ #

    @property
    def mode(self) -> TimelineMode:
        return self._mode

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
    def paused(self) -> bool:
        return self._paused or self._mode in SCRUB_MODES or self._completed

    @property
    def asset_id(self) -> str | None:
        return self._asset_id

    @property
    def signal_ids(self) -> tuple[str, ...]:
        return self._signal_ids

    @property
    def view(self) -> str:
        return self._view

    @property
    def seed(self) -> int | None:
        return self._seed

    @property
    def completed(self) -> bool:
        return self._completed

    def cursor_state(self) -> CursorState:
        """Current immutable cursor snapshot broadcast to all views."""
        return CursorState(
            run_id=self.run_id,
            mode=self._mode,
            tick=self._tick,
            sim_time_ns=self.sim_time_ns,
            asset_id=self._asset_id,
            signal_ids=self._signal_ids,
            view=self._view,
            seed=self._seed,
            completed=self._completed,
        )

    def deep_link(self) -> DeepLink:
        """Deep link encoding the full cursor state."""
        return DeepLink(
            run_id=self.run_id,
            mode=self._mode,
            tick=self._tick,
            sim_time_ns=self.sim_time_ns,
            asset_id=self._asset_id,
            signal_ids=self._signal_ids,
            view=self._view,
            seed=self._seed,
        )

    # ------------------------------------------------------------------ #
    # Subscription
    # ------------------------------------------------------------------ #

    def subscribe(self, callback: Callable[[CursorState], None]) -> None:
        """Register a view to receive identical cursor state on every change."""
        self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[CursorState], None]) -> None:
        self._subscribers = [cb for cb in self._subscribers if cb is not callback]

    def _notify(self) -> None:
        state = self.cursor_state()
        for cb in list(self._subscribers):
            cb(state)

    # ------------------------------------------------------------------ #
    # Bounds / clamping
    # ------------------------------------------------------------------ #

    def set_bounds(self, tick_min: int, tick_max: int) -> None:
        if tick_min < 0:
            raise TimelineError("tick_min must be >= 0")
        if tick_max < tick_min:
            raise TimelineError("tick_max must be >= tick_min")
        self._tick_min = tick_min
        self._tick_max = tick_max
        self._tick = self._clamp(self._tick)
        if self._tick >= self._tick_max and self._mode in PLAY_MODES:
            self._complete()
        self._notify()

    def _clamp(self, tick: int) -> int:
        return max(self._tick_min, min(self._tick_max, tick))

    # ------------------------------------------------------------------ #
    # Binding (asset / signals / view)
    # ------------------------------------------------------------------ #

    def bind(self, *, asset_id: str | None = None, signal_ids: tuple[str, ...] | None = None,
             view: str | None = None) -> None:
        if asset_id is not None:
            self._asset_id = asset_id
        if signal_ids is not None:
            self._signal_ids = tuple(signal_ids)
        if view is not None:
            self._view = view
        self._notify()

    # ------------------------------------------------------------------ #
    # Mode / play control
    # ------------------------------------------------------------------ #

    def set_mode(self, mode: TimelineMode) -> None:
        if mode not in PLAY_MODES and mode not in SCRUB_MODES and mode != "COMPLETED":
            raise TimelineError(f"unknown timeline mode: {mode}")
        self._mode = mode
        self._completed = mode == "COMPLETED"
        if mode in SCRUB_MODES:
            self._paused = True
        self._notify()

    def play(self) -> None:
        """Enter a play mode (LIVE_FOLLOW if clock present, else REPLAY_PLAY)."""
        if self._clock is not None:
            self.set_mode("LIVE_FOLLOW")
        else:
            self.set_mode("REPLAY_PLAY")
        self._paused = False

    def pause(self) -> None:
        if self._mode == "LIVE_FOLLOW":
            self.set_mode("PAUSED_LIVE")
        elif self._mode == "REPLAY_PLAY":
            self.set_mode("REPLAY_SCRUB")
        self._paused = True

    def toggle(self) -> None:
        if self._mode in PLAY_MODES:
            self.pause()
        else:
            self.play()

    def _complete(self) -> None:
        self._mode = "COMPLETED"
        self._completed = True
        self._tick = self._tick_max
        self._shuttle_speed = 0

    # ------------------------------------------------------------------ #
    # Keyboard transport
    # ------------------------------------------------------------------ #

    def press_key(self, key: str, modifiers: frozenset[str] | None = None) -> CursorState:
        """Handle one keyboard transport event. Returns the new cursor state."""
        mods = modifiers or frozenset()
        key = key.lower()

        if key == " ":
            self.toggle()
        elif key == ",":
            if mods and "shift" in mods:
                self.step_event(-1)
            else:
                self.step_frame(-1)
        elif key == ".":
            if mods and "shift" in mods:
                self.step_event(+1)
            else:
                self.step_frame(+1)
        elif key == "j":
            self._shuttle_reverse()
        elif key == "k":
            self._shuttle_stop()
        elif key == "l":
            self._shuttle_forward()
        else:
            # Unknown keys are ignored — the transport never raises on input.
            return self.cursor_state()

        # Auto-advance when a shuttle is active and we are in a play mode.
        if self._shuttle_speed != 0 and self._mode in PLAY_MODES:
            self._advance_shuttle()

        return self.cursor_state()

    # ---- frame stepping ------------------------------------------------- #

    def step_frame(self, direction: int) -> None:
        """Step the cursor by one tick (frame). Pauses playback."""
        self._set_tick(self._tick + direction)
        if self._mode in PLAY_MODES:
            self.pause()

    # ---- event stepping ------------------------------------------------- #

    def step_event(self, direction: int) -> None:
        """Jump the cursor to the next/previous recorded event.

        Direction +1 moves to the next event at or after the current tick;
        -1 moves to the previous event at or before the current tick. If no
        event exists, the cursor is clamped to the nearest bound.
        """
        if self._store is None:
            return
        events = self._store.events_in_range(self._tick_min, self._tick_max)
        event_ticks = sorted({e.tick for e in events if hasattr(e, "tick")})
        if not event_ticks:
            return
        if direction > 0:
            candidates = [t for t in event_ticks if t > self._tick]
            target = candidates[0] if candidates else event_ticks[-1]
        else:
            candidates = [t for t in event_ticks if t < self._tick]
            target = candidates[-1] if candidates else event_ticks[0]
        self._set_tick(target)
        if self._mode in PLAY_MODES:
            self.pause()

    # ---- scrubbing ------------------------------------------------------ #

    def set_tick(self, tick: int) -> None:
        """Scrub the cursor to *tick* (clamped to bounds)."""
        self._set_tick(tick)

    def set_sim_time(self, sim_time_ns: int) -> None:
        """Scrub the cursor to a simulation time (converted to nearest tick)."""
        if self._dt_ns <= 0:
            raise TimelineError("dt_ns must be > 0 to convert sim_time to tick")
        tick = round(sim_time_ns / self._dt_ns)
        self._set_tick(tick)

    def scrub_to_alarm(self, alarm_tick: int) -> None:
        """Scrub to the tick of an alarm (alias of :meth:`set_tick`).

        Because the cursor is the single source of truth, the chart, schematic,
        map, KPI and event list all render identical state at the alarm time.
        """
        self._set_tick(alarm_tick)

    def scrub_to_event(self, event) -> None:
        """Scrub to a recorded event's tick."""
        self._set_tick(getattr(event, "tick", self._tick))

    # ---- internal tick mutation ---------------------------------------- #

    def _set_tick(self, tick: int) -> None:
        tick = self._clamp(tick)
        if tick == self._tick and not self._completed:
            return
        self._tick = tick
        # When cursors are linked, cursor B tracks cursor A.
        if self._compare.linked:
            self._compare.cursor_b_tick = self._tick
        if self._tick >= self._tick_max and self._mode in PLAY_MODES:
            self._complete()
        else:
            self._completed = False
        self._notify()

    # ---- shuttle ------------------------------------------------------- #

    def _shuttle_reverse(self) -> None:
        if self._shuttle_speed >= 0:
            self._shuttle_speed = -1
        else:
            self._shuttle_speed = max(-3, self._shuttle_speed - 1)
        self._paused = False
        if self._mode in SCRUB_MODES:
            self.set_mode("REPLAY_PLAY" if self._store is not None else "LIVE_FOLLOW")

    def _shuttle_stop(self) -> None:
        self._shuttle_speed = 0
        self.pause()

    def _shuttle_forward(self) -> None:
        if self._shuttle_speed <= 0:
            self._shuttle_speed = 1
        else:
            self._shuttle_speed = min(3, self._shuttle_speed + 1)
        self._paused = False
        if self._mode in SCRUB_MODES:
            self.set_mode("REPLAY_PLAY" if self._store is not None else "LIVE_FOLLOW")

    @property
    def shuttle_speed(self) -> int:
        return self._shuttle_speed

    def _advance_shuttle(self) -> None:
        """Advance the cursor by the current shuttle speed (one tick per unit)."""
        if self._shuttle_speed == 0:
            return
        step = self._shuttle_speed
        self._set_tick(self._tick + step)
        # Auto-stop at bounds / completion handled inside _set_tick.

    # ------------------------------------------------------------------ #
    # Playback advance (called by a render loop; idempotent per tick)
    # ------------------------------------------------------------------ #

    def advance(self) -> CursorState:
        """Advance the cursor one tick if in a play mode. Returns new state.

        Safe to call repeatedly; in LIVE_FOLLOW the cursor follows the clock
        rather than running ahead of it.
        """
        if self._mode == "LIVE_FOLLOW":
            self._follow_clock()
        elif self._mode == "REPLAY_PLAY" and not self._completed:
            if self._shuttle_speed != 0:
                self._advance_shuttle()
            else:
                self._set_tick(self._tick + 1)
        return self.cursor_state()

    def _follow_clock(self) -> None:
        if self._clock is None:
            return
        clock_tick = self._clock.tick
        if clock_tick != self._tick:
            self._set_tick(clock_tick)

    def sync_to_clock(self) -> None:
        """Force the cursor to the current clock tick (LIVE_FOLLOW)."""
        self._follow_clock()

    # ------------------------------------------------------------------ #
    # Time-travel reads at the cursor (used by views)
    # ------------------------------------------------------------------ #

    def value_at(self, signal_id: str) -> Any | None:
        """Last known value of *signal_id* at or before the cursor tick."""
        if self._store is None:
            return None
        return self._store.value_at(signal_id, self._tick)

    def values_at(self) -> dict[str, Any]:
        """Bound signal values at the cursor (chart / KPI / schematic read)."""
        return {sid: self.value_at(sid) for sid in self._signal_ids}

    def events_at_cursor(self, window_ticks: int = 0) -> list[Any]:
        """Events around the cursor (event list read).

        When *window_ticks* > 0 returns events in [tick-window, tick+window].
        """
        if self._store is None:
            return []
        if window_ticks <= 0:
            return self._store.events_in_range(self._tick, self._tick)
        return self._store.events_in_range(
            max(self._tick_min, self._tick - window_ticks),
            min(self._tick_max, self._tick + window_ticks),
        )

    def snapshot_at_cursor(self) -> dict[str, Any] | None:
        """Full state snapshot at or before the cursor tick (schematic/map read)."""
        if self._store is None:
            return None
        return self._store.snapshot_at(self._tick)

    # ------------------------------------------------------------------ #
    # Deep links
    # ------------------------------------------------------------------ #

    def from_deep_link(self, url: str) -> CursorState:
        """Apply a deep link and return the resulting cursor state."""
        link = DeepLink.from_url(url)
        self.run_id = link.run_id  # type: ignore[attr-defined]
        self._seed = link.seed
        self.set_mode(link.mode)  # type: ignore[arg-type]
        self.set_tick(link.tick)
        self.bind(
            asset_id=link.asset_id,
            signal_ids=link.signal_ids,
            view=link.view,
        )
        return self.cursor_state()

    # ------------------------------------------------------------------ #
    # Compare
    # ------------------------------------------------------------------ #

    @property
    def compare(self) -> CompareState:
        return self._compare

    def set_compare_cursor_b(self, *, run_id: str, tick: int, seed: int | None = None,
                             mode: TimelineMode = "REPLAY_SCRUB") -> None:
        """Position cursor B for comparison.

        The explicit *tick* is always honoured; use :meth:`toggle_compare_link`
        to make B track cursor A afterwards.
        """
        self._compare.cursor_b_run_id = run_id
        self._compare.cursor_b_tick = self._clamp(tick)
        self._compare.cursor_b_mode = mode
        self._compare.cursor_b_seed = seed

    def toggle_compare_link(self) -> bool:
        """Toggle linkable/independent compare cursors. Returns new linked state."""
        self._compare.linked = not self._compare.linked
        if self._compare.linked:
            self._compare.cursor_b_tick = self._tick
        return self._compare.linked

    def divergence(self, tick: int | None = None, signal_ids: tuple[str, ...] | None = None,
                   store_b: TimeStore | None = None) -> list[DivergenceEntry]:
        """Compare bound signals between cursor A and cursor B at a tick.

        Returns one :class:`DivergenceEntry` per signal. When the compare
        cursors are linked the same tick is used for both; otherwise cursor B's
        own tick is used. *store_b* defaults to this controller's store.
        """
        if self._store is None:
            return []
        tick_a = self._tick if tick is None else tick
        tick_b = self._tick if (self._compare.linked or tick is None) else self._compare.cursor_b_tick
        signal_ids = signal_ids or self._signal_ids
        store_b = store_b or self._store
        entries: list[DivergenceEntry] = []
        for sid in signal_ids:
            va = self._store.value_at(sid, tick_a)
            vb = store_b.value_at(sid, tick_b)
            both = va is not None and vb is not None
            entries.append(
                DivergenceEntry(
                    signal_id=sid,
                    value_a=va,
                    value_b=vb,
                    diverged=both and va != vb,
                    both_present=both,
                )
            )
        return entries

    def has_divergence(self, **kwargs) -> bool:
        return any(e.diverged for e in self.divergence(**kwargs))

    def seed_mismatch_warning(self) -> str | None:
        """Warning when the two compare cursors are not seed-comparable."""
        return self._compare.seed_mismatch_warning(self._seed)


# ---------------------------------------------------------------------------
# Session registry — single TimelineController per workspace session
# ---------------------------------------------------------------------------


class TimelineSession:
    """Guarantees a single :class:`TimelineController` per workspace session."""

    _controllers: ClassVar[dict[str, TimelineController]] = {}

    @classmethod
    def get(
        cls,
        session_id: str,
        run_id: str,
        *,
        store: TimeStore | None = None,
        clock: SimTimeAuthority | None = None,
        tick_min: int = 0,
        tick_max: int = 10_000_000,
        dt_ns: int = 1_000_000_000,
        seed: int | None = None,
        create: bool = True,
    ) -> TimelineController | None:
        controller = cls._controllers.get(session_id)
        if controller is None:
            if not create:
                return None
            controller = TimelineController(
                session_id=session_id,
                run_id=run_id,
                store=store,
                clock=clock,
                tick_min=tick_min,
                tick_max=tick_max,
                dt_ns=dt_ns,
                seed=seed,
            )
            cls._controllers[session_id] = controller
        return controller

    @classmethod
    def remove(cls, session_id: str) -> None:
        cls._controllers.pop(session_id, None)

    @classmethod
    def clear(cls) -> None:
        cls._controllers.clear()
