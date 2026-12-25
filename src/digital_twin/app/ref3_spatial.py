"""REF-3 spatial views (extension, 2026-12-25): whole-system 2D + 3D scenes.

Registers the full REF-3 plant as static topology for `SpatialEngine`
(SIM-53) and binds dynamic transforms to ref3 pack signals at the timeline
cursor. Plan-view schematic coordinates are in cm (real REF-3 scale:
vessel R=40, drum orbit R=24 -> drawn x10 for legibility; earth boundary
at 485 cm ECO-2 design point). z carries the axial/3D placement (heads,
liner) for the 3D scene description.

Components: core, 6 control drums (orbit), TC a/b/c, flux a/b/c, vessel
top/bottom heads, vault liner, earth boundary, dose point (1 m beyond
shield), heat-rejection duct (straight-in / bend / plug / out), TEG power
conversion, moderator drain tank, vault heat loop.

Bindings (all read at cursorT):
  drums.rotation      <- ref3.theta_deg
  core.colour/scale   <- ref3.power_fraction (green -> amber -> red)
  dose_point.colour   <- ref3.dose_boundary_uSv_h vs ECO-2 surrogates
                         (0.11 annual / 1.0 hourly uSv/h)
  drain_tank.opacity  <- ref3.inventory_fraction
  duct segments       <- ref3.power_fraction (flow when at power)
  vessel_top.opacity  <- ref3.inventory_fraction (ullage/level proxy)
  tc_a.colour         <- ref3.Tmod_a (>460 K red)
  teg.label           <- ref3.power_fraction as %FP
"""
from __future__ import annotations

import math
from typing import Any

from digital_twin.app.spatial import (
    ComponentDef, SignalBinding, SpatialEngine, SpatialRegistry, Viewport,
)

ORBIT = 240.0  # schematic drum orbit radius (24 cm real, x10)


def _power_colour(v: Any) -> str:
    n = float(v or 0.0)
    if n < 0.05:
        return "#4472c4"
    if n < 0.8:
        return "#70ad47"
    if n < 1.2:
        return "#ffc000"
    return "#c00000"


def _dose_colour(v: Any) -> str:
    d = float(v or 0.0)
    if d <= 0.11:
        return "#70ad47"
    if d <= 1.0:
        return "#ffc000"
    return "#c00000"


def _tc_colour(v: Any) -> str:
    return "#c00000" if float(v or 0.0) > 460.0 else "#93c47d"


def build_ref3_registry() -> SpatialRegistry:
    reg = SpatialRegistry()
    reg.register(ComponentDef("core", "core", 0, 0, 0, label="REF-3 core"))
    for k in range(6):
        a = math.radians(60 * k)
        reg.register(ComponentDef(
            f"drum{k}", "drum", ORBIT * math.cos(a), ORBIT * math.sin(a), 0,
            label=f"drum{k}"))
    reg.register(ComponentDef("tc_a", "sensor", -150, 150, 80, label="TC-A"))
    reg.register(ComponentDef("tc_b", "sensor", 150, 150, 80, label="TC-B"))
    reg.register(ComponentDef("tc_c", "sensor", 0, 210, 80, label="TC-C"))
    reg.register(ComponentDef("flux_a", "sensor", -190, -140, 40, label="flux-A"))
    reg.register(ComponentDef("flux_b", "sensor", 0, -190, 40, label="flux-B"))
    reg.register(ComponentDef("flux_c", "sensor", 190, -140, 40, label="flux-C"))
    reg.register(ComponentDef("vessel_top", "vessel", 0, 430, 300,
                              label="top head (ullage)"))
    reg.register(ComponentDef("vessel_bottom", "vessel", 0, -430, -300,
                              label="bottom head"))
    reg.register(ComponentDef("liner", "liner", -620, 0, 0, label="vault liner"))
    reg.register(ComponentDef("earth", "shield", -760, -320, 0,
                              label="earth 485 cm"))
    reg.register(ComponentDef("dose_point", "dose", 800, 60, 0,
                              label="1 m beyond shield"))
    reg.register(ComponentDef("duct_in", "duct", 420, 200, 120, label="duct in"))
    reg.register(ComponentDef("duct_plug", "duct", 560, 200, 120,
                              label="shield plug"))
    reg.register(ComponentDef("duct_bend", "duct", 620, 330, 120, label="bend"))
    reg.register(ComponentDef("duct_out", "duct", 620, 460, 120, label="duct out"))
    reg.register(ComponentDef("teg", "teg", 800, -240, 0, label="TEG"));
    reg.register(ComponentDef("drain_tank", "tank", -620, -280, -100,
                              label="drain tank"))
    reg.register(ComponentDef("heat_loop", "loop", 320, -360, 60,
                              label="vault heat loop"))
    return reg


def bind_ref3(engine: SpatialEngine) -> SpatialEngine:
    """Attach REF-3 dynamic bindings to an engine (registry pre-loaded)."""
    for k in range(6):
        engine.bind(f"drum{k}", SignalBinding(
            "rotation", "ref3.theta_deg", default=110.0))
    engine.bind("core",
                SignalBinding("colour", "ref3.power_fraction",
                              transform=_power_colour),
                SignalBinding("scale", "ref3.power_fraction",
                              transform=lambda v: 0.8 + 0.4 * min(float(v or 0), 1.5)),
                SignalBinding("label", "ref3.power_fraction",
                              transform=lambda v: f"core {float(v or 0)*100:.0f}%FP"))
    engine.bind("dose_point",
                SignalBinding("colour", "ref3.dose_boundary_uSv_h",
                              transform=_dose_colour),
                SignalBinding("label", "ref3.dose_boundary_uSv_h",
                              transform=lambda v: f"{float(v or 0):.3f} uSv/h"))
    engine.bind("drain_tank", SignalBinding(
        "opacity", "ref3.inventory_fraction",
        transform=lambda v: 0.25 + 0.75 * float(v if v is not None else 1.0)))
    engine.bind("vessel_top", SignalBinding(
        "opacity", "ref3.inventory_fraction",
        transform=lambda v: 0.35 + 0.65 * float(v if v is not None else 1.0)))
    for seg in ("duct_in", "duct_plug", "duct_bend", "duct_out", "heat_loop"):
        engine.bind(seg, SignalBinding(
            "opacity", "ref3.power_fraction",
            transform=lambda v: 0.3 + 0.7 * min(float(v or 0), 1.0)))
    engine.bind("tc_a", SignalBinding(
        "colour", "ref3.Tmod_a", transform=_tc_colour))
    engine.bind("teg", SignalBinding(
        "label", "ref3.power_fraction",
        transform=lambda v: f"TEG {float(v or 0)*100:.0f}%FP"))
    return engine


def build_ref3_engine(controller, store=None) -> SpatialEngine:
    """SpatialEngine pre-loaded with the REF-3 registry and bindings."""
    engine = SpatialEngine(controller, store=store, registry=build_ref3_registry())
    return bind_ref3(engine)


REF3_VIEWPORT = Viewport(width=1700, height=1000, origin_x=-850, origin_y=-500)
