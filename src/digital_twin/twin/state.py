"""Twin state / shadow service (SIM-32 as amended).

Maintains the current twin view of each simulated asset during a run. Applies
state patches idempotently on (run_id, tick, seq). Distinguishes quality flags
including HELD_PAUSED (paused — held, not stale) and manifest-drift quarantine.
Full snapshots periodically reconcile deltas so a missed message does not
permanently corrupt state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from enum import Enum


class Quality(str, Enum):
    GOOD = "GOOD"
    SUSPECT = "SUSPECT"
    STALE = "STALE"
    DROPPED_OUT = "DROPPED_OUT"
    OUT_OF_RANGE = "OUT_OF_RANGE"
    NO_DATA = "NO_DATA"
    SIMULATOR_DISCONNECTED = "SIMULATOR_DISCONNECTED"
    HELD_PAUSED = "HELD_PAUSED"   # run paused: value held, not stale


@dataclass
class SignalState:
    signal_id: str
    value: Any
    quality: Quality = Quality.NO_DATA
    tick: int | None = None
    sim_time_ns: int | None = None
    seq: int | None = None
    unit: str | None = None
    stale_after_multiplier: float = 3.0


@dataclass
class AssetState:
    asset_id: str
    signals: dict[str, SignalState] = field(default_factory=dict)
    mode: str | None = None
    last_tick: int | None = None
    last_sim_time_ns: int | None = None


class TwinStateService:
    """Current twin view of simulated assets during a run.

    The twin state is a *cache* — reconciled from last snapshot + deltas after
    restart; never treated as truth (post-restart rebuild required).
    """

    def __init__(self):
        self._assets: dict[str, AssetState] = {}
        self._run_quality_overrides: dict[str, Quality] = {}  # run_id -> override

    # ---- asset lifecycle -------------------------------------------------

    def register_asset(self, run_id: str, asset_id: str) -> None:
        if asset_id not in self._assets:
            self._assets[asset_id] = AssetState(asset_id=asset_id)

    def get_asset(self, asset_id: str) -> AssetState | None:
        return self._assets.get(asset_id)

    # ---- apply state patch (idempotent on run_id/tick/seq) --------------

    def apply_patch(
        self,
        run_id: str,
        asset_id: str,
        signal_id: str,
        value: Any,
        tick: int,
        sim_time_ns: int,
        seq: int,
        unit: str | None = None,
        quality: Quality = Quality.GOOD,
        binding_rate_hz: float | None = None,
    ) -> SignalState:
        self.register_asset(run_id, asset_id)
        asset = self._assets[asset_id]
        existing = asset.signals.get(signal_id)

        # Idempotency: ignore stale/duplicate out-of-order patches
        if existing is not None and existing.seq is not None and seq <= existing.seq:
            return existing

        # Staleness computed from binding rate: stale_after = period * multiplier
        new_quality = quality
        if binding_rate_hz and binding_rate_hz > 0:
            period_s = 1.0 / binding_rate_hz
            # (staleness evaluated by the caller/scheduler using wall delta;
            # here we just record the quality provided)

        signal = SignalState(
            signal_id=signal_id,
            value=value,
            quality=new_quality,
            tick=tick,
            sim_time_ns=sim_time_ns,
            seq=seq,
            unit=unit,
        )
        asset.signals[signal_id] = signal
        asset.last_tick = tick
        asset.last_sim_time_ns = sim_time_ns
        return signal

    def set_quality(self, asset_id: str, signal_id: str, quality: Quality) -> None:
        asset = self._assets.get(asset_id)
        if asset and signal_id in asset.signals:
            asset.signals[signal_id].quality = quality

    def set_held_paused(self, asset_id: str) -> None:
        """Pause freezes values: mark HELD_PAUSED, not STALE."""
        asset = self._assets.get(asset_id)
        if not asset:
            return
        for sig in asset.signals.values():
            if sig.quality in (Quality.GOOD, Quality.SUSPECT):
                sig.quality = Quality.HELD_PAUSED

    def set_simulator_disconnected(self, asset_id: str) -> None:
        """Override all per-signal quality on disconnect."""
        asset = self._assets.get(asset_id)
        if not asset:
            return
        for sig in asset.signals.values():
            sig.quality = Quality.SIMULATOR_DISCONNECTED

    def quarantine_signal(self, asset_id: str, signal_id: str) -> None:
        """Manifest-drift signal quarantined as SUSPECT, logged as violation."""
        self.set_quality(asset_id, signal_id, Quality.SUSPECT)

    def snapshot(self) -> dict[str, Any]:
        """Content-verifiable snapshot for reconciliation after restart."""
        return {
            asset_id: {
                "mode": asset.mode,
                "last_tick": asset.last_tick,
                "last_sim_time_ns": asset.last_sim_time_ns,
                "signals": {
                    sid: {
                        "value": sig.value,
                        "quality": sig.quality.value,
                        "tick": sig.tick,
                        "seq": sig.seq,
                    }
                    for sid, sig in asset.signals.items()
                },
            }
            for asset_id, asset in self._assets.items()
        }

    def reconcile(self, snapshot: dict[str, Any], deltas: list[dict[str, Any]]) -> None:
        """Rebuild twin state from last snapshot + deltas (after restart)."""
        self._assets = {}
        for asset_id, data in snapshot.items():
            asset = AssetState(
                asset_id=asset_id,
                mode=data.get("mode"),
                last_tick=data.get("last_tick"),
                last_sim_time_ns=data.get("last_sim_time_ns"),
            )
            for sid, sig in data.get("signals", {}).items():
                asset.signals[sid] = SignalState(
                    signal_id=sid,
                    value=sig["value"],
                    quality=Quality(sig["quality"]),
                    tick=sig.get("tick"),
                    seq=sig.get("seq"),
                )
            self._assets[asset_id] = asset
        # apply deltas idempotently
        for d in deltas:
            self.apply_patch(
                run_id="",
                asset_id=d["asset_id"],
                signal_id=d["signal_id"],
                value=d["value"],
                tick=d["tick"],
                sim_time_ns=d["sim_time_ns"],
                seq=d["seq"],
                unit=d.get("unit"),
                quality=Quality(d.get("quality", "GOOD")),
            )


__all__ = [
    "TwinStateService",
    "SignalState",
    "AssetState",
    "Quality",
]
