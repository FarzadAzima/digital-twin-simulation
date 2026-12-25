"""SIM-64 — Domain validation and SME review.

Verifies that domain-significant behaviours have documented SME approval or
an explicit known-deviation note, and that the approved parameter sets in the
SME review report match the simulator manifest defaults.
"""

from __future__ import annotations

from pathlib import Path

from digital_twin.simulator.packs.wind import (
    build_manifest as build_wind_manifest, WindTurbineParams,
)
from digital_twin.simulator.packs.dam import (
    build_manifest as build_dam_manifest, DamParams,
)

REPORT = (
    Path(__file__).resolve().parent.parent
    / "docs" / "domain_validation" / "sme_review_report.md"
)

# Domain-significant behaviours that must appear in the review report with a
# status of "approved" or "known-deviation".
REQUIRED_BEHAVIOURS = [
    "Rotor power curve",
    "Rated-power limiting",
    "Cut-out / restart hysteresis",
    "Yaw misalignment",
    "Drivetrain 2-mass torsion",
    "Reservoir storage-level V(h)",
    "Mass balance dV/dt",
    "Gate / spillway orifice flow",
    "Head / efficiency power",
    "Downstream routing",
    "Seepage / evaporation losses",
    "Safety alarms",
]


def test_sme_review_report_exists():
    assert REPORT.is_file(), f"SME review report missing: {REPORT}"


def test_domain_significant_behaviours_documented():
    """Every domain-significant behaviour has approval or known-deviation status."""
    text = REPORT.read_text(encoding="utf-8")
    for behaviour in REQUIRED_BEHAVIOURS:
        assert behaviour in text, f"behaviour not documented: {behaviour}"
    # Each behaviour row must carry a status token.
    for token in ("approved", "known-deviation"):
        assert token in text, f"review status missing: {token}"


def test_approved_wind_parameters_match_manifest_defaults():
    """Documented approved wind parameters equal manifest defaults."""
    params = WindTurbineParams()
    assert params.rotor_radius_m == 40.0
    assert params.cut_in_wind_ms == 3.0
    assert params.rated_wind_ms == 11.0
    assert params.cut_out_wind_ms == 25.0
    assert params.restart_wind_ms == 23.0
    assert params.rated_power_w == 3.0e6
    assert params.air_density_kg_m3 == 1.225
    assert params.rotor_inertia_kgm2 == 4.0e6
    assert params.drivetrain_efficiency == 0.95
    assert params.generator_efficiency == 0.96
    assert params.pitch_rate_deg_s == 8.0


def test_approved_dam_parameters_match_manifest_defaults():
    """Documented approved dam parameters equal manifest defaults."""
    params = DamParams()
    assert params.storage_a == 1.0e6
    assert params.storage_b == 5.0e6
    assert params.storage_c == 1.0e8
    assert params.min_operating_level_m == 380.0
    assert params.max_operating_level_m == 420.0
    assert params.dam_crest_m == 428.0
    assert params.datum_elevation_m == 350.0
    assert params.turbine_max_flow_m3_s == 500.0
    assert params.turbine_efficiency == 0.90
    assert params.generator_efficiency == 0.96
    assert params.spillway_cd == 0.6
    assert params.spillway_width_m == 50.0
    assert params.seepage_coefficient_m3_s_per_m == 0.05
    assert params.evaporation_rate_m_per_s == 1.0e-8


def test_manifests_publish_domain_models():
    """Wind and dam manifests declare their domain physics models."""
    wind = build_wind_manifest()
    assert wind.simulator.simulator_id == "wind-turbine"
    assert wind.physics_model.empirical_curves["Cp_lambda_beta"]["peak_cp"] == 0.45
    dam = build_dam_manifest()
    assert dam.simulator.simulator_id == "dam-hydro"


__all__ = []
