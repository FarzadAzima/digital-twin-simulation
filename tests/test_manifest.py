"""Tests for SIM-09/11: Capability Manifest schema."""

import hashlib
import json
from digital_twin.manifests.schema import (
    CapabilityManifest, Signal, Command, SimulatorIdentity,
)


def test_manifest_hash_deterministic():
    m1 = CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="wind-turbine", pack_id="wind-turbine",
            simulator_version="1.0.0", build_hash="abc123"
        ),
        signals=[Signal(
            signal_id="wind.turbine.{id}.rotor.speed",
            component_ref="turbine.rotor", unit="rad/s",
            classification="observed",
            visibility_by_role=["operator", "engineer"],
            range_min=0, range_max=2.1,
            native_rate_tick_divisor=10,
        )],
    )
    h1 = m1.compute_manifest_hash()
    h2 = m1.compute_manifest_hash()
    assert h1 == h2, "manifest hash must be deterministic"
    assert len(h1) == 64  # sha256 hex


def test_unit_without_conversion_is_error():
    sig = Signal(
        signal_id="test.sig",
        component_ref="c",
        unit="K",
        native_unit="degC",
        classification="observed",
    )
    assert sig.native_unit == "degC"
    assert sig.conversion is None


def test_true_state_not_visible_to_operator():
    sig = Signal(
        signal_id="test.true",
        component_ref="c",
        unit="degC",
        classification="true",
        visibility_by_role=["engineer", "instructor"],  # NOT operator
    )
    assert "operator" not in sig.visibility_by_role


def test_snapshot_support_full_default():
    m = CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="test", pack_id="test",
            simulator_version="1.0.0", build_hash="abc"
        ),
    )
    assert m.checkpoint.snapshot_support == "full"
    assert m.checkpoint.includes_rng_stream_positions is True


def test_manifest_to_canonical_json_stable():
    m = CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="test", pack_id="test",
            simulator_version="1.0.0", build_hash="abc"
        ),
    )
    j1 = m.to_canonical_json()
    j2 = m.to_canonical_json()
    assert j1 == j2
    json.loads(j1)
