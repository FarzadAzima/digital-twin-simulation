"""Tests for the optional 3D runtime (SIM-53B gated spike).

Verifies:
- SceneBuilder groups instances per kind into InstancedMesh entries
- LOD levels are validated and applied
- runtime_info() reports no own state / no own clock (cursor-bound only)
- Geometry hints cover the known component kinds
"""

from __future__ import annotations

import pytest

from digital_twin.app._spatial3d_runtime import (
    GEOMETRY_HINTS,
    RUNTIME_VERSION,
    SceneBuilder,
    build_scene,
    runtime_info,
)


def _instances() -> list[dict]:
    return [
        {"component_id": "t00", "kind": "turbine", "x": 10, "y": 20, "z": 0,
         "transform": {"rotation": 12.0, "scale": 1.1, "colour": "#4caf50",
                       "opacity": 1.0, "label": "T00 1.20 MW"}},
        {"component_id": "t01", "kind": "turbine", "x": 30, "y": 20, "z": 0,
         "transform": {"rotation": 0.0, "scale": 1.0, "colour": None,
                       "opacity": 0.5, "label": None}},
        {"component_id": "d00", "kind": "dam", "x": 60, "y": 40, "z": 0,
         "transform": {"rotation": 0.0, "scale": 2.0, "colour": "#1976d2",
                       "opacity": 1.0, "label": "Dam A 401.2 m"}},
    ]


def test_runtime_info_cursor_bound_no_own_state_or_clock():
    info = runtime_info()
    assert info["runtime"] == "spatial3d"
    assert info["version"] == RUNTIME_VERSION
    assert info["instanced_mesh"] is True
    assert info["own_state"] is False, "3D must not maintain its own state"
    assert info["own_clock"] is False, "3D must not maintain its own clock"
    assert info["fallback"] == "2d"
    assert set(info["lod_levels"]) == {"low", "medium", "high"}


def test_geometry_hints_cover_known_kinds():
    for kind in ("turbine", "dam", "gate", "sensor", "substation"):
        assert kind in GEOMETRY_HINTS
        assert GEOMETRY_HINTS[kind] in ("box", "cylinder", "sphere")


def test_scene_builder_groups_per_kind_instanced_mesh():
    scene = SceneBuilder().build(_instances(), tick=42, sim_time_ns=42_000_000_000)
    assert scene["type"] == "scene3d"
    assert scene["available"] is True
    assert scene["tick"] == 42
    assert scene["sim_time_ns"] == 42_000_000_000
    meshes = {m["kind"]: m for m in scene["instanced_meshes"]}
    assert set(meshes) == {"turbine", "dam"}
    assert meshes["turbine"]["instance_count"] == 2
    assert meshes["dam"]["instance_count"] == 1
    assert meshes["turbine"]["geometry_hint"] == "cylinder"
    assert meshes["dam"]["geometry_hint"] == "box"


def test_scene_builder_per_instance_transforms_preserved():
    scene = build_scene(_instances(), tick=7, sim_time_ns=7_000_000_000)
    t00 = next(i for m in scene["instanced_meshes"] if m["kind"] == "turbine"
               for i in m["instances"] if i["component_id"] == "t00")
    assert t00["position"] == [10, 0, 20]      # y,z swapped into 3D up-axis
    assert t00["rotation_deg"] == 12.0
    assert t00["scale"] == 1.1
    assert t00["colour"] == "#4caf50"
    assert t00["label"] == "T00 1.20 MW"


def test_scene_builder_lod_validation_and_levels():
    with pytest.raises(ValueError):
        SceneBuilder(lod="ultra")
    builder = SceneBuilder(lod="low")
    assert builder.lod == "low"
    assert builder.set_lod("high") is builder    # chainable
    assert builder.lod == "high"
    scene = builder.build(_instances(), tick=1, sim_time_ns=1_000_000_000)
    assert scene["lod"] == "high"
    assert scene["detail"] == 2.0


def test_lazy_runtime_activates_spatial3d_availability():
    """Spatial3D.enabled + importable runtime => available, cursor-bound scene."""
    from digital_twin.app.spatial import Spatial3D, SpatialEngine, SpatialRegistry

    class FakeController:
        tick = 5
        sim_time_ns = 5_000_000_000
        view = "scene3d"

    engine = SpatialEngine(controller=FakeController(),
                           registry=SpatialRegistry())
    s3d = Spatial3D(engine, enabled=False)
    assert s3d.available is False

    s3d.enable()
    assert s3d.available is True
    scene = s3d.render_scene()
    assert scene["available"] is True
    assert scene["runtime"] == "spatial3d"
    assert scene["tick"] == 5, "scene must resolve at the shared cursor tick"
    assert "fallback" not in scene, "available scene must not carry a 2D fallback"


def test_spatial3d_disabled_returns_2d_fallback():
    from digital_twin.app.spatial import Spatial3D, SpatialEngine, SpatialRegistry

    class FakeController:
        tick = 1
        sim_time_ns = 1_000_000_000
        view = "schematic"

    engine = SpatialEngine(controller=FakeController(),
                           registry=SpatialRegistry())
    s3d = Spatial3D(engine, enabled=False)
    scene = s3d.render_scene()
    assert scene["available"] is False
    assert scene["fallback"] == "2d", "2D remains the full fallback path"


__all__ = []
