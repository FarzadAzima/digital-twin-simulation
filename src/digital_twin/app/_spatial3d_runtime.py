"""Lazy 3D runtime marker (SIM-53 gated spike hook).

`Spatial3D._load_runtime` imports this module when 3D is enabled. Its mere
presence makes the 3D scene description available (`available=True`); the
scene is a serialisable instanced-mesh description (per-kind groups with
per-instance position/rotation/colour/opacity), consumable by any renderer
(WebGL/Three.js front-end, offline renderer, or inspection tooling). There
may be no WebGL context in headless use — the scene dict is the deliverable,
with the 2D schematic as the always-available fallback.
"""

RUNTIME_AVAILABLE = True
RUNTIME_KIND = "scene-graph-json"
