"""Live operator console (SIM-48).

Curated SVG mimic with per-signal quality / staleness rendering and full
command lifecycle widgets in which *intent* / *ACKed* / *feedback* are
distinct.

Command lifecycle:
    DRAFT → VALIDATING → QUEUED → ACCEPTED → APPLIED → COMPLETED
    terminal: REJECTED | TIMED_OUT | SUPERSEDED

No command capability in replay sessions: the UI reports
``command_enabled == False`` and every command mutation raises
:class:`PermissionError` when the timeline mode is REPLAY_PLAY /
REPLAY_SCRUB / DETACHED / COMPLETED.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from digital_twin.twin.commands import CommandRecord, CommandStatus
from digital_twin.twin.state import Quality

Role = Literal[
    "operator", "engineer", "instructor", "maintenance", "manager",
]
TimelineMode = Literal[
    "LIVE_FOLLOW", "PAUSED_LIVE", "REPLAY_PLAY", "REPLAY_SCRUB",
    "DETACHED", "COMPLETED",
]

# Timeline modes in which commands are unavailable (SIM-48: no command
# capability in replay sessions).
PLAYBACK_MODES = frozenset(
    {"REPLAY_PLAY", "REPLAY_SCRUB", "DETACHED", "COMPLETED"}
)

TERMINAL_STATUSES = frozenset(
    {"COMPLETED", "REJECTED", "TIMED_OUT", "SUPERSEDED"}
)

# Quality -> render colour (SIM-48 quality/staleness rendering).
QUALITY_COLOR: dict[str, str] = {
    Quality.GOOD.value: "#22c55e",        # green
    Quality.SUSPECT.value: "#f59e0b",     # amber
    Quality.STALE.value: "#9ca3af",       # gray
    Quality.DROPPED_OUT.value: "#ef4444", # red
    Quality.OUT_OF_RANGE.value: "#ef4444",# red
    Quality.NO_DATA.value: "#6b7280",     # slate
    Quality.SIMULATOR_DISCONNECTED.value: "#ef4444",  # red
    Quality.HELD_PAUSED.value: "#eab308", # yellow (held, not stale)
}

# Quality -> render opacity.
QUALITY_OPACITY: dict[str, float] = {
    Quality.GOOD.value: 1.0,
    Quality.SUSPECT.value: 0.9,
    Quality.STALE.value: 0.5,
    Quality.DROPPED_OUT.value: 0.3,
    Quality.OUT_OF_RANGE.value: 1.0,
    Quality.NO_DATA.value: 0.4,
    Quality.SIMULATOR_DISCONNECTED.value: 0.3,
    Quality.HELD_PAUSED.value: 0.7,
}

# Lifecycle stage labels for the widget (intent / ACKed / feedback distinct).
LIFECYCLE_STAGE: dict[CommandStatus, str] = {
    "DRAFT": "intent",
    "VALIDATING": "pending",
    "QUEUED": "pending",
    "ACCEPTED": "acked",
    "APPLIED": "applied",
    "COMPLETED": "completed",
    "REJECTED": "rejected",
    "TIMED_OUT": "timed_out",
    "SUPERSEDED": "superseded",
}


@dataclass
class MimicSignal:
    """One signal bound to an element of the curated SVG mimic."""

    signal_id: str
    asset_id: str
    element_id: str
    value: Any = None
    unit: str | None = None
    quality: str = Quality.NO_DATA.value
    tick: int | None = None
    sim_time_ns: int | None = None


@dataclass
class CommandWidget:
    """One command widget.

    ``intent`` is the value the operator requested (DRAFT stage),
    ``acked`` is the value the simulator acknowledged (ACCEPTED), and
    ``feedback`` is the value actually applied (APPLIED / COMPLETED).
    """

    command_id: str
    command_def_id: str
    target_component_ref: str
    intent: Any  # requested value
    unit: str
    acked: Any | None = None  # acknowledged value
    feedback: Any | None = None  # actual applied value
    status: CommandStatus = "DRAFT"
    reason: str | None = None
    effective_tick: int | None = None
    applied_tick: int | None = None
    actor: str | None = None

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES

    @property
    def lifecycle_stage(self) -> str:
        return LIFECYCLE_STAGE.get(self.status, self.status)

    @property
    def command_enabled(self) -> bool:
        """Whether further mutation is allowed (not terminal)."""
        return not self.is_terminal


class OperatorConsole:
    """Live operator console for a single run session.

    Parameters are injected (command service, twin state) so the console is
    testable standalone and has no global singleton.
    """

    def __init__(
        self,
        run_id: str,
        role: Role = "operator",
        timeline_mode: TimelineMode = "LIVE_FOLLOW",
        command_service=None,
        twin_state=None,
    ) -> None:
        self._run_id = run_id
        self._role = role
        self._timeline_mode = timeline_mode
        self._command_service = command_service
        self._twin_state = twin_state
        self._signals: dict[str, MimicSignal] = {}
        self._commands: dict[str, CommandWidget] = {}
        self._svg_mimic = self._default_svg()

    # ---- identity ----------------------------------------------------

    @property
    def run_id(self) -> str:
        return self._run_id

    @property
    def role(self) -> Role:
        return self._role

    @property
    def timeline_mode(self) -> TimelineMode:
        return self._timeline_mode

    @property
    def command_enabled(self) -> bool:
        """Commands disabled in replay / detached / completed sessions."""
        return self._timeline_mode not in PLAYBACK_MODES

    def set_timeline_mode(self, mode: TimelineMode) -> None:
        self._timeline_mode = mode

    # ---- signals -----------------------------------------------------

    def register_signal(
        self, signal_id: str, asset_id: str, element_id: str,
        unit: str | None = None,
    ) -> MimicSignal:
        sig = MimicSignal(
            signal_id=signal_id, asset_id=asset_id,
            element_id=element_id, unit=unit,
        )
        self._signals[signal_id] = sig
        return sig

    def set_signal(
        self, signal_id: str, value: Any, tick: int, sim_time_ns: int,
        quality: str = Quality.GOOD.value, unit: str | None = None,
    ) -> None:
        sig = self._signals.get(signal_id)
        if sig is None:
            sig = MimicSignal(
                signal_id=signal_id, asset_id="", element_id=signal_id,
            )
            self._signals[signal_id] = sig
        sig.value = value
        sig.tick = tick
        sig.sim_time_ns = sim_time_ns
        sig.quality = quality
        if unit is not None:
            sig.unit = unit

    def set_quality(self, signal_id: str, quality: str) -> None:
        sig = self._signals.get(signal_id)
        if sig is not None:
            sig.quality = quality

    def signal(self, signal_id: str) -> MimicSignal | None:
        return self._signals.get(signal_id)

    def signal_render(self, signal_id: str) -> dict[str, Any] | None:
        """Quality / staleness rendering info for one signal.

        Returns ``None`` for unknown signals. The ``stale`` flag drives the
        mimic's visual style (dashed / greyed out / pulsing).
        """
        sig = self._signals.get(signal_id)
        if sig is None:
            return None
        stale = sig.quality in (
            Quality.STALE.value,
            Quality.DROPPED_OUT.value,
            Quality.SIMULATOR_DISCONNECTED.value,
            Quality.NO_DATA.value,
        )
        return {
            "signal_id": signal_id,
            "element_id": sig.element_id,
            "color": QUALITY_COLOR.get(sig.quality, "#6b7280"),
            "opacity": QUALITY_OPACITY.get(sig.quality, 0.5),
            "quality": sig.quality,
            "stale": stale,
            "held_paused": sig.quality == Quality.HELD_PAUSED.value,
            "value": sig.value,
            "unit": sig.unit,
            "tick": sig.tick,
            "sim_time_ns": sig.sim_time_ns,
        }

    def render_signals(self) -> dict[str, dict[str, Any]]:
        return {sid: self.signal_render(sid) for sid in self._signals}

    # ---- curated SVG mimic ------------------------------------------

    @staticmethod
    def _default_svg() -> str:
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 220" '
            'role="region" aria-label="Operator mimic">'
            '<rect width="400" height="220" fill="#0b1020"/>'
            '<text x="20" y="40" fill="#e5e7eb" font-size="16">'
            "SIMULATION ONLY — Operator Mimic"
            "</text>"
            "</svg>"
        )

    def set_svg_mimic(self, svg: str) -> None:
        self._svg_mimic = svg

    def svg_mimic(self) -> str:
        """The curated SVG mimic (static topology, dynamics via data attrs)."""
        return self._svg_mimic

    def mimic_payload(self) -> dict[str, Any]:
        """SVG mimic plus per-signal render overlays for the UI to apply."""
        return {
            "svg": self._svg_mimic,
            "signals": self.render_signals(),
        }

    # ---- command lifecycle ------------------------------------------

    def _require_command_enabled(self) -> None:
        if not self.command_enabled:
            raise PermissionError(
                "Commands are not available in replay / detached / "
                "completed sessions"
            )

    def _get(self, command_id: str) -> CommandWidget:
        widget = self._commands.get(command_id)
        if widget is None:
            raise KeyError(f"unknown command: {command_id}")
        return widget

    def draft_command(
        self,
        command_id: str,
        command_def_id: str,
        target_component_ref: str,
        value: Any,
        unit: str,
        effective_tick: int,
        actor: str | None = None,
    ) -> CommandWidget:
        """Create a DRAFT command (the operator's *intent*)."""
        self._require_command_enabled()
        if command_id in self._commands:
            raise ValueError(f"command already exists: {command_id}")
        widget = CommandWidget(
            command_id=command_id,
            command_def_id=command_def_id,
            target_component_ref=target_component_ref,
            intent=value,
            unit=unit,
            status="DRAFT",
            effective_tick=effective_tick,
            actor=actor,
        )
        self._commands[command_id] = widget
        return widget

    def submit_command(self, command_id: str) -> CommandWidget:
        """DRAFT → VALIDATING (command sent for pre-validation)."""
        self._require_command_enabled()
        widget = self._get(command_id)
        if widget.status != "DRAFT":
            raise ValueError(
                f"command {command_id} is not DRAFT (current: {widget.status})"
            )
        widget.status = "VALIDATING"
        return widget

    def queue_command(self, command_id: str) -> CommandWidget:
        """VALIDATING → QUEUED (awaits tick-boundary application)."""
        self._require_command_enabled()
        widget = self._get(command_id)
        if widget.status != "VALIDATING":
            raise ValueError(
                f"command {command_id} is not VALIDATING (current: {widget.status})"
            )
        widget.status = "QUEUED"
        return widget

    def accept_command(
        self, command_id: str, acked: Any | None = None
    ) -> CommandWidget:
        """VALIDATING / QUEUED → ACCEPTED (simulator ACKs the value)."""
        self._require_command_enabled()
        widget = self._get(command_id)
        if widget.status not in ("VALIDATING", "QUEUED"):
            raise ValueError(
                f"command {command_id} is not pending (current: {widget.status})"
            )
        widget.status = "ACCEPTED"
        widget.acked = widget.intent if acked is None else acked
        return widget

    def apply_command(
        self, command_id: str, applied_value: Any, applied_tick: int
    ) -> CommandWidget:
        """ACCEPTED → APPLIED (the *feedback*: actual applied value)."""
        self._require_command_enabled()
        widget = self._get(command_id)
        if widget.status != "ACCEPTED":
            raise ValueError(
                f"command {command_id} is not ACCEPTED (current: {widget.status})"
            )
        widget.status = "APPLIED"
        widget.feedback = applied_value
        widget.applied_tick = applied_tick
        return widget

    def complete_command(self, command_id: str) -> CommandWidget:
        """APPLIED → COMPLETED."""
        self._require_command_enabled()
        widget = self._get(command_id)
        if widget.status != "APPLIED":
            raise ValueError(
                f"command {command_id} is not APPLIED (current: {widget.status})"
            )
        widget.status = "COMPLETED"
        return widget

    def reject_command(self, command_id: str, reason: str) -> CommandWidget:
        """Any non-terminal → REJECTED; ACKed state restored with reason."""
        self._require_command_enabled()
        widget = self._get(command_id)
        if widget.is_terminal:
            raise ValueError(
                f"command {command_id} is already terminal ({widget.status})"
            )
        widget.status = "REJECTED"
        widget.reason = reason
        return widget

    def timeout_command(
        self, command_id: str,
        reason: str = "command not applied within deadline",
    ) -> CommandWidget:
        """QUEUED / ACCEPTED / APPLIED → TIMED_OUT."""
        self._require_command_enabled()
        widget = self._get(command_id)
        if widget.status not in ("QUEUED", "ACCEPTED", "APPLIED"):
            raise ValueError(
                f"command {command_id} cannot time out (current: {widget.status})"
            )
        widget.status = "TIMED_OUT"
        widget.reason = reason
        return widget

    def supersede_command(self, command_id: str) -> CommandWidget:
        """QUEUED / ACCEPTED / APPLIED → SUPERSEDED (newer command wins)."""
        self._require_command_enabled()
        widget = self._get(command_id)
        if widget.status in ("QUEUED", "ACCEPTED", "APPLIED"):
            widget.status = "SUPERSEDED"
        return widget

    def command(self, command_id: str) -> CommandWidget | None:
        return self._commands.get(command_id)

    def commands(self) -> list[CommandWidget]:
        return list(self._commands.values())

    # ---- backend sync ------------------------------------------------

    def sync_from_service(self, record: CommandRecord) -> CommandWidget:
        """Sync a widget from a :class:`CommandService` record (backend → UI).

        Distinguishes intent / ACKed / feedback from the record's value and
        applied_value.
        """
        widget = self._commands.get(record.command_id)
        if widget is None:
            widget = CommandWidget(
                command_id=record.command_id,
                command_def_id=record.command_def_id,
                target_component_ref=record.target_component_ref,
                intent=record.value,
                unit=record.unit,
                status=record.status,
                reason=record.reason,
                effective_tick=record.effective_tick,
                applied_tick=record.applied_tick,
                actor=record.actor,
                acked=record.applied_value,
                feedback=record.applied_value,
            )
            self._commands[record.command_id] = widget
            return widget
        widget.status = record.status
        widget.reason = record.reason
        if record.applied_value is not None:
            widget.feedback = record.applied_value
            if widget.acked is None:
                widget.acked = record.applied_value
        if record.applied_tick is not None:
            widget.applied_tick = record.applied_tick
        return widget


__all__ = [
    "Role",
    "TimelineMode",
    "PLAYBACK_MODES",
    "TERMINAL_STATUSES",
    "QUALITY_COLOR",
    "QUALITY_OPACITY",
    "LIFECYCLE_STAGE",
    "MimicSignal",
    "CommandWidget",
    "OperatorConsole",
]
