"""Generate a self-contained interactive 3D/2D/GIS spatial export (SIM-53A/53B).

Records a real wind-farm run (wake-coupled turbines, SIM-30) plus a dam
cascade, then renders ONE timeline-cursor-driven HTML page with three panes:

  * 2D SVG schematic  (SchematicRenderer output, transform-only dynamics)
  * GIS mini-map      (GISMapRenderer GeoJSON, offline pure-SVG)
  * 3D scene          (Spatial3D -> _spatial3d_runtime InstancedMesh groups,
                        drawn on a <canvas> with a tiny software renderer —
                        no WebGL/three.js dependency, full 2D fallback)

Every pane re-resolves at the SAME cursor tick: scrub the timeline and all
three views render identical state at that simulation time (SIM-52/53A).

Run from anywhere (no PYTHONPATH needed — the script bootstraps its own
import path relative to the repo checkout):
    python scripts/export_spatial_html.py [out.html]
"""

from __future__ import annotations

import html
import json
import math
import sys
from pathlib import Path

# Bootstrap the import path so this works from any cwd without PYTHONPATH:
# add <repo>/src (this file lives in <repo>/scripts/).
_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC = _REPO_ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from digital_twin.app.spatial import (
    ComponentDef,
    GISMapRenderer,
    SchematicRenderer,
    SignalBinding,
    Spatial3D,
    SpatialEngine,
    SpatialRegistry,
    Viewport,
)
from digital_twin.app.timeline import TimelineController
from digital_twin.simulator.adapter import BoundContext
from digital_twin.simulator.packs.multi_asset import (
    DamCascadeAdapter,
    DamCascadeParams,
    WindFarmAdapter,
    WindFarmParams,
    build_dam_cascade_manifest,
    build_wind_farm_manifest,
)

TICK_NS = 1_000_000_000  # 1 s tick from the farm manifest
N_TICKS = 90


# ---------------------------------------------------------------------------
# Recording store (TimeStore protocol)
# ---------------------------------------------------------------------------


class RecordingStore:
    """In-memory TimeStore: last sample at-or-before the cursor tick wins."""

    def __init__(self) -> None:
        self._samples: dict[str, list[tuple[int, Any]]] = {}
        self._events: list[tuple[int, str, dict]] = []

    def add(self, signal_id: str, tick: int, value) -> None:
        self._samples.setdefault(signal_id, []).append((tick, value))

    def add_event(self, tick: int, event_type: str, payload: dict) -> None:
        self._events.append((tick, event_type, payload))

    # TimeStore protocol ------------------------------------------------------
    def value_at(self, signal_id: str, tick: int):
        best = None
        for t, v in self._samples.get(signal_id, []):
            if t <= tick and (best is None or t > best[0]):
                best = (t, v)
        return None if best is None else best[1]

    def events_in_range(self, tick_from: int, tick_to: int):
        out = []
        for t, etype, payload in self._events:
            if tick_from <= t <= tick_to:
                out.append({"tick": t, "event_type": etype, "payload": payload})
        return out


# ---------------------------------------------------------------------------
# Record a real run: wind farm with wakes + dam cascade
# ---------------------------------------------------------------------------


def record_run() -> tuple[RecordingStore, dict[str, Any]]:
    store = RecordingStore()
    ctx = BoundContext(
        binding_id="export", manifest_hash="export",
        tick_duration_ns=TICK_NS, speed_factor=1.0,
        decimation={}, unit_mode="canonical", buffer_ticks=10,
        snapshot_interval_ticks=None,
    )

    # ---- wind farm (SIM-30, Jensen wake coupling) --------------------------
    farm = WindFarmAdapter(
        build_wind_farm_manifest(), ctx,
        params=WindFarmParams(n_turbines=3, spacing_d=7.0),
    )
    farm.set_asset_id("farm01")
    farm.initialise(seed=11)

    # ---- dam cascade (SIM-30, routing delay) -------------------------------
    cascade = DamCascadeAdapter(
        build_dam_cascade_manifest(), ctx,
        params=DamCascadeParams(n_dams=2, routing_delay_s=10.0),
    )
    cascade.set_asset_id("cascade01")
    cascade.initialise(seed=12)

    wind_schedule = [(0, 6.0), (30, 12.0), (60, 20.0), (80, 27.0)]
    inflow_schedule = [(0, 150.0), (40, 420.0)]

    turbine_meta = []
    for i in range(3):
        turbine_meta.append({
            "component_id": f"t{i:02d}",
            "kind": "turbine",
            "x": 120.0 + i * 200.0,
            "y": 180.0,
            "z": 0.0,
            "lon": 9.90 + i * 0.07,
            "lat": 57.10 - i * 0.02,
            "label": f"T{i:02d}",
        })

    for tick in range(1, N_TICKS + 1):
        # environment schedule
        for start, wind in reversed(wind_schedule):
            if tick >= start:
                farm._free_wind_speed = wind
                break
        for start, inflow in reversed(inflow_schedule):
            if tick >= start:
                cascade._external_inflow_m3_s = inflow
                break

        samples = farm.step(TICK_NS / 1e9)
        cascade.step(TICK_NS / 1e9)

        for s in samples:
            store.add(s.signal_id, tick, s.value)

        for i, t in enumerate(farm._turbines):
            sid = lambda suffix, i=i: f"export.t{i:02d}.{suffix}"
            store.add(f"export.t{i:02d}.rotor_speed_rad_s", tick,
                      t._rotor_speed_rad_s)
            store.add(f"export.t{i:02d}.power_w", tick, t._power_w)
            store.add(f"export.t{i:02d}.state", tick, str(t._state))
        store.add("export.farm.power_w", tick,
                  sum(t._power_w for t in farm._turbines))
        store.add("export.farm.wind_ms", tick, farm._free_wind_speed)

        for i, d in enumerate(cascade._dams):
            store.add(f"export.d{i:02d}.level_m", tick, d._level_m)
            store.add(f"export.d{i:02d}.gate_pct", tick, d._gate_position_pct)
        store.add("export.cascade.inflow_m3_s", tick,
                  cascade._external_inflow_m3_s)

    meta = {
        "farm_power_id": "export.farm.power_w",
        "wind_id": "export.farm.wind_ms",
        "turbines": turbine_meta,
        "dams": [
            {"component_id": "d00", "kind": "dam", "x": 620.0, "y": 420.0,
             "z": 0.0, "lon": 9.30, "lat": 56.20, "label": "Dam A"},
            {"component_id": "d01", "kind": "dam", "x": 680.0, "y": 490.0,
             "z": 0.0, "lon": 9.42, "lat": 56.10, "label": "Dam B"},
        ],
        "n_ticks": N_TICKS,
    }

    # Annotate interesting events (gust / inflow rise)
    store.add_event(30, "wind_change", {"wind_ms": 12.0, "note": "wind ramp"})
    store.add_event(60, "wind_change", {"wind_ms": 20.0, "note": "storm build"})
    store.add_event(80, "wind_change", {"wind_ms": 27.0, "note": "cut-out gust"})
    store.add_event(40, "inflow_rise", {"inflow_m3_s": 420.0})
    return store, meta


# ---------------------------------------------------------------------------
# Build the spatial engine (one cursor, three views)
# ---------------------------------------------------------------------------


def build_engine(store: RecordingStore, meta: dict) -> SpatialEngine:
    registry = SpatialRegistry()
    for c in meta["turbines"] + meta["dams"]:
        registry.register(ComponentDef(
            component_id=c["component_id"], kind=c["kind"],
            x=c["x"], y=c["y"], z=c["z"], lon=c["lon"], lat=c["lat"],
            label=c["label"],
        ))
    registry.register(ComponentDef(
        "sub01", "substation", x=400.0, y=320.0, lon=9.97, lat=57.05,
        label="Substation",
    ))

    controller = TimelineController(
        session_id="export", run_id="export-run", store=store,
        tick_min=0, tick_max=meta["n_ticks"], dt_ns=TICK_NS,
    )
    controller.bind(view="spatial")

    engine = SpatialEngine(controller=controller, store=store,
                           registry=registry)
    for c in meta["turbines"]:
        cid = c["component_id"]
        engine.bind(
            cid,
            SignalBinding("rotation", f"export.{cid}.rotor_speed_rad_s",
                          transform=lambda v: (v or 0.0) * 30.0),
            SignalBinding("label", f"export.{cid}.power_w",
                          transform=lambda w: f"{c['label']} {(w or 0)/1e6:.2f} MW"),
            SignalBinding("colour", f"export.{cid}.state",
                          transform=lambda s: {"generating": "#4caf50",
                                               "starting": "#ffb300",
                                               "parked": "#9e9e9e",
                                               "fault_stop": "#e53935",
                                               "emergency_stop": "#b71c1c"}.get(str(s), "#9e9e9e")),
        )
    for c in meta["dams"]:
        cid = c["component_id"]
        engine.bind(
            cid,
            SignalBinding("scale", f"export.{cid}.level_m",
                          transform=lambda lvl: 0.7 + (lvl or 400.0 - 380.0) / 40.0 * 0.6),
            SignalBinding("label", f"export.{cid}.level_m",
                          transform=lambda lvl: f"{c['label']} {(lvl or 0):.1f} m"),
            SignalBinding("colour", f"export.{cid}.level_m",
                          transform=lambda lvl: "#1976d2" if (lvl or 0) < 418.0 else "#e53935"),
        )
    engine.bind(
        "sub01",
        SignalBinding("label", meta["farm_power_id"],
                      transform=lambda w: f"Substation {(w or 0)/1e6:.2f} MW"),
    )
    return engine


# ---------------------------------------------------------------------------
# Serialise all views at every tick -> embedded data for the HTML page
# ---------------------------------------------------------------------------


def serialise(engine: SpatialEngine, store: RecordingStore,
              meta: dict) -> dict[str, Any]:
    controller = engine._controller
    schematic = SchematicRenderer(engine, Viewport(800, 600))
    gis = GISMapRenderer(engine)
    s3d = Spatial3D(engine, enabled=True, lod="medium")

    frames: list[dict[str, Any]] = []
    for tick in range(0, meta["n_ticks"] + 1, 2):
        controller._tick = tick
        frames.append({
            "tick": tick,
            "sim_time_s": tick,
            "schematic": schematic.render(),
            "gis": gis.render(),
            "scene3d": s3d.render_scene(),
            "farm_power_w": store.value_at(meta["farm_power_id"], tick) or 0.0,
            "wind_ms": store.value_at(meta["wind_id"], tick) or 0.0,
        })
    events = store.events_in_range(0, meta["n_ticks"])
    return {"frames": frames, "events": events, "n_ticks": meta["n_ticks"]}


# ---------------------------------------------------------------------------
# Self-contained HTML page (vanilla JS, no external dependency)
# ---------------------------------------------------------------------------


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Simulation Digital Twin — Spatial Export (SIM-53A/53B)</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 0; background: #10161f;
         color: #e8edf4; }}
  header {{ padding: 12px 18px; background: #17202c; border-bottom: 1px solid #263244; }}
  header h1 {{ font-size: 16px; margin: 0 0 4px 0; }}
  header .sub {{ font-size: 12px; color: #8ea2bd; }}
  .banner {{ display:inline-block; margin-left:8px; padding:2px 8px; border-radius:4px;
             background:#5d4037; color:#ffccbc; font-size:11px; font-weight:600; }}
  main {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; padding: 12px; }}
  .card {{ background:#17202c; border:1px solid #263244; border-radius:8px;
           padding:10px; }}
  .card h2 {{ font-size: 13px; margin: 0 0 8px 0; color:#8ea2bd;
              text-transform: uppercase; letter-spacing:.06em; }}
  .card svg {{ width: 100%; height: auto; display:block; background:#0d131b;
               border-radius:6px; }}
  canvas {{ width:100%; height:auto; display:block; background:#0d131b;
            border-radius:6px; }}
  footer {{ padding: 10px 18px 20px; }}
  .hud {{ font-size: 12px; color:#8ea2bd; margin-top:8px; }}
  .hud b {{ color:#e8edf4; }}
  input[type=range] {{ width: 100%; margin-top: 10px; }}
  .controls {{ display:flex; align-items:center; gap:10px; flex-wrap:wrap; }}
  button {{ background:#26374d; color:#e8edf4; border:1px solid #3c5a78;
            border-radius:4px; padding:6px 14px; cursor:pointer; }}
  button:hover {{ background:#31527a; }}
</style>
</head>
<body>
<header>
  <h1>Simulation Digital Twin — Spatial Export <span class="banner">SIMULATION ONLY</span></h1>
  <div class="sub">One timeline cursor drives the schematic, GIS map and 3D
  scene — all views render identical state at the same simulation time.</div>
</header>
<main>
  <section class="card">
    <h2>2D SVG schematic (transform-only dynamics)</h2>
    <div id="schematic"></div>
  </section>
  <section class="card">
    <h2>GIS mini-map (GeoJSON features)</h2>
    <div id="gis"></div>
  </section>
  <section class="card">
    <h2>3D scene (InstancedMesh, LOD medium, cursor-bound)</h2>
    <canvas id="c3d" width="780" height="420"></canvas>
    <div class="hud" id="hud3d"></div>
  </section>
  <section class="card">
    <h2>Farm KPIs at cursorT</h2>
    <div id="kpis" class="hud"></div>
    <h2 style="margin-top:14px">Events</h2>
    <div id="events" class="hud"></div>
  </section>
</main>
<footer>
  <div class="controls">
    <button id="play">Play</button>
    <button id="pause">Pause</button>
    <label>Tick <b id="tickLabel">0</b></label>
    <input id="scrub" type="range" min="0" max="{n_ticks}" value="0" step="1"/>
    <label>Sim time <b id="tLabel">0 s</b></label>
  </div>
  <div class="hud">Generated from a recorded wind-farm + dam-cascade run
  (Jensen wake coupling, routing delay). Scrubbing never commands the
  simulator — playback reads recorded state only (DEC-12).</div>
</footer>
<script>
const DATA = {data_json};

const svgBox = document.getElementById('schematic');
const gisBox = document.getElementById('gis');
const canvas = document.getElementById('c3d');
const hud3d = document.getElementById('hud3d');
const kpis = document.getElementById('kpis');
const eventsBox = document.getElementById('events');
const scrub = document.getElementById('scrub');
const tickLabel = document.getElementById('tickLabel');
const tLabel = document.getElementById('tLabel');

let idx = 0;
let playing = false;
let timer = null;

function frameForTick(tick) {{
  // frames are sampled every 2 ticks; pick the closest at-or-before
  let f = DATA.frames[0];
  for (const fr of DATA.frames) {{
    if (fr.tick <= tick) f = fr; else break;
  }}
  return f;
}}

function draw3D(scene) {{
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);
  // simple ground grid
  ctx.strokeStyle = '#1c2836'; ctx.lineWidth = 1;
  for (let g = 0; g <= 10; g++) {{
    ctx.beginPath(); ctx.moveTo(g*W/10, 0); ctx.lineTo(g*W/10, H); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(0, g*H/10); ctx.lineTo(W, g*H/10); ctx.stroke();
  }}
  if (!scene.available || !scene.instanced_meshes) {{
    ctx.fillStyle = '#8ea2bd'; ctx.font = '13px system-ui';
    ctx.fillText('3D unavailable — full 2D fallback active', 16, H/2);
    return;
  }}
  const meshes = scene.instanced_meshes;
  let drawn = 0;
  for (const mesh of meshes) {{
    for (const inst of mesh.instances) {{
      const [px, py, pz] = inst.position;
      // crude isometric projection: schematic x/z -> screen
      const sx = W/2 + (px - 400) * 0.55 + (pz - 0) * 0.3;
      const sy = H/2 + (py - 300) * 0.45 - 60;
      const size = 26 * (inst.scale || 1);
      ctx.save();
      ctx.translate(sx, sy);
      ctx.rotate(((inst.rotation_deg || 0) % 360) * Math.PI / 180);
      ctx.globalAlpha = inst.opacity == null ? 1 : inst.opacity;
      ctx.fillStyle = inst.colour || '#6fa8dc';
      if (mesh.geometry_hint === 'cylinder') {{
        ctx.fillRect(-size/6, -size, size/3, size*1.4);
        ctx.strokeStyle = '#e8edf4'; ctx.lineWidth = 3;
        ctx.beginPath(); ctx.moveTo(0, -size); ctx.lineTo(size*0.8, -size*1.5);
        ctx.lineTo(-size*0.8, -size*1.5); ctx.closePath(); ctx.stroke();
      }} else {{
        ctx.fillRect(-size/2, -size/2, size, size);
        ctx.strokeStyle = '#10161f'; ctx.lineWidth = 1;
        ctx.strokeRect(-size/2, -size/2, size, size);
      }}
      if (inst.label) {{
        ctx.globalAlpha = 1;
        ctx.fillStyle = '#8ea2bd'; ctx.font = '10px system-ui';
        ctx.fillText(inst.label, -30, size);
      }}
      ctx.restore();
      drawn++;
    }}
  }}
  hud3d.innerHTML = 'instanced meshes: <b>' + meshes.length + '</b> · ' +
    'instances drawn: <b>' + drawn + '</b> · LOD: <b>' + scene.lod +
    '</b> · runtime: <b>' + scene.runtime + ' v' + scene.runtime_version +
    '</b>';
}}

function render(tick) {{
  const f = frameForTick(tick);
  svgBox.innerHTML = f.schematic;
  // GIS: draw a mini-map from the GeoJSON features
  const feats = f.gis.features;
  let gis = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 780 420" ' +
            'width="780" height="420">';
  if (feats.length) {{
    const lons = feats.map(x => x.geometry.coordinates[0]);
    const lats = feats.map(x => x.geometry.coordinates[1]);
    const lo = Math.min(...lons), hi = Math.max(...lons);
    const la = Math.min(...lats), lb = Math.max(...lats);
    const span = Math.max(hi - lo, lb - la, 0.02);
    for (const ft of feats) {{
      const x = 40 + ((ft.geometry.coordinates[0] - lo) / span) * 700;
      const y = 380 - ((ft.geometry.coordinates[1] - la) / span) * 340;
      const r = 8 * (ft.properties.scale || 1);
      gis += '<circle cx="' + x + '" cy="' + y + '" r="' + r +
             '" fill="' + (ft.properties.colour || '#6fa8dc') +
             '" stroke="#0d131b" stroke-width="2"/>';
      gis += '<text x="' + (x + r + 4) + '" y="' + (y + 4) +
             '" font-size="11" fill="#e8edf4">' +
             (ft.properties.label || ft.component_id) + '</text>';
    }}
  }}
  gis += '</svg>';
  gisBox.innerHTML = gis;
  draw3D(f.scene3d);
  kpis.innerHTML = 'farm power: <b>' + (f.farm_power_w/1e6).toFixed(2) +
    ' MW</b> · free wind: <b>' + f.wind_ms.toFixed(1) + ' m/s</b>';
  const evs = DATA.events.filter(e => e.tick <= tick).slice(-6).map(e =>
    't=' + e.tick + 's ' + e.event_type + ' ' +
    (e.payload.note || e.payload.wind_ms || '')).join('<br/>');
  eventsBox.innerHTML = evs || 'no events yet';
  tickLabel.textContent = String(tick);
  tLabel.textContent = tick + ' s';
}}

scrub.addEventListener('input', () => {{ idx = +scrub.value; render(idx); }});
document.getElementById('play').onclick = () => {{
  playing = true;
  timer = setInterval(() => {{
    idx++; if (idx > DATA.n_ticks) idx = 0;
    scrub.value = idx; render(idx);
  }}, 400);
}};
document.getElementById('pause').onclick = () => {{
  playing = false; clearInterval(timer);
}};

render(0);
</script>
</body>
</html>
"""


def build_page(engine: SpatialEngine, store: RecordingStore,
               meta: dict) -> str:
    data = serialise(engine, store, meta)
    payload = json.dumps(data)
    return HTML_TEMPLATE.format(data_json=payload, n_ticks=meta["n_ticks"])


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "spatial_export.html")
    store, meta = record_run()
    engine = build_engine(store, meta)

    # Gate check: 3D runtime must load and report available
    s3d = Spatial3D(engine, enabled=True)
    print(f"3D runtime available : {s3d.available}")
    if s3d.available:
        info = s3d._load_runtime()["info"]
        print(f"3D runtime info      : {info['runtime']} v{info['version']} "
              f"(instanced_mesh={info['instanced_mesh']}, own_state={info['own_state']})")

    page = build_page(engine, store, meta)
    out.write_text(page, encoding="utf-8")
    frames = len(json.loads(page.split("const DATA = ")[1].split(";\n")[0])["frames"])
    print(f"frames embedded      : {frames}")
    print(f"page written         : {out.resolve()}")
    print(f"size                 : {out.stat().st_size / 1024:.1f} KiB")


if __name__ == "__main__":
    main()
