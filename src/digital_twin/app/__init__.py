"""Application layer for the digital twin workspace.

Provides the timeline playback controller (SIM-52), the application shell /
run workspace sessions (SIM-46), and the live operator console (SIM-48).
These sit on top of the twin store and expose a session-scoped,
dependency-injected API that UI views (chart, schematic, map, KPI, event
list) consume.
"""

from __future__ import annotations

from .shell import (
    AppShell,
    Entitlements,
    HeaderState,
    LagResyncState,
    Role,
    RunWorkspaceSession,
)
from .timeline import (
    TimelineController,
    TimelineSession,
    TimelineMode,
    CursorState,
    CompareState,
    DeepLink,
    KeyEvent,
)
from .operator import (
    CommandWidget,
    MimicSignal,
    OperatorConsole,
    QUALITY_COLOR,
    QUALITY_OPACITY,
    TERMINAL_STATUSES,
)

__all__ = [
    "AppShell",
    "Entitlements",
    "HeaderState",
    "LagResyncState",
    "Role",
    "RunWorkspaceSession",
    "TimelineController",
    "TimelineSession",
    "TimelineMode",
    "CursorState",
    "CompareState",
    "DeepLink",
    "KeyEvent",
    "CommandWidget",
    "MimicSignal",
    "OperatorConsole",
    "QUALITY_COLOR",
    "QUALITY_OPACITY",
    "TERMINAL_STATUSES",
]
