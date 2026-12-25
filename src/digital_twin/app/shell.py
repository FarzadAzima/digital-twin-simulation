"""Application shell and navigation (SIM-46).

Provides the :class:`RunWorkspaceSession`: a session-scoped workspace that
binds exactly one ``runId`` + entitlements + a :class:`TimelineController`
mode. Deep links encode ``runId``, ``mode``, ``Tsim``, ``assetId``,
``signalIds`` and ``view``.

A persistent header exposes the mode banner (LIVE / PAUSED / REPLAY /
DETACHED / BRANCH / COMPARE), the sim clock and the lag/resync state.

Everything is dependency-injected per session — there is **no global
singleton clock, connection or cursor** in the client. Sessions are created
explicitly through :class:`AppShell` and keyed by ``session_id``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from digital_twin.app.timeline import (
    CursorState,
    DeepLink,
    TimelineController,
    TimelineMode,
)

Role = Literal[
    "operator", "engineer", "instructor", "maintenance", "manager",
]

# Timeline mode -> persistent header banner.
MODE_BANNER: dict[TimelineMode, str] = {
    "LIVE_FOLLOW": "LIVE",
    "PAUSED_LIVE": "PAUSED",
    "REPLAY_PLAY": "REPLAY",
    "REPLAY_SCRUB": "REPLAY",
    "DETACHED": "DETACHED",
    "COMPLETED": "COMPLETED",
}

# Timeline modes in which commands must be unavailable (replay / detached /
# completed runs have no command capability — SIM-48).
COMMAND_DISABLED_MODES = frozenset(
    {"REPLAY_PLAY", "REPLAY_SCRUB", "DETACHED", "COMPLETED"}
)

DEFAULT_TICK_MAX = 10_000_000
DEFAULT_DT_NS = 1_000_000_000


@dataclass
class Entitlements:
    """Per-session entitlements.

    Rechecked on every command / fault / export — never cached across the
    session boundary (SIM-47).
    """

    run_id: str
    role: Role
    session_id: str
    can_command: bool = True
    can_export: bool = True
    can_fault: bool = False
    can_see_ground_truth: bool = False
    debug_subscription: bool = False

    def allows(self, action: Literal["command", "export", "fault"]) -> bool:
        return {
            "command": self.can_command,
            "export": self.can_export,
            "fault": self.can_fault,
        }[action]


@dataclass
class LagResyncState:
    """Lag / resync health displayed in the persistent header."""

    lag_ms: float = 0.0
    resyncing: bool = False
    last_resync_tick: int | None = None
    clock_drift_ticks: int = 0
    connected: bool = True


@dataclass
class HeaderState:
    """Persistent header state rendered in every live view."""

    session_id: str
    run_id: str
    role: Role
    mode_banner: str
    timeline_mode: TimelineMode
    tick: int
    sim_time_ns: int
    dt_ns: int
    speed_factor: float
    lag: LagResyncState
    compare_active: bool = False
    branch_active: bool = False
    command_enabled: bool = True


@dataclass
class RunWorkspaceSession:
    """A workspace session binding one runId + entitlements + timeline mode.

    Parameters are dependency-injected; the session owns a
    :class:`TimelineController` (the cursor) and an entitlement record. It
    does **not** own the clock itself — the clock lives with the run shim —
    so there is no singleton clock in the client.
    """

    session_id: str
    run_id: str
    role: Role
    controller: TimelineController
    entitlements: Entitlements
    lag: LagResyncState = field(default_factory=LagResyncState)
    compare_active: bool = False
    branch_active: bool = False

    # ------------------------------------------------------------------ #
    # Identity / entitlements
    # ------------------------------------------------------------------ #

    @property
    def command_enabled(self) -> bool:
        """Commands unavailable in replay / detached / completed sessions."""
        return (
            self.entitlements.allows("command")
            and self.controller.mode not in COMMAND_DISABLED_MODES
        )

    def allows(self, action: Literal["command", "export", "fault"]) -> bool:
        return self.entitlements.allows(action)

    def can_see_ground_truth(self) -> bool:
        return self.entitlements.can_see_ground_truth

    # ------------------------------------------------------------------ #
    # Deep links
    # ------------------------------------------------------------------ #

    def deep_link(self, base: str = "digitaltwin://workspace") -> str:
        """Deep link encoding runId, mode, Tsim, tick, assetId, signalIds, view."""
        return self.controller.deep_link().to_url(base)

    def open_deep_link(self, url: str) -> CursorState:
        """Apply a deep link.

        Re-authorisation (role × run) is performed by the API layer before
        this is called; the session simply positions the cursor.
        """
        return self.controller.from_deep_link(url)

    # ------------------------------------------------------------------ #
    # Header
    # ------------------------------------------------------------------ #

    def header_state(self) -> HeaderState:
        ctl = self.controller
        banner = MODE_BANNER[ctl.mode]
        if self.compare_active:
            banner = "COMPARE"
        elif self.branch_active:
            banner = "BRANCH"
        return HeaderState(
            session_id=self.session_id,
            run_id=self.run_id,
            role=self.role,
            mode_banner=banner,
            timeline_mode=ctl.mode,
            tick=ctl.tick,
            sim_time_ns=ctl.sim_time_ns,
            dt_ns=ctl.dt_ns,
            speed_factor=1.0,
            lag=self.lag,
            compare_active=self.compare_active,
            branch_active=self.branch_active,
            command_enabled=self.command_enabled,
        )

    # ------------------------------------------------------------------ #
    # Lag / resync health
    # ------------------------------------------------------------------ #

    def set_lag(self, lag_ms: float, *, resyncing: bool = False,
                connected: bool = True) -> None:
        self.lag.lag_ms = lag_ms
        self.lag.resyncing = resyncing
        self.lag.connected = connected

    def set_resynced(self, tick: int) -> None:
        self.lag.resyncing = False
        self.lag.last_resync_tick = tick
        self.lag.clock_drift_ticks = 0

    def set_drift(self, drift_ticks: int) -> None:
        self.lag.clock_drift_ticks = drift_ticks

    # ------------------------------------------------------------------ #
    # Compare / branch flags
    # ------------------------------------------------------------------ #

    def set_compare(self, active: bool) -> None:
        self.compare_active = active

    def set_branch(self, active: bool) -> None:
        self.branch_active = active

    def cursor_state(self) -> CursorState:
        return self.controller.cursor_state()


class AppShell:
    """Application shell: creates and owns run workspace sessions.

    Sessions are keyed by ``session_id``. Every session is explicit and
    dependency-injected — there is no module-level/global singleton clock,
    connection or cursor.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, RunWorkspaceSession] = {}

    # ---- session lifecycle -------------------------------------------

    def create_workspace_session(
        self,
        session_id: str,
        run_id: str,
        role: Role = "operator",
        *,
        tick_min: int = 0,
        tick_max: int = DEFAULT_TICK_MAX,
        dt_ns: int = DEFAULT_DT_NS,
        seed: int | None = None,
        can_command: bool = True,
        can_export: bool = True,
        can_fault: bool = False,
        can_see_ground_truth: bool = False,
        debug_subscription: bool = False,
    ) -> RunWorkspaceSession:
        """Create a workspace session bound to *run_id* for *role*.

        Raises :class:`ValueError` if *session_id* already exists.
        """
        if session_id in self._sessions:
            raise ValueError(f"session already exists: {session_id}")

        controller = TimelineController(
            session_id=session_id,
            run_id=run_id,
            tick_min=tick_min,
            tick_max=tick_max,
            dt_ns=dt_ns,
            seed=seed,
        )

        entitlements = Entitlements(
            run_id=run_id,
            role=role,
            session_id=session_id,
            can_command=can_command,
            can_export=can_export,
            can_fault=can_fault,
            can_see_ground_truth=can_see_ground_truth,
            debug_subscription=debug_subscription,
        )

        session = RunWorkspaceSession(
            session_id=session_id,
            run_id=run_id,
            role=role,
            controller=controller,
            entitlements=entitlements,
        )
        self._sessions[session_id] = session
        return session

    def get_session(self, session_id: str) -> RunWorkspaceSession | None:
        """Get a session by id (None if it does not exist)."""
        return self._sessions.get(session_id)

    def remove_session(self, session_id: str) -> None:
        """Remove a session (e.g. on logout / tab close)."""
        self._sessions.pop(session_id, None)

    def session_count(self) -> int:
        return len(self._sessions)

    def list_sessions(self) -> list[RunWorkspaceSession]:
        return list(self._sessions.values())

    # ---- navigation / header -----------------------------------------

    def header(self, session_id: str) -> HeaderState | None:
        """Persistent header state for a session (banner + clock + lag)."""
        session = self._sessions.get(session_id)
        return session.header_state() if session is not None else None

    def deep_link(self, session_id: str,
                  base: str = "digitaltwin://workspace") -> str | None:
        session = self._sessions.get(session_id)
        return session.deep_link(base) if session is not None else None

    def open_deep_link(self, session_id: str, url: str) -> CursorState | None:
        """Apply a deep link to an existing session."""
        session = self._sessions.get(session_id)
        return session.open_deep_link(url) if session is not None else None

    def require_session(self, session_id: str) -> RunWorkspaceSession:
        session = self._sessions.get(session_id)
        if session is None:
            raise KeyError(f"unknown session: {session_id}")
        return session


__all__ = [
    "Role",
    "Entitlements",
    "LagResyncState",
    "HeaderState",
    "RunWorkspaceSession",
    "AppShell",
    "MODE_BANNER",
    "COMMAND_DISABLED_MODES",
]
