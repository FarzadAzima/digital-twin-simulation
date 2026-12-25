"""Optional 3D runtime for the spatial layer (SIM-53B gated spike).

This module is lazily imported by :class:`digital_twin.app.spatial.Spatial3D`
and exists to satisfy the documented gate:

  * SIM-53A (2D/GIS core) is implemented and cursor-bound in
    ``digital_twin/app/spatial.py``.
  * This runtime adds the *3D-only* capabilities the gate asks for: LOD
    level-of-detail selection and InstancedMesh grouping (many components of
    one kind drawn as a single instance buffer with per-instance transforms),
    rendered from the SAME twin store / timeline cursor as the 2D views.

Design rules honoured (protocol §5.4 / DEC-14 / DEC-15):
  * No own state and no own clock — every value is resolved at
    ``cursorT`` by the shared :class:`SpatialEngine`.
  * Lazy-loaded, optional, dependency-free: importing this module must never
    break the 2D path, and the 2D schematic/GIS remain the full fallback.
  * The output is a serialisable scene description (a scene graph for a
    WebGL/three.js frontend) — the twin never renders pixels itself.

Scene graph model (small, three.js-compatible):

  Scene
   └── InstancedMesh(kind)          one per component kind
        ├── geometry_hint           'box' | 'cylinder' | 'sphere'
        ├── lod                      current level of detail
        └── instances[]             per-instance transform + style
             ├── position  [x, y, z]
             ├── rotation  degrees about Z (yaw)
             ├── scale     uniform
             ├── colour    '#RRGGBB'
             └── opacity   0..1
"""

from __future__ import annotations

from typing import Any, Literal

__all__ = [
    "RUNTIME_VERSION",
    "GEOMETRY_HINTS",
    "SceneBuilder",
    "build_scene",
    "runtime_info",
]

# Version of this 3D runtime (semver). Bump on scene-graph schema changes.
RUNTIME_VERSION = "1.0.0"

# Per-kind geometry hints a WebGL frontend may map to simple primitives.
GEOMETRY_HINTS: dict[str, str] = {
    "turbine": "cylinder",      # tower + rotating rotor group
    "dam": "box",
    "gate": "box",
    "sensor": "sphere",
    "substation": "box",
}

LOD = Literal["low", "medium", "high"]

# Per-LOD detail multipliers (relative instance detail, e.g. segment counts).
_LOD_DETAIL = {"low": 0.5, "medium": 1.0, "high": 2.0}


def runtime_info() -> dict[str, Any]:
    """Machine-readable runtime identity (used by Spatial3D.available)."""
    return {
        "runtime": "spatial3d",
        "version": RUNTIME_VERSION,
        "instanced_mesh": True,
        "lod_levels": sorted(_LOD_DETAIL),
        "own_state": False,          # cursor-bound only
        "own_clock": False,
        "fallback": "2d",
    }


class SceneBuilder:
    """Builds a serialisable 3D scene graph from resolved component instances.

    Instances are grouped per component kind into InstancedMesh entries so a
    frontend draws N components of one kind with a single draw call and
    per-instance matrices. All values come from the SpatialEngine resolution
    at cursorT — the builder adds nothing and invents nothing.
    """

    def __init__(self, lod: LOD = "medium") -> None:
        if lod not in _LOD_DETAIL:
            raise ValueError(f"unknown LOD level: {lod}")
        self._lod = lod

    @property
    def lod(self) -> LOD:
        return self._lod

    def set_lod(self, lod: LOD) -> "SceneBuilder":
        """Set the LOD level; returns self for chaining."""
        if lod not in _LOD_DETAIL:
            raise ValueError(f"unknown LOD level: {lod}")
        self._lod = lod
        return self

    def build(
        self,
        instances: list[dict[str, Any]],
        *,
        tick: int,
        sim_time_ns: int,
    ) -> dict[str, Any]:
        """Group resolved instances into per-kind InstancedMesh buffers."""
        groups: dict[str, list[dict[str, Any]]] = {}
        for inst in instances:
            kind = str(inst.get("kind", "unknown"))
            groups.setdefault(kind, []).append(
                {
                    "component_id": inst.get("component_id"),
                    "position": [
                        float(inst.get("x", 0.0)),
                        float(inst.get("z", 0.0)),   # 3D up-axis
                        float(inst.get("y", 0.0)),
                    ],
                    "rotation_deg": float(
                        inst.get("transform", {}).get("rotation", 0.0)
                    ),
                    "scale": float(inst.get("transform", {}).get("scale", 1.0)),
                    "colour": inst.get("transform", {}).get("colour"),
                    "opacity": float(inst.get("transform", {}).get("opacity", 1.0)),
                    "label": inst.get("transform", {}).get("label"),
                }
            )

        return {
            "type": "scene3d",
            "runtime": "spatial3d",
            "runtime_version": RUNTIME_VERSION,
            "available": True,
            "lod": self._lod,
            "detail": _LOD_DETAIL[self._lod],
            "tick": tick,
            "sim_time_ns": sim_time_ns,
            "geometry_hints": GEOMETRY_HINTS,
            "instanced_meshes": [
                {
                    "kind": kind,
                    "geometry_hint": GEOMETRY_HINTS.get(kind, "box"),
                    "instance_count": len(items),
                    "instances": items,
                }
                for kind, items in sorted(groups.items())
            ],
        }


def build_scene(
    instances: list[dict[str, Any]],
    *,
    tick: int,
    sim_time_ns: int,
    lod: LOD = "medium",
) -> dict[str, Any]:
    """Convenience functional API matching Spatial3D.render_scene()."""
    return SceneBuilder(lod=lod).build(instances, tick=tick, sim_time_ns=sim_time_ns)
