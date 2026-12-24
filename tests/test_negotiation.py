"""Tests for SIM-11A: Simulator discovery, negotiation, calibration."""

from digital_twin.manifests.schema import (
    CapabilityManifest, Signal, SimulatorIdentity,
)
from digital_twin.negotiation.service import (
    NegotiationService, CapabilityQuery, SubscriptionProposal,
    BindingContract, NegotiationError,
)


def test_validation_rejects_true_state_visible_to_operator():
    ns = NegotiationService()
    manifest = CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="test", pack_id="test",
            simulator_version="1.0.0", build_hash="abc"
        ),
        signals=[
            Signal(
                signal_id="test.true_state",
                component_ref="c",
                unit="degC",
                classification="true",
                visibility_by_role=["operator", "engineer"],  # operator forbidden
            )
        ],
    )
    q = CapabilityQuery(required_signal_classes=["true"])
    try:
        ns.validate_manifest(manifest, q)
        assert False, "should have raised ROLE_FORBIDDEN_SIGNAL"
    except NegotiationError as e:
        assert e.code == "ROLE_FORBIDDEN_SIGNAL"


def test_validation_passes_for_conforming_manifest():
    ns = NegotiationService()
    manifest = CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="test", pack_id="test",
            simulator_version="1.0.0", build_hash="abc"
        ),
        signals=[
            Signal(
                signal_id="test.observed",
                component_ref="c",
                unit="m",
                classification="observed",
                visibility_by_role=["operator"],
                native_rate_tick_divisor=10,
            )
        ],
    )
    q = CapabilityQuery()
    ns.validate_manifest(manifest, q)
    assert ns.state == "VALIDATED"


def test_proposal_and_binding():
    ns = NegotiationService()
    manifest = CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="test", pack_id="test",
            simulator_version="1.0.0", build_hash="abc"
        ),
        signals=[
            Signal(
                signal_id="test.sig1",
                component_ref="c",
                unit="m",
                classification="observed",
                visibility_by_role=["operator"],
                native_rate_tick_divisor=10,
            )
        ],
    )
    ns.manifest = manifest
    ns.state = "VALIDATED"

    prop = SubscriptionProposal(
        signal_ids=["test.sig1"],
        per_signal_rate_hz={"test.sig1": 1.0},
        unit_mode="canonical",
        snapshot_interval_ticks=100,
        command_subset=[],
        buffer_ticks=10,
        backpressure_policy="latest_wins",
    )
    binding = ns.propose_subscription(prop)
    assert isinstance(binding, BindingContract)
    assert binding.binding_id is not None
    assert binding.manifest_hash == manifest.compute_manifest_hash()
    assert ns.state == "PROVISIONAL_TEMPLATE"


def test_rate_exceeds_budget_rejected():
    ns = NegotiationService(max_aggregate_rate_hz=0.5)
    manifest = CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="test", pack_id="test",
            simulator_version="1.0.0", build_hash="abc"
        ),
        signals=[
            Signal(
                signal_id="test.sig1",
                component_ref="c",
                unit="m",
                classification="observed",
                visibility_by_role=["operator"],
                native_rate_tick_divisor=1,  # native rate 1 Hz
            )
        ],
    )
    ns.manifest = manifest
    ns.state = "VALIDATED"

    prop = SubscriptionProposal(
        signal_ids=["test.sig1"],
        per_signal_rate_hz={"test.sig1": 1.0},  # capped to 1.0 native > 0.5 budget
        unit_mode="canonical",
        snapshot_interval_ticks=100,
        command_subset=[],
        buffer_ticks=10,
        backpressure_policy="latest_wins",
    )
    try:
        ns.propose_subscription(prop)
        assert False, "should have raised RATE_EXCEEDS_BUDGET"
    except NegotiationError as e:
        assert e.code == "RATE_EXCEEDS_BUDGET"


def test_calibration_failed_transitions_to_failed():
    ns = NegotiationService()
    ns.state = "PROVISIONAL_TEMPLATE"
    report = type("R", (), {
        "passed": False, "probe_scenario": "test", "probe_seed": 1,
    })()
    try:
        ns.calibrate(report)
        assert False, "should have raised CALIBRATION_FAILED"
    except NegotiationError as e:
        assert e.code == "CALIBRATION_FAILED"
    assert ns.state == "FAILED"


def test_calibration_passed_transitions_to_bound():
    ns = NegotiationService()
    manifest = CapabilityManifest(
        simulator=SimulatorIdentity(
            simulator_id="test", pack_id="test",
            simulator_version="1.0.0", build_hash="abc"
        ),
    )
    ns.manifest = manifest
    ns.state = "PROVISIONAL_TEMPLATE"
    # Set a binding first (as propose_subscription would)
    ns.binding = BindingContract(
        binding_id="test-binding",
        manifest_hash=manifest.compute_manifest_hash(),
        plan={},
        validated_at_tick=0,
    )
    report = type("R", (), {
        "passed": True, "probe_scenario": "test", "probe_seed": 42,
    })()
    binding = ns.calibrate(report)
    assert ns.state == "BOUND"
    assert isinstance(binding, BindingContract)


def test_error_codes_defined():
    from digital_twin.negotiation.service import NEGOTIATION_ERROR_CODES
    assert "UNIT_MISMATCH" in NEGOTIATION_ERROR_CODES
    assert "ROLE_FORBIDDEN_SIGNAL" in NEGOTIATION_ERROR_CODES
    assert "CALIBRATION_FAILED" in NEGOTIATION_ERROR_CODES
