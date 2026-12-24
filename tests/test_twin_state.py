"""Tests for SIM-32: Twin state service with quality/staleness."""

from digital_twin.twin.state import TwinStateService, SignalState, Quality


def test_apply_patch_idempotent_on_seq():
    ts = TwinStateService()
    ts.apply_patch("run1", "a1", "sig1", 1.0, 10, 1000, 5, unit="m", quality=Quality.GOOD)
    sig = ts.get_asset("a1").signals["sig1"]
    assert sig.seq == 5
    assert sig.value == 1.0

    # Re-applying with same or lower seq should be ignored (idempotent)
    ts.apply_patch("run1", "a1", "sig1", 999.0, 10, 1000, 5, unit="m", quality=Quality.GOOD)
    sig = ts.get_asset("a1").signals["sig1"]
    assert sig.value == 1.0, "duplicate seq should not overwrite"

    # Higher seq should overwrite
    ts.apply_patch("run1", "a1", "sig1", 42.0, 11, 1100, 6, unit="m", quality=Quality.GOOD)
    sig = ts.get_asset("a1").signals["sig1"]
    assert sig.value == 42.0
    assert sig.seq == 6


def test_held_paused_not_stale():
    ts = TwinStateService()
    ts.apply_patch("run1", "a1", "sig1", 1.0, 10, 1000, 1, unit="m", quality=Quality.GOOD)
    ts.set_held_paused("a1")
    sig = ts.get_asset("a1").signals["sig1"]
    assert sig.quality == Quality.HELD_PAUSED, "paused should be HELD_PAUSED not STALE"


def test_simulator_disconnected_overrides_all():
    ts = TwinStateService()
    ts.apply_patch("run1", "a1", "sig1", 1.0, 10, 1000, 1, unit="m", quality=Quality.GOOD)
    ts.apply_patch("run1", "a1", "sig2", 2.0, 10, 1000, 2, unit="m", quality=Quality.GOOD)
    ts.set_simulator_disconnected("a1")
    asset = ts.get_asset("a1")
    assert asset.signals["sig1"].quality == Quality.SIMULATOR_DISCONNECTED
    assert asset.signals["sig2"].quality == Quality.SIMULATOR_DISCONNECTED


def test_quarantine_signal():
    ts = TwinStateService()
    ts.apply_patch("run1", "a1", "sig1", 1.0, 10, 1000, 1, unit="m", quality=Quality.GOOD)
    ts.quarantine_signal("a1", "sig1")
    sig = ts.get_asset("a1").signals["sig1"]
    assert sig.quality == Quality.SUSPECT


def test_snapshot_and_reconcile():
    ts = TwinStateService()
    ts.apply_patch("run1", "a1", "sig1", 1.0, 10, 1000, 1, unit="m", quality=Quality.GOOD)
    snap = ts.snapshot()
    assert "a1" in snap

    ts2 = TwinStateService()
    ts2.reconcile(snap, [])
    sig = ts2.get_asset("a1").signals["sig1"]
    assert sig.value == 1.0
    assert sig.quality == Quality.GOOD
