"""Optional 2D/3D/GIS visualisation (SIM-53).

2D SVG schematics and GIS map core deliverable:

* Static topology (component positions are fixed) with *dynamic transforms only*
  — the layout never changes at runtime; only visual properties (rotation,
  scale, colour, opacity, label) are driven by the twin.
* Object binding by ``componentId`` to the shared twin store / timeline cursor.
* 3D as an optional gated spike: lazy loading, LOD levels and InstancedMesh
  concepts, with a full 2D fallback when 3D is unavailable or disabled.
* Spatial state matches the twin at ``cursorT`` in both live and replay — the
  engine reads exclusively from the :class:`TimelineController` cursor, so the
  schematic, map and KPI views all render identical state at the same
  simulation time.

The module is dependency-injected and never simulates physics. It consumes a
:class:`TimelineController` (providing the cursor tick) and a
:class:`TimeStore` (providing signal values at or before a tick), both defined
structurally so the engine is easy to unit test with fakes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Protocol, runtime_checkable
import html
import math

__all__ = [
    "SpatialView",
    "ComponentDef",
    "ComponentInstance",
    "DynamicTransform",
    "SignalBinding",
    "Viewport",
    "SpatialRegistry",
    "SpatialEngine",
    "SchematicRenderer",
    "GISMapRenderer",
    "Spatial3D",
    "SpatialSession",
    "SpatialError",
]

# ---------------------------------------------------------------------------
# Modes / constants
# ---------------------------------------------------------------------------

SpatialView = Literal["schematic", "gis", "scene3d"]

LOD_LEVELS = ("low", "medium", "high")


class SpatialError(Exception):
    """Raised for invalid spatial operations."""


# ---------------------------------------------------------------------------
# Structural dependencies (dependency injection)
# ---------------------------------------------------------------------------


@runtime_checkable
class TimeStore(Protocol):
    """Read-only historical twin store (same structural shape as SIM-52)."""

    def value_at(self, signal_id: str, tick: int) -> Any | None:  # pragma: no cover
        ...

    def events_in_range(self, tick_from: int, tick_to: int) -> list[Any]:  # pragma: no cover
        ...


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ComponentDef:
    """Static definition of a visual component (topology — never changes)."""

    component_id: str
    kind: str  # e.g. "turbine", "dam", "gate", "sensor", "substation"
    x: float  # schematic x (or GIS lon when lat/lon given)
    y: float  # schematic y (or GIS lat when lat/lon given)
    z: float = 0.0
    lon: float | None = None  # GIS longitude
    lat: float | None = None  # GIS latitude
    label: str | None = None
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SignalBinding:
    """Binds a visual property to a twin signal resolved at cursorT.

    ``signal_id`` is read from the store at the cursor tick. ``transform`` is
    an optional callable ``(value) -> Any`` that maps the raw signal to the
    visual property; when absent the raw value is used.
    """

    property: str  # e.g. "rotation", "scale", "colour", "opacity", "label"
    signal_id: str
    transform: Callable[[Any], Any] | None = None
    default: Any = None  # used when no sample exists at/before cursorT


@dataclass(frozen=True)
class DynamicTransform:
    """Resolved dynamic visual transform for one component at cursorT."""

    component_id: str
    rotation: float = 0.0  # degrees
    scale: float = 1.0
    colour: str | None = None  # "#RRGGBB"
    opacity: float = 1.0
    label: str | None = None
    visible: bool = True
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ComponentInstance:
    """One component resolved at cursorT: static topology + dynamic transform."""

    component_id: str
    kind: str
    x: float
    y: float
    z: float
    lon: float | None
    lat: float | None
    transform: DynamicTransform
    resolved_tick: int
    resolved_sim_time_ns: int


@dataclass(frozen=True)
class Viewport:
    """View port for 2D rendering."""

    width: float
    height: float
    origin_x: float = 0.0
    origin_y: float = 0.0
    scale: float = 1.0


# ---------------------------------------------------------------------------
# Spatial registry (static topology)
# ---------------------------------------------------------------------------


class SpatialRegistry:
    """Holds the static component topology.

    Positions (x, y / lon, lat) are fixed at registration — the engine only
    ever applies dynamic transforms, never re-layouts.
    """

    def __init__(self) -> None:
        self._components: dict[str, ComponentDef] = {}

    def register(self, component: ComponentDef) -> None:
        self._components[component.component_id] = component

    def get(self, component_id: str) -> ComponentDef | None:
        return self._components.get(component_id)

    def all(self) -> list[ComponentDef]:
        return list(self._components.values())

    def count(self) -> int:
        return len(self._components)

    def clear(self) -> None:
        self._components.clear()


# ---------------------------------------------------------------------------
# Spatial engine (binds components to the twin cursor)
# ---------------------------------------------------------------------------


class SpatialEngine:
    """Resolves component instances at the timeline cursor tick.

    Reads signal values from the store at or before ``cursor.tick`` (time-travel
    semantics) and applies each component's signal bindings to produce a
    :class:`DynamicTransform`. Because the cursor is the single source of truth,
    the schematic, GIS map and 3D scene all render identical state at the same
    ``cursorT`` in both live and replay.
    """

    def __init__(
        self,
        controller,  # TimelineController (structural, avoids hard import)
        store: TimeStore | None = None,
        registry: SpatialRegistry | None = None,
    ) -> None:
        self._controller = controller
        self._store = store
        self._registry = registry or SpatialRegistry()
        # component_id -> list[SignalBinding]
        self._bindings: dict[str, list[SignalBinding]] = {}

    # ---- registry / binding ------------------------------------------------

    @property
    def registry(self) -> SpatialRegistry:
        return self._registry

    def bind(self, component_id: str, *bindings: SignalBinding) -> None:
        """Bind visual properties of *component_id* to twin signals."""
        self._bindings.setdefault(component_id, []).extend(bindings)

    def clear_bindings(self) -> None:
        self._bindings.clear()

    # ---- resolution --------------------------------------------------------

    def _cursor(self):
        return self._controller

    def _tick(self) -> int:
        return self._cursor().tick

    def resolve_component(self, component_id: str) -> ComponentInstance | None:
        """Resolve one component at the current cursor tick."""
        definition = self._registry.get(component_id)
        if definition is None:
            return None
        tick = self._tick()
        transform = self._resolve_transform(definition, tick)
        return ComponentInstance(
            component_id=definition.component_id,
            kind=definition.kind,
            x=definition.x,
            y=definition.y,
            z=definition.z,
            lon=definition.lon,
            lat=definition.lat,
            transform=transform,
            resolved_tick=tick,
            resolved_sim_time_ns=self._controller.sim_time_ns,
        )

    def resolve_all(self) -> list[ComponentInstance]:
        """Resolve every registered component at the current cursor tick."""
        tick = self._tick()
        instances: list[ComponentInstance] = []
        for definition in self._registry.all():
            transform = self._resolve_transform(definition, tick)
            instances.append(
                ComponentInstance(
                    component_id=definition.component_id,
                    kind=definition.kind,
                    x=definition.x,
                    y=definition.y,
                    z=definition.z,
                    lon=definition.lon,
                    lat=definition.lat,
                    transform=transform,
                    resolved_tick=tick,
                    resolved_sim_time_ns=self._controller.sim_time_ns,
                )
            )
        return instances

    def state_at_cursor(self) -> dict[str, Any]:
        """Serialisable snapshot of spatial state at cursorT (all views)."""
        return {
            "tick": self._tick(),
            "sim_time_ns": self._controller.sim_time_ns,
            "view": getattr(self._controller, "view", "schematic"),
            "components": [
                {
                    "component_id": inst.component_id,
                    "kind": inst.kind,
                    "x": inst.x,
                    "y": inst.y,
                    "z": inst.z,
                    "lon": inst.lon,
                    "lat": inst.lat,
                    "transform": {
                        "rotation": inst.transform.rotation,
                        "scale": inst.transform.scale,
                        "colour": inst.transform.colour,
                        "opacity": inst.transform.opacity,
                        "label": inst.transform.label,
                        "visible": inst.transform.visible,
                    },
                    "properties": inst.transform.properties,
                }
                for inst in self.resolve_all()
            ],
        }

    # ---- internal ----------------------------------------------------------

    def _resolve_transform(self, definition: ComponentDef, tick: int) -> DynamicTransform:
        rotation = 0.0
        scale = 1.0
        colour: str | None = None
        opacity = 1.0
        label = definition.label
        visible = True
        properties: dict[str, Any] = dict(definition.properties)

        for binding in self._bindings.get(definition.component_id, []):
            value = None
            if self._store is not None:
                value = self._store.value_at(binding.signal_id, tick)
            resolved = binding.transform(value) if binding.transform is not None else value
            if resolved is None:
                resolved = binding.default

            prop = binding.property
            if prop == "rotation":
                rotation = float(resolved) if resolved is not None else 0.0
            elif prop == "scale":
                scale = float(resolved) if resolved is not None else 1.0
            elif prop == "colour":
                colour = str(resolved) if resolved is not None else None
            elif prop == "opacity":
                opacity = float(resolved) if resolved is not None else 1.0
            elif prop == "label":
                label = str(resolved) if resolved is not None else definition.label
            elif prop == "visible":
                visible = bool(resolved) if resolved is not None else True
            else:
                properties[prop] = resolved

        return DynamicTransform(
            component_id=definition.component_id,
            rotation=rotation,
            scale=scale,
            colour=colour,
            opacity=opacity,
            label=label,
            visible=visible,
            properties=properties,
        )


# ---------------------------------------------------------------------------
# 2D SVG schematic renderer
# ---------------------------------------------------------------------------


class SchematicRenderer:
    """Renders resolved component instances as a static 2D SVG schematic.

    The layout (x, y) is static; only transform-driven attributes (rotation,
    scale, colour, opacity, label) are dynamic. No layout changes occur at
    runtime.
    """

    COLOURS = {
        "turbine": "#6fa8dc",
        "dam": "#f8cbad",
        "gate": "#ffd966",
        "sensor": "#93c47d",
        "substation": "#bf9000",
    }

    def __init__(self, engine: SpatialEngine, viewport: Viewport | None = None) -> None:
        self._engine = engine
        self._viewport = viewport or Viewport(width=800, height=600)

    def render(self) -> str:
        instances = self._engine.resolve_all()
        parts: list[str] = []
        parts.append(self._svg_header())
        parts.append("<g>")
        for inst in instances:
            if not inst.transform.visible:
                continue
            parts.append(self._render_component(inst))
        parts.append("</g>")
        parts.append("</svg>")
        return "\n".join(parts)

    def render_component(self, component_id: str) -> str | None:
        inst = self._engine.resolve_component(component_id)
        if inst is None:
            return None
        return self._render_component(inst)

    # ---- internal ----------------------------------------------------------

    def _svg_header(self) -> str:
        vp = self._viewport
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{vp.width}" height="{vp.height}" '
            f'viewBox="{vp.origin_x} {vp.origin_y} {vp.width} {vp.height}">'
        )

    def _render_component(self, inst: ComponentInstance) -> str:
        t = inst.transform
        cx = inst.x * self._viewport.scale
        cy = inst.y * self._viewport.scale
        colour = t.colour or self.COLOURS.get(inst.kind, "#cccccc")
        opacity = max(0.0, min(1.0, t.opacity))
        label = html.escape(t.label or inst.component_id)
        size = 36 * t.scale
        rot = f" rotate({t.rotation} {cx} {cy})" if t.rotation else ""
        return (
            f'<g transform="translate({cx} {cy}){rot}" '
            f'opacity="{opacity:.3f}">'
            f'<rect x="{-size/2:.2f}" y="{-size/2:.2f}" width="{size:.2f}" '
            f'height="{size:.2f}" fill="{colour}" stroke="#333333" '
            f'stroke-width="2" data-component-id="{html.escape(inst.component_id)}"/>'
            f'<text x="0" y="{size/2 + 14:.2f}" text-anchor="middle" '
            f'font-size="12" fill="#222222">{label}</text>'
            f'</g>'
        )


# ---------------------------------------------------------------------------
# GIS map renderer
# ---------------------------------------------------------------------------


class GISMapRenderer:
    """Renders resolved component instances as a GIS map description.

    Components with ``lat``/``lon`` are placed geographically; components
    without geo coordinates fall back to their schematic (x, y) position.
    Output is a serialisable GeoJSON-like structure plus per-marker dynamic
    styling driven by the twin at cursorT.
    """

    def __init__(self, engine: SpatialEngine) -> None:
        self._engine = engine

    def render(self) -> dict[str, Any]:
        instances = self._engine.resolve_all()
        features: list[dict[str, Any]] = []
        for inst in instances:
            if not inst.transform.visible:
                continue
            lon = inst.lon if inst.lon is not None else inst.x
            lat = inst.lat if inst.lat is not None else inst.y
            t = inst.transform
            features.append(
                {
                    "type": "Feature",
                    "component_id": inst.component_id,
                    "kind": inst.kind,
                    "geometry": {
                        "type": "Point",
                        "coordinates": [lon, lat, inst.z],
                    },
                    "properties": {
                        "label": t.label or inst.component_id,
                        "colour": t.colour,
                        "opacity": t.opacity,
                        "scale": t.scale,
                        "resolved_tick": inst.resolved_tick,
                        "resolved_sim_time_ns": inst.resolved_sim_time_ns,
                    },
                }
            )
        return {
            "type": "FeatureCollection",
            "tick": self._engine._tick(),
            "sim_time_ns": self._engine._controller.sim_time_ns,
            "features": features,
        }


# ---------------------------------------------------------------------------
# Optional 3D (gated spike)
# ---------------------------------------------------------------------------


class Spatial3D:
    """Optional 3D visualisation spike.

    Gated behind an explicit ``enabled`` flag. When enabled, attempts lazy
    loading of a 3D runtime; when that runtime is unavailable (or 3D is
    disabled), the engine falls back to full 2D rendering.

    Concepts modelled:
      * LOD (level-of-detail) — "low" | "medium" | "high"
      * InstancedMesh — many components of the same kind drawn as one instance
        buffer with per-instance transforms.
    """

    def __init__(
        self,
        engine: SpatialEngine,
        *,
        enabled: bool = False,
        lod: Literal["low", "medium", "high"] = "medium",
    ) -> None:
        self._engine = engine
        self._enabled = bool(enabled)
        if lod not in LOD_LEVELS:
            raise SpatialError(f"unknown LOD level: {lod}")
        self._lod = lod
        self._runtime = None  # lazy-loaded 3D runtime
        self._attempted_load = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def lod(self) -> str:
        return self._lod

    @property
    def available(self) -> bool:
        """True when 3D is enabled AND a lazy runtime could be loaded."""
        if not self._enabled:
            return False
        return self._load_runtime() is not None

    def enable(self) -> None:
        self._enabled = True

    def disable(self) -> None:
        self._enabled = False

    def set_lod(self, lod: Literal["low", "medium", "high"]) -> None:
        if lod not in LOD_LEVELS:
            raise SpatialError(f"unknown LOD level: {lod}")
        self._lod = lod

    def render_scene(self) -> dict[str, Any]:
        """Produce a serialisable 3D scene description.

        Returns a dict describing InstancedMesh groups (per component kind)
        with per-instance transforms, built by the lazily loaded 3D runtime
        (``_spatial3d_runtime.SceneBuilder``). When 3D is unavailable the
        returned dict carries ``"fallback": "2d"`` so callers can render the
        2D schematic instead. The scene carries no own state or clock — it
        is resolved at the shared cursor tick, identical to the 2D views.
        """
        instances = self._engine.resolve_all()
        if not self.available:  # enabled AND runtime loaded — else full 2D fallback
            return {
                "type": "scene3d",
                "available": False,
                "fallback": "2d",
                "lod": self._lod,
                "tick": self._engine._tick(),
                "sim_time_ns": self._engine._controller.sim_time_ns,
                "instances": [],
            }
        runtime = self._load_runtime()

        # Build the scene via the real runtime (cursor-bound InstancedMeshes).
        serialised = [
            {
                "component_id": inst.component_id,
                "kind": inst.kind,
                "x": inst.x,
                "y": inst.y,
                "z": inst.z,
                "transform": {
                    "rotation": inst.transform.rotation,
                    "scale": inst.transform.scale,
                    "colour": inst.transform.colour,
                    "opacity": inst.transform.opacity,
                    "label": inst.transform.label,
                },
            }
            for inst in instances
        ]
        return runtime["builder"].set_lod(self._lod).build(
            serialised,
            tick=self._engine._tick(),
            sim_time_ns=self._engine._controller.sim_time_ns,
        )

    def _load_runtime(self):  # pragma: no cover - lazy import shim
        """Lazy-load the 3D runtime (imported only when 3D is requested).

        Returns a dict ``{"info": ..., "builder": SceneBuilder}`` when the
        optional ``_spatial3d_runtime`` module imports cleanly, otherwise
        None so the full 2D path remains the default.
        """
        if self._attempted_load:
            return self._runtime
        self._attempted_load = True
        try:  # lazy import — optional, must never break the 2D path
            from digital_twin.app import _spatial3d_runtime

            self._runtime = {
                "info": _spatial3d_runtime.runtime_info(),
                "builder": _spatial3d_runtime.SceneBuilder(),
            }
        except Exception:
            self._runtime = None
        return self._runtime


# ---------------------------------------------------------------------------
# Spatial session (single engine per workspace session)
# ---------------------------------------------------------------------------


class SpatialSession:
    """Guarantees a single :class:`SpatialEngine` per workspace session."""

    _engines: dict[str, SpatialEngine] = {}

    @classmethod
    def get(
        cls,
        session_id: str,
        controller,
        *,
        store: TimeStore | None = None,
        registry: SpatialRegistry | None = None,
        create: bool = True,
    ) -> SpatialEngine | None:
        engine = cls._engines.get(session_id)
        if engine is None:
            if not create:
                return None
            engine = SpatialEngine(
                controller=controller,
                store=store,
                registry=registry,
            )
            cls._engines[session_id] = engine
        return engine

    @classmethod
    def remove(cls, session_id: str) -> None:
        cls._engines.pop(session_id, None)

    @classmethod
    def clear(cls) -> None:
        cls._engines.clear()
