#!/usr/bin/env python3
"""REF-3 digital-twin demonstration (extension, 2026-12-25).

Runs the REF-3 pack through five scenarios distilled from the executed
Light-project safety cases, renders the whole-plant 2D schematic (SVG) and
3D scene description at chosen ticks, and writes a self-contained HTML
viewer (examples/ref3_viewer.html) animating the runaway-trip scenario.

Scenarios (screening expectations, all ASSUMED setpoints as in Light demo):
  S1 nominal + small disturbance  -> stable, no trip
  S2 runaway (+500 pcm step)      -> high-flux trip, unconditional drain,
                                     power peaks then collapses (drained)
  S3 TC-A drift +20 K             -> voted out by median, no trip
  S4 stuck drum servo             -> theta frozen despite command
  S5 flux channel A bias +30%     -> voted out by median, no trip

Outputs (examples/): ref3_trace.json, ref3_schematic_t*.svg,
ref3_scene3d.json, ref3_viewer.html. Exit code 0 iff all checks pass.
Run: python scripts/run_ref3_twin_demo.py   (from repo root, src on path
via editable install or PYTHONPATH=src)
"""
from __future__ import annotations

import bisect
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from digital_twin.simulator.adapter import BoundContext, CommandRequest  # noqa: E402
from digital_twin.simulator.packs.ref3 import (  # noqa: E402
    Ref3SimulatorAdapter, build_manifest)
from digital_twin.app.spatial import SchematicRenderer, Spatial3D  # noqa: E402
from digital_twin.app.ref3_spatial import (  # noqa: E402
    build_ref3_engine, REF3_VIEWPORT)

OUT = ROOT / "examples"
WATCH = ["ref3.power_fraction", "ref3.theta_deg", "ref3.Tmod_K", "ref3.Tmod_a",
         "ref3.inventory_fraction", "ref3.dose_boundary_uSv_h",
         "ref3.trip_active", "ref3.rho_pcm"]


def make_adapter():
    ctx = BoundContext(binding_id="ref3-demo", manifest_hash="h",
                       tick_duration_ns=1_000_000_000, speed_factor=1.0,
                       decimation={}, unit_mode="canonical",
                       buffer_ticks=1000, snapshot_interval_ticks=None)
    a = Ref3SimulatorAdapter(build_manifest(), ctx)
    a.initialise(seed=42)
    return a


def cmd(a, cid, value, tick):
    return a.apply_command(CommandRequest(
        run_id="run", command_id=cid, target_component_ref="ref3",
        value=value, unit="", effective_tick=tick, idempotency_key=None))


def run(name, ticks, actions):
    a = make_adapter()
    rows = []
    for t in range(1, ticks + 1):
        for at, fn in actions:
            if at == t:
                fn(a)
        samples = {s.signal_id: s.value for s in a.step(1.0)}
        row = {"tick": t}
        row.update({k: samples[k] for k in WATCH})
        rows.append(row)
    return a, rows


class TraceStore:
    """Structural TimeStore over a collected trace (value_at semantics)."""

    def __init__(self, rows):
        self.rows = rows
        self._ticks = [r["tick"] for r in rows]

    def value_at(self, signal_id, tick):
        i = bisect.bisect_right(self._ticks, tick) - 1
        if i < 0:
            return None
        return self.rows[i].get(signal_id)


class FakeCursor:
    def __init__(self):
        self.tick = 0
        self.sim_time_ns = 0
        self.view = "schematic"


def check(label, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label} {detail}")
    return bool(ok)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    results = []

    print("S1 nominal +30 pcm disturbance @300s")
    _, s1 = run("S1", 900, [(300, lambda a: a.set_disturbance(30.0))])
    results.append(check("no trip", all(r["ref3.trip_active"] == 0 for r in s1)))
    results.append(check("power settles near FP",
                         abs(s1[-1]["ref3.power_fraction"] - 1.0) < 0.05,
                         f"n_end={s1[-1]['ref3.power_fraction']:.3f}"))

    print("S2 runaway +500 pcm @60s (trip-logic case B class)")
    _, s2 = run("S2", 900, [(60, lambda a: a.set_disturbance(500.0))])
    trip_tick = next((r["tick"] for r in s2 if r["ref3.trip_active"] > 0), None)
    peak = max(r["ref3.power_fraction"] for r in s2)
    results.append(check("trip latched", trip_tick is not None,
                         f"trip_tick={trip_tick}"))
    results.append(check("bounded peak", peak < 20.0, f"peak={peak:.2f}xFP"))
    results.append(check("drained -> power collapsed",
                         s2[-1]["ref3.power_fraction"] < 0.05,
                         f"n_end={s2[-1]['ref3.power_fraction']:.4f} "
                         f"inv_end={s2[-1]['ref3.inventory_fraction']:.2f}"))

    print("S3 TC-A drift +20 K @60s (case D class)")
    _, s3 = run("S3", 300, [(60, lambda a: a.schedule_fault("tc_drift_a", 60, 20.0))])
    results.append(check("no trip (voted out)",
                         all(r["ref3.trip_active"] == 0 for r in s3)))
    results.append(check("median Tmod unaffected",
                         abs(s3[-1]["ref3.Tmod_K"] - 420.0) < 1.0,
                         f"Tmod_med={s3[-1]['ref3.Tmod_K']:.1f}K"))

    print("S4 stuck drum servo, cmd 160deg")
    _, s4 = run("S4", 400, [
        (30, lambda a: a.schedule_fault("stuck_drum", 30, 1.0)),
        (60, lambda a: cmd(a, "drums.set_theta", 160.0, 60))])
    results.append(check("theta frozen at 110",
                         abs(s4[-1]["ref3.theta_deg"] - 110.0) < 1e-9,
                         f"theta={s4[-1]['ref3.theta_deg']:.1f}"))
    results.append(check("power stays at FP",
                         abs(s4[-1]["ref3.power_fraction"] - 1.0) < 0.02))

    print("S5 flux-A bias +30% @60s (case E class)")
    _, s5 = run("S5", 300, [(60, lambda a: a.schedule_fault("flux_bias_a", 60, 0.3))])
    results.append(check("no trip (voted out)",
                         all(r["ref3.trip_active"] == 0 for r in s5)))
    results.append(check("median power reads FP",
                         abs(s5[-1]["ref3.power_fraction"] - 1.0) < 0.02,
                         f"n_med={s5[-1]['ref3.power_fraction']:.3f}"))

    # ---- spatial renders on the S2 (dynamic) trace ----------------------
    print("Rendering 2D schematic + 3D scene from S2 trace...")
    store = TraceStore(s2)
    cursor = FakeCursor()
    engine = build_ref3_engine(cursor, store=store)
    renderer = SchematicRenderer(engine, viewport=REF3_VIEWPORT)
    for tk in (30, 75, 400):
        cursor.tick = tk
        cursor.sim_time_ns = tk * 1_000_000_000
        # per-signal channels needed by bindings but not in WATCH:
        svg = renderer.render()
        (OUT / f"ref3_schematic_t{tk}.svg").write_text(svg)
    cursor.tick = 75
    cursor.sim_time_ns = 75 * 1_000_000_000
    scene = Spatial3D(engine, enabled=True).render_scene()
    results.append(check("3D scene available (no 2D fallback)",
                         scene.get("available") is True
                         and "instanced_meshes" in scene,
                         f"kinds={len(scene.get('instanced_meshes', []))}"))
    (OUT / "ref3_scene3d.json").write_text(json.dumps(scene, indent=2) + "\n")

    # ---- trace + interactive viewer --------------------------------------
    (OUT / "ref3_trace.json").write_text(
        json.dumps({"scenario": "S2 runaway +500pcm @60s, trip+drain",
                    "rows": s2[::5]}, indent=1) + "\n")
    write_viewer(OUT / "ref3_viewer.html", s2[::5])

    print(f"\n{'ALL CHECKS PASS' if all(results) else 'SOME CHECKS FAILED'} "
          f"({sum(results)}/{len(results)})")
    print(f"Outputs in {OUT}: ref3_trace.json, ref3_schematic_t*.svg, "
          f"ref3_scene3d.json, ref3_viewer.html (open in a browser)")
    return 0 if all(results) else 1


def write_viewer(path: Path, rows) -> None:
    data = json.dumps(rows)
    html = """<!DOCTYPE html>
<meta charset="utf-8">
<title>REF-3 digital twin — runaway trip scenario (screening)</title>
<style>
 body{font-family:system-ui;background:#111;color:#eee;margin:16px}
 canvas{background:#222;border:1px solid #555}
 .row{display:flex;gap:16px;align-items:flex-start;flex-wrap:wrap}
 .g{font:14px ui-monospace,monospace;line-height:1.5}
 .trip{color:#ff6666;font-weight:bold}
 button{font-size:14px;margin:8px 4px 8px 0}
</style>
<h2>REF-3 twin — S2 runaway (+500 pcm @60 s): trip + unconditional drain</h2>
<p>Screening demonstration (ASSUMED setpoints). NOT a safety validation.
Plan view not to scale: earth 485 cm (ECO-2 design), liner, 6 control drums
(rotating with theta), core colour by power. Gauges: live twin signals.</p>
<div>
 <button id="play">Pause</button>
 <input id="scrub" type="range" min="0" max="999" value="0" style="width:420px">
 <span id="clock" class="g"></span>
</div>
<div class="row">
 <canvas id="cv" width="640" height="640"></canvas>
 <div class="g" id="gauges"></div>
</div>
<script>
const DATA = __DATA__;
const cv = document.getElementById('cv'), ctx = cv.getContext('2d');
const scrub = document.getElementById('scrub'), gauges = document.getElementById('gauges');
scrub.max = DATA.length - 1;
let idx = 0, playing = true;
function pcol(n){ return n<0.05?'#4472c4':n<0.8?'#70ad47':n<1.2?'#ffc000':'#c00000'; }
function draw(r){
  const cx=320, cy=320;
  ctx.clearRect(0,0,640,640);
  // earth ring (485 cm) and liner
  ctx.beginPath(); ctx.arc(cx,cy,300,0,7); ctx.fillStyle='#5b4636'; ctx.fill();
  ctx.beginPath(); ctx.arc(cx,cy,258,0,7); ctx.fillStyle='#3a3a3a'; ctx.fill();
  // vessel
  ctx.beginPath(); ctx.arc(cx,cy,120,0,7); ctx.fillStyle='#8a8f96'; ctx.fill();
  // moderator annulus level
  ctx.beginPath(); ctx.arc(cx,cy,104,0,7);
  ctx.fillStyle = 'rgba(80,160,255,'+(0.25+0.65*r['ref3.inventory_fraction'])+')'; ctx.fill();
  // drums at orbit, rotated rects
  for(let k=0;k<6;k++){
    const a=(60*k-90)*Math.PI/180, x=cx+150*Math.cos(a), y=cy+150*Math.sin(a);
    ctx.save(); ctx.translate(x,y); ctx.rotate(r['ref3.theta_deg']*Math.PI/180);
    ctx.fillStyle='#d8d8d8'; ctx.fillRect(-13,-26,26,52);
    ctx.strokeStyle='#333'; ctx.strokeRect(-13,-26,26,52); ctx.restore();
  }
  // core
  ctx.beginPath(); ctx.arc(cx,cy,58,0,7); ctx.fillStyle=pcol(r['ref3.power_fraction']); ctx.fill();
  ctx.fillStyle='#111'; ctx.font='bold 15px system-ui'; ctx.textAlign='center';
  ctx.fillText((r['ref3.power_fraction']*100).toFixed(0)+'%FP', cx, cy+5);
  // drain tank (level = inventory)
  ctx.strokeStyle='#ccc'; ctx.strokeRect(20,470,110,140);
  const h=140*(1-r['ref3.inventory_fraction']);
  ctx.fillStyle='rgba(80,160,255,.8)'; ctx.fillRect(22,472+h,106,138-h);
  ctx.fillStyle='#eee'; ctx.font='12px system-ui'; ctx.textAlign='left';
  ctx.fillText('drain tank',20,462);
  // duct path (top right)
  ctx.strokeStyle='#ffb84d'; ctx.lineWidth=7; ctx.beginPath();
  ctx.moveTo(430,80); ctx.lineTo(560,80); ctx.lineTo(560,190); ctx.lineTo(610,190); ctx.stroke();
  ctx.fillStyle='#eee'; ctx.font='12px system-ui'; ctx.fillText('heat duct + plug',420,66);
  // gauges
  gauges.innerHTML =
    't = '+r.tick+' s<br>'+
    'power = '+r['ref3.power_fraction'].toFixed(3)+' FP<br>'+
    'theta = '+r['ref3.theta_deg'].toFixed(1)+' deg<br>'+
    'Tmod = '+r['ref3.Tmod_K'].toFixed(1)+' K<br>'+
    'inventory = '+r['ref3.inventory_fraction'].toFixed(3)+'<br>'+
    'rho = '+r['ref3.rho_pcm'].toFixed(0)+' pcm<br>'+
    'dose@1m = '+r['ref3.dose_boundary_uSv_h'].toFixed(3)+' uSv/h<br>'+
    (r['ref3.trip_active']>0 ? '<span class="trip">TRIP — DRAIN OPEN</span>' : 'protection: armed');
  document.getElementById('clock').textContent = 'tick '+r.tick+' / '+DATA[DATA.length-1].tick+' s';
}
function frame(){
  if(playing){ idx=Math.min(idx+1, DATA.length-1); scrub.value=idx; if(idx>=DATA.length-1) playing=false; }
  draw(DATA[idx]);
  if(playing) requestAnimationFrame(frame);
}
scrub.oninput=()=>{ idx=+scrub.value; playing=false; draw(DATA[idx]); };
document.getElementById('play').onclick=e=>{ playing=!playing; e.target.textContent=playing?'Pause':'Play'; if(playing) requestAnimationFrame(frame); };
requestAnimationFrame(frame);
</script>
"""
    path.write_text(html.replace("__DATA__", data))


if __name__ == "__main__":
    sys.exit(main())
