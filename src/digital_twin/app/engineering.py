"""Engineering trending workspace (SIM-49).

Canvas trend engine for engineer deep-dive views of a single simulation run:

* sim-time (tick / sim_time_ns) x-axis, never wall-clock
* per-series declared rates
* server min-max decimation (integer bucketing, preserves the min/max envelope)
* gap breaks across missing data
* global cursor with a value table: value / unit / quality / sample-time /
  interpolated flag / delta vs previous cursor position
* role-filtered signal picker
* true-vs-observed comparison available *only* under a negotiated debug
  subscription, with a debug banner and session logging

True-state / ground-truth signals are never exposed outside an active,
negotiated debug subscription (GR-4 / SIM-47 server-side projection). Enabling
the debug subscription without the `negotiated` flag is refused.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Any, Literal

from digital_twin.twin.alarms import VisibilityRole
from digital_twin.twin.history import HistorySample, TwinHistory
from digital_twin.twin.state import Quality, TwinStateService


VisibilityRoleT = Literal[
    "operator", "engineer", "instructor", "maintenance", "manager",
]

DEBUG_BANNER = (
    "DEBUG: true-state (ground truth) visible — "
    "negotiated debug subscription active"
)


@dataclass
class TrendSample:
    """One raw sample of a signal, in simulation time."""

    tick: int
    sim_time_ns: int
    value: float
    quality: str = Quality.GOOD.value


@dataclass
class DecimatedPoint:
    """One point of a server-min-max-decimated series.

    `value` is the representative (last) sample of the bucket. `min_value` /
    `max_value` and their ticks preserve the envelope so the UI can draw a
    min-max band without anti-aliasing the extremes away. `gap_before` tells
    the canvas to break the line rather than interpolate across missing data.
    """

    tick: int
    sim_time_ns: int
    value: float
    min_value: float
    max_value: float
    min_tick: int
    max_tick: int
    quality: str
    sample_count: int
    decimated: bool
    gap_before: bool


@dataclass
class DecimatedSeries:
    """A decimated series ready to render on the canvas."""

    signal_id: str
    asset_id: str
    unit: str | None
    rate_hz: float
    bucket_ticks: int
    points: list[DecimatedPoint]
    tick_from: int
    tick_to: int


@dataclass
class SignalDescriptor:
    """A signal that may appear in the trend picker.

    `is_true_state` marks ground-truth signals which are debug-only and never
    shown to operators/trainees outside a negotiated debug subscription.
    """

    signal_id: str
    asset_id: str
    name: str | None
    unit: str | None
    rate_hz: float
    quantity_kind: str | None
    role_visible: list[VisibilityRoleT]
    is_true_state: bool = False


@dataclass
class CursorValue:
    """One row of the global-cursor value table."""

    signal_id: str
    asset_id: str
    name: str | None
    unit: str | None
    value: float | None
    quality: str
    sample_time_ns: int | None  # sim time of the underlying sample
    interpolated: bool  # True if value was interpolated, not an actual sample
    delta: float | None = None  # change vs previous cursor position for this signal


@dataclass
class DebugSubscription:
    """A negotiated debug subscription enabling true-vs-observed.

    Only creatable with `negotiated=True`. Session activity is recorded in
    `session_log` so the debug use can be audited.
    """

    subscription_id: str
    run_id: str
    negotiated: bool
    enabled_at_tick: int
    enabled_at_sim_time_ns: int
    enabled_by: str | None
    active: bool = True
    session_log: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class TrueVsObservedResult:
    """True-vs-observed comparison for one signal.

    `true_value` / `difference` are populated only when an active negotiated
    debug subscription is in force and the viewer role is permitted.
    """

    signal_id: str
    observed_value: float | None
    true_value: float | None
    difference: float | None
    debug_banner: str | None
    session_logged: bool
    permitted: bool


@dataclass
class GlobalCursor:
    """The shared simulation-time cursor across all trend canvases."""

    tick: int | None = None
    sim_time_ns: int | None = None


class EngineeringWorkspace:
    """Engineering trending workspace (SIM-49).

    Dependencies (TwinHistory, TwinStateService) are injected for manifest-
    driven axes/units and backfill; samples may also be fed directly with
    :meth:`feed_sample` so the workspace is testable standalone.
    """

    # Maximum tick gap between consecutive samples before a gap break is
    # declared (multiples of the decimation bucket).
    GAP_BREAK_MULTIPLIER = 2

    def __init__(
        self,
        history: TwinHistory | None = None,
        twin_state: TwinStateService | None = None,
        role: VisibilityRoleT = "operator",
        run_id: str = "",
    ):
        self._history = history
        self._twin_state = twin_state
        self._role = role
        self._run_id = run_id

        self._signals: dict[str, SignalDescriptor] = {}
        self._samples: dict[str, list[TrendSample]] = {}  # sorted by tick
        self._bucket_ticks: int = 10

        self._cursor = GlobalCursor()
        self._previous_cursor_table: dict[str, CursorValue] = {}

        self._debug: DebugSubscription | None = None
        self._true_state: dict[str, TrendSample] = {}  # debug-only ground truth
        self._session_log: list[dict[str, Any]] = []  # auditable session events

        # Import any existing history samples for registered signals.
        if self._history is not None:
            self._backfill_from_history()

    def _log_session(self, event: str, payload: dict[str, Any]) -> None:
        """Append an auditable session event (debug subscription usage)."""
        entry = dict(payload)
        entry["event"] = entry.get("event", event)
        entry["tick"] = self._cursor.tick
        self._session_log.append(entry)


    # ------------------------------------------------------------------ #
    # Signal registration / role-filtered picker
    # ------------------------------------------------------------------ #
    def register_signal(self, descriptor: SignalDescriptor) -> bool:
        """Register a signal for the trend picker.

        Returns True if the current viewer role is permitted to see the
        signal. True-state signals are only registered when a negotiated
        debug subscription is active.
        """
        if descriptor.is_true_state and not self._debug_permitted():
            return False
        self._signals[descriptor.signal_id] = descriptor
        return True

    def _debug_permitted(self) -> bool:
        return self._debug is not None and self._debug.active and self._debug.negotiated

    def list_signals(
        self,
        role: VisibilityRoleT | None = None,
        include_true_state: bool = False,
    ) -> list[SignalDescriptor]:
        """Role-filtered signal picker.

        `role` defaults to the workspace viewer role. True-state signals are
        excluded unless a negotiated debug subscription is active and the
        caller explicitly requests them.
        """
        viewer = role if role is not None else self._role
        out: list[SignalDescriptor] = []
        for desc in self._signals.values():
            if desc.is_true_state:
                if not (include_true_state and self._debug_permitted()):
                    continue
            if viewer not in desc.role_visible:
                continue
            out.append(desc)
        return out

    # ------------------------------------------------------------------ #
    # Sample ingestion
    # ------------------------------------------------------------------ #
    def feed_sample(
        self,
        signal_id: str,
        tick: int,
        sim_time_ns: int,
        value: float,
        quality: str = Quality.GOOD.value,
    ) -> None:
        """Append an observed sample for a signal (kept in tick order)."""
        sample = TrendSample(tick=tick, sim_time_ns=sim_time_ns,
                             value=value, quality=quality)
        bucket = self._samples.setdefault(signal_id, [])
        # Insert in tick order (stable for equal ticks).
        ticks = [s.tick for s in bucket]
        pos = bisect_right(ticks, tick)
        bucket.insert(pos, sample)

    def feed_true_state(
        self,
        signal_id: str,
        tick: int,
        sim_time_ns: int,
        value: float,
        quality: str = Quality.GOOD.value,
    ) -> bool:
        """Record a ground-truth sample.

        Only accepted while an active negotiated debug subscription is in
        force. Returns False (and does not store) otherwise.
        """
        if not self._debug_permitted():
            return False
        self._true_state[signal_id] = TrendSample(
            tick=tick, sim_time_ns=sim_time_ns, value=value, quality=quality,
        )
        return True

    def set_decimation(self, bucket_ticks: int) -> None:
        """Set the server min-max decimation bucket width in ticks."""
        if bucket_ticks < 1:
            raise ValueError("bucket_ticks must be >= 1")
        self._bucket_ticks = bucket_ticks

    # ------------------------------------------------------------------ #
    # Backfill from injected history (manifest-driven units/axes via state)
    # ------------------------------------------------------------------ #
    def _backfill_from_history(self) -> None:
        if self._history is None:
            return
        for signal_id in self._history.signal_ids():
            for sample in self._history.value_in_range(signal_id, 0, 2**63 - 1):
                self._samples.setdefault(signal_id, []).append(
                    TrendSample(
                        tick=sample.tick, sim_time_ns=sample.sim_time_ns,
                        value=sample.value, quality=sample.quality,
                    )
                )

    # ------------------------------------------------------------------ #
    # Server min-max decimation
    # ------------------------------------------------------------------ #
    def decimate(
        self,
        signal_id: str,
        tick_from: int,
        tick_to: int,
        bucket_ticks: int | None = None,
    ) -> DecimatedSeries | None:
        """Return a min-max decimated series over [tick_from, tick_to].

        Samples are grouped into integer tick buckets. Each bucket emits one
        point carrying the bucket min/max (and their ticks), a representative
        value, the worst quality in the bucket, and a sample count. Empty
        buckets between non-empty ones produce a gap break on the following
        point so the canvas does not draw across missing data.
        """
        desc = self._signals.get(signal_id)
        if desc is None:
            return None
        bucket = bucket_ticks or self._bucket_ticks
        samples = self._samples.get(signal_id, [])
        if not samples:
            return DecimatedSeries(
                signal_id=signal_id, asset_id=desc.asset_id, unit=desc.unit,
                rate_hz=desc.rate_hz, bucket_ticks=bucket, points=[],
                tick_from=tick_from, tick_to=tick_to,
            )

        # Bucket index for each sample, relative to tick_from.
        def bucket_index(tick: int) -> int:
            return (tick - tick_from) // bucket

        buckets: dict[int, list[TrendSample]] = {}
        for s in samples:
            if tick_from <= s.tick <= tick_to:
                buckets.setdefault(bucket_index(s.tick), []).append(s)

        points: list[DecimatedPoint] = []
        prev_emitted_tick: int | None = None
        prev_emitted_had_gap = False

        indices = sorted(buckets.keys())
        for idx in indices:
            members = buckets[idx]
            if not members:
                continue
            members.sort(key=lambda s: s.tick)
            min_s = min(members, key=lambda s: s.value)
            max_s = max(members, key=lambda s: s.value)
            rep = members[-1]  # last sample in bucket is the representative
            worst_quality = self._worst_quality([s.quality for s in members])

            # Gap break: empty bucket(s) between this and the previous emitted
            # point, or a tick jump larger than the gap threshold.
            gap_before = False
            if prev_emitted_tick is not None:
                empty_buckets_between = idx - (prev_emitted_tick - tick_from) // bucket - 1
                tick_gap = rep.tick - prev_emitted_tick
                if empty_buckets_between > 0 or tick_gap > bucket * self.GAP_BREAK_MULTIPLIER:
                    gap_before = True

            points.append(DecimatedPoint(
                tick=rep.tick,
                sim_time_ns=rep.sim_time_ns,
                value=rep.value,
                min_value=min_s.value,
                max_value=max_s.value,
                min_tick=min_s.tick,
                max_tick=max_s.tick,
                quality=worst_quality,
                sample_count=len(members),
                decimated=len(members) > 1,
                gap_before=gap_before,
            ))
            prev_emitted_tick = rep.tick

        return DecimatedSeries(
            signal_id=signal_id, asset_id=desc.asset_id, unit=desc.unit,
            rate_hz=desc.rate_hz, bucket_ticks=bucket, points=points,
            tick_from=tick_from, tick_to=tick_to,
        )

    @staticmethod
    def _worst_quality(qualities: list[str]) -> str:
        rank = {
            Quality.NO_DATA.value: 0,
            Quality.SIMULATOR_DISCONNECTED.value: 1,
            Quality.STALE.value: 2,
            Quality.DROPPED_OUT.value: 3,
            Quality.OUT_OF_RANGE.value: 4,
            Quality.SUSPECT.value: 5,
            Quality.GOOD.value: 6,
            Quality.HELD_PAUSED.value: 6,
        }
        return min(qualities, key=lambda q: rank.get(q, 3))

    # ------------------------------------------------------------------ #
    # Global cursor + value table
    # ------------------------------------------------------------------ #
    def set_cursor(self, tick: int, sim_time_ns: int) -> None:
        """Move the global cursor to a simulation tick / time."""
        self._cursor.tick = tick
        self._cursor.sim_time_ns = sim_time_ns

    def get_cursor_table(self) -> list[CursorValue]:
        """Value table for every registered (visible) signal at the cursor.

        Each row carries value / unit / quality / sample-time / interpolated
        flag / delta vs the previous cursor position for that signal.
        """
        table: list[CursorValue] = []
        current: dict[str, CursorValue] = {}

        for signal_id, desc in self._signals.items():
            if desc.is_true_state and not self._debug_permitted():
                continue
            cv = self._cursor_value_for(signal_id, desc)
            current[signal_id] = cv
            # Delta vs previous cursor position.
            prev = self._previous_cursor_table.get(signal_id)
            if prev is not None and cv.value is not None and prev.value is not None:
                cv = CursorValue(
                    signal_id=cv.signal_id, asset_id=cv.asset_id, name=cv.name,
                    unit=cv.unit, value=cv.value, quality=cv.quality,
                    sample_time_ns=cv.sample_time_ns,
                    interpolated=cv.interpolated,
                    delta=cv.value - prev.value,
                )
                current[signal_id] = cv
            table.append(current[signal_id])

        self._previous_cursor_table = current
        return table

    def _cursor_value_for(
        self,
        signal_id: str,
        desc: SignalDescriptor,
    ) -> CursorValue:
        """Compute the cursor value for one signal (exact vs interpolated)."""
        samples = self._samples.get(signal_id, [])
        tick = self._cursor.tick
        if tick is None or not samples:
            return CursorValue(
                signal_id=signal_id, asset_id=desc.asset_id, name=desc.name,
                unit=desc.unit, value=None, quality=Quality.NO_DATA.value,
                sample_time_ns=None, interpolated=False,
            )

        ticks = [s.tick for s in samples]
        pos = bisect_right(ticks, tick)

        # Exact sample at the cursor tick.
        if pos > 0 and ticks[pos - 1] == tick:
            s = samples[pos - 1]
            return CursorValue(
                signal_id=signal_id, asset_id=desc.asset_id, name=desc.name,
                unit=desc.unit, value=s.value, quality=s.quality,
                sample_time_ns=s.sim_time_ns, interpolated=False,
            )

        # Interpolate between the surrounding samples.
        before = samples[pos - 1] if pos > 0 else None
        after = samples[pos] if pos < len(samples) else None

        if before is None and after is None:
            return CursorValue(
                signal_id=signal_id, asset_id=desc.asset_id, name=desc.name,
                unit=desc.unit, value=None, quality=Quality.NO_DATA.value,
                sample_time_ns=None, interpolated=False,
            )
        if before is None:
            # No earlier sample: hold the first actual sample.
            return CursorValue(
                signal_id=signal_id, asset_id=desc.asset_id, name=desc.name,
                unit=desc.unit, value=after.value, quality=after.quality,
                sample_time_ns=after.sim_time_ns, interpolated=False,
            )
        if after is None:
            # No later sample: hold the last actual sample.
            return CursorValue(
                signal_id=signal_id, asset_id=desc.asset_id, name=desc.name,
                unit=desc.unit, value=before.value, quality=before.quality,
                sample_time_ns=before.sim_time_ns, interpolated=False,
            )

        # Linear interpolation between before and after.
        span = after.tick - before.tick
        if span <= 0:
            return CursorValue(
                signal_id=signal_id, asset_id=desc.asset_id, name=desc.name,
                unit=desc.unit, value=before.value, quality=before.quality,
                sample_time_ns=before.sim_time_ns, interpolated=False,
            )
        frac = (tick - before.tick) / span
        value = before.value + frac * (after.value - before.value)
        quality = self._worst_quality([before.quality, after.quality])
        # If interpolating across a gap, mark stale.
        if tick - before.tick > self._bucket_ticks * self.GAP_BREAK_MULTIPLIER:
            quality = Quality.STALE.value

        sim_time_ns = int(
            before.sim_time_ns + frac * (after.sim_time_ns - before.sim_time_ns)
        )
        return CursorValue(
            signal_id=signal_id, asset_id=desc.asset_id, name=desc.name,
            unit=desc.unit, value=value, quality=quality,
            sample_time_ns=sim_time_ns, interpolated=True,
        )

    def get_cursor(self) -> GlobalCursor:
        return self._cursor

    # ------------------------------------------------------------------ #
    # Negotiated debug subscription + true-vs-observed
    # ------------------------------------------------------------------ #
    def enable_debug_subscription(
        self,
        negotiated: bool,
        enabled_by: str | None = None,
    ) -> DebugSubscription | None:
        """Enable the true-vs-observed debug subscription.

        Requires `negotiated=True` (GR-4). Returns the subscription on success
        or None if refused (not negotiated). Activating logs a session event
        and installs the debug banner.
        """
        if not negotiated:
            self._log_session("debug_subscription_refused", {
                "reason": "not_negotiated",
                "enabled_by": enabled_by,
                "tick": self._cursor.tick,
            })
            return None

        import uuid
        sub_id = f"dbg_{uuid.uuid4().hex[:12]}"
        self._debug = DebugSubscription(
            subscription_id=sub_id,
            run_id=self._run_id,
            negotiated=True,
            enabled_at_tick=self._cursor.tick if self._cursor.tick is not None else 0,
            enabled_at_sim_time_ns=self._cursor.sim_time_ns
            if self._cursor.sim_time_ns is not None else 0,
            enabled_by=enabled_by,
        )
        self._debug.session_log.append({
            "event": "debug_subscription_enabled",
            "subscription_id": sub_id,
            "tick": self._debug.enabled_at_tick,
            "sim_time_ns": self._debug.enabled_at_sim_time_ns,
            "enabled_by": enabled_by,
        })
        self._log_session("debug_subscription_enabled", {
            "subscription_id": sub_id,
            "tick": self._debug.enabled_at_tick,
            "sim_time_ns": self._debug.enabled_at_sim_time_ns,
            "enabled_by": enabled_by,
        })
        return self._debug

    def disable_debug_subscription(self) -> None:
        if self._debug is not None:
            self._debug.session_log.append({
                "event": "debug_subscription_disabled",
                "subscription_id": self._debug.subscription_id,
                "tick": self._cursor.tick,
            })
            self._debug.active = False
        self._true_state.clear()

    def get_debug_banner(self) -> str | None:
        """Return the debug banner when true-state is visible, else None."""
        if self._debug_permitted():
            return DEBUG_BANNER
        return None

    def get_session_log(self) -> list[dict[str, Any]]:
        """Return the auditable session log (debug subscription usage)."""
        return list(self._session_log)

    def get_true_vs_observed(self, signal_id: str) -> TrueVsObservedResult | None:
        """True-vs-observed comparison for one signal.

        `true_value`/`difference` are populated only under an active
        negotiated debug subscription and only for roles permitted to see
        ground truth. Otherwise `permitted` is False and true_value is None.
        """
        desc = self._signals.get(signal_id)
        if desc is None:
            return None

        observed = self._cursor_value_for(signal_id, desc)

        permitted = self._debug_permitted() and desc.is_true_state and \
            self._role in ("engineer", "instructor")

        true_value: float | None = None
        difference: float | None = None
        session_logged = False
        banner = self.get_debug_banner() if permitted else None

        if permitted and self._debug is not None:
            true_sample = self._true_state.get(signal_id)
            if true_sample is not None:
                true_value = true_sample.value
                session_logged = True
                self._debug.session_log.append({
                    "event": "true_vs_observed_read",
                    "signal_id": signal_id,
                    "tick": self._cursor.tick,
                })
                self._log_session("true_vs_observed_read", {
                    "signal_id": signal_id,
                    "tick": self._cursor.tick,
                })
                if observed.value is not None:
                    difference = true_value - observed.value

        return TrueVsObservedResult(
            signal_id=signal_id,
            observed_value=observed.value,
            true_value=true_value,
            difference=difference,
            debug_banner=banner,
            session_logged=session_logged,
            permitted=permitted,
        )

    # ------------------------------------------------------------------ #
    # Convenience accessors
    # ------------------------------------------------------------------ #
    def get_signal(self, signal_id: str) -> SignalDescriptor | None:
        return self._signals.get(signal_id)

    def get_role(self) -> VisibilityRoleT:
        return self._role

    def is_debug_active(self) -> bool:
        return self._debug_permitted()

    def samples(self, signal_id: str) -> list[TrendSample]:
        return list(self._samples.get(signal_id, []))


__all__ = [
    "EngineeringWorkspace",
    "TrendSample",
    "DecimatedPoint",
    "DecimatedSeries",
    "SignalDescriptor",
    "CursorValue",
    "DebugSubscription",
    "TrueVsObservedResult",
    "GlobalCursor",
    "VisibilityRoleT",
    "DEBUG_BANNER",
]
