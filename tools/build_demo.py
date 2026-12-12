"""Generate demo/index.html from the real result files: an interactive page, not a mockup.

The vehicle simulation here is a JavaScript port of drivelab/vehicle.py so the page can run
offline with no server. The motor constants are the fitted ones from results/fit_results.json.
"""
import json, os, html

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fit = json.load(open(os.path.join(root, "results/fit_results.json")))
rows, summ, audit = fit["rows"], fit["summary"], fit["audit"]

motors = [{"m": r["motor"], "kv": r["kv_label"], "R": r["R_mohm"] / 1000.0, "Ke": r["Ke"],
           "kvfit": round(r["kv_fit"]), "e": round(r["err_speed_pct"], 2),
           "ec": round(r["err_current_abs_a"], 2), "n": r["n_train"] + r["n_test"]} for r in rows]

table_rows = "\n".join(
    f"<tr><td>{html.escape(r['motor'])}</td><td>{r['kv_label']}</td><td>{r['R_mohm']:.1f}</td>"
    f"<td>{r['kv_fit']:.0f}</td><td>{r['err_speed_pct']:.1f}%</td><td>{r['err_current_abs_a']:.2f}</td>"
    f"<td>{r['n_train']}/{r['n_test']}</td></tr>" for r in rows[:12])

doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>drivelab</title>
<style>
 :root {{ color-scheme: dark; }}
 * {{ box-sizing: border-box; }}
 body {{ background:#0e1116; color:#e6edf3; font:15px/1.55 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif; margin:0; padding:28px; }}
 .wrap {{ max-width:1060px; margin:0 auto; }}
 h1 {{ font-size:22px; margin:0 0 2px; }}
 h2 {{ font-size:15px; text-transform:uppercase; letter-spacing:.06em; color:#9aa7b4; margin:34px 0 10px; }}
 p.sub {{ color:#9aa7b4; margin:0 0 22px; }}
 .grid {{ display:grid; grid-template-columns:repeat(4,1fr); gap:10px; }}
 .card {{ background:#161b22; border:1px solid #232a33; border-radius:8px; padding:12px 14px; }}
 .card .k {{ color:#9aa7b4; font-size:11px; text-transform:uppercase; letter-spacing:.05em; }}
 .card .v {{ font-size:23px; font-variant-numeric:tabular-nums; }}
 .panel {{ display:grid; grid-template-columns:300px 1fr; gap:18px; align-items:start; }}
 .controls {{ background:#161b22; border:1px solid #232a33; border-radius:8px; padding:14px; }}
 label {{ display:block; font-size:12px; color:#9aa7b4; margin:10px 0 4px; }}
 select, input[type=number] {{ width:100%; background:#0e1116; color:#e6edf3; border:1px solid #2c3540; border-radius:6px; padding:6px 8px; font:14px inherit; }}
 input[type=range] {{ width:100%; }}
 .row {{ display:flex; justify-content:space-between; font-variant-numeric:tabular-nums; font-size:13px; }}
 .out {{ font-size:26px; font-variant-numeric:tabular-nums; }}
 canvas {{ width:100%; height:300px; background:#161b22; border:1px solid #232a33; border-radius:8px; }}
 table {{ width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums; }}
 th, td {{ text-align:left; padding:6px 8px; border-bottom:1px solid #232a33; font-size:14px; }}
 th {{ color:#9aa7b4; font-weight:600; }}
 .badge {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:12px; }}
 .meas {{ background:#12331f; color:#7ee2a8; }}
 .sim {{ background:#33260f; color:#e8c07d; }}
 .note {{ color:#9aa7b4; font-size:13px; }}
</style></head>
<body><div class="wrap">
<h1>drivelab</h1>
<p class="sub">Motor models fitted to measured propeller bench data. Pick a motor, set the car, read the simulated result, and keep an eye on the fit error beside it. The fit is measured; the car numbers are not.</p>

<div class="grid">
  <div class="card"><div class="k">groups scored</div><div class="v">{summ['groups']}</div></div>
  <div class="card"><div class="k">median speed error</div><div class="v">{summ['median_err_speed_pct']:.1f}%</div></div>
  <div class="card"><div class="k">p90 speed error</div><div class="v">{summ['p90_err_speed_pct']:.1f}%</div></div>
  <div class="card"><div class="k">fitted Kv / label</div><div class="v">{summ['median_kv_fit_over_label']:.2f}</div></div>
</div>

<h2>Try it</h2>
<div class="panel">
  <div class="controls">
    <label for="motor">motor (fitted from bench data)</label>
    <select id="motor"></select>
    <div class="row"><span>bench fit error</span><span id="fiterr">—</span></div>
    <label for="v">battery (V)</label><input id="v" type="range" min="3.7" max="25" step="0.1" value="11.1"><div class="row"><span>3.7</span><span id="vv">11.1</span></div>
    <label for="g">gear ratio (motor : wheel)</label><input id="g" type="range" min="1" max="20" step="0.1" value="6"><div class="row"><span>1</span><span id="gv">6.0</span></div>
    <label for="w">wheel radius (m)</label><input id="w" type="range" min="0.015" max="0.08" step="0.001" value="0.035"><div class="row"><span>15 mm</span><span id="wv">35 mm</span></div>
    <label for="m">vehicle mass (kg)</label><input id="m" type="range" min="0.3" max="8" step="0.1" value="1.2"><div class="row"><span>0.3</span><span id="mv">1.2</span></div>
    <label for="i">current limit (A)</label><input id="i" type="range" min="5" max="80" step="1" value="30"><div class="row"><span>5</span><span id="iv">30</span></div>
  </div>
  <div>
    <div class="grid" style="grid-template-columns:repeat(3,1fr); margin-bottom:12px;">
      <div class="card"><div class="k">top speed</div><div class="out" id="top">—</div></div>
      <div class="card"><div class="k">0 to 10 m/s</div><div class="out" id="t10">—</div></div>
      <div class="card"><div class="k">current at top</div><div class="out" id="itop">—</div></div>
    </div>
    <canvas id="c" width="1400" height="600"></canvas>
    <p class="note"><span class="badge sim">simulated</span> Point-mass model: rolling resistance, drag, drivetrain efficiency, current limit, traction cap. Not validated against a real vehicle.</p>
  </div>
</div>

<h2>Measured side: held-out propeller validation</h2>
<p class="note"><span class="badge meas">measured</span> Fit on every propeller but one, score on the one left out. {audit['scored']} of {audit['considered']} candidate motors had enough usable bench rows. Median error {summ['median_err_speed_pct']:.1f}%, best {summ['best_err_speed_pct']:.1f}%, worst {summ['worst_err_speed_pct']:.1f}%.</p>
<table><tr><th>motor</th><th>kv label</th><th>R mOhm</th><th>fitted Kv</th><th>speed err</th><th>current err</th><th>rows train/test</th></tr>
{table_rows}
</table>
<p class="note">Data: FPV-DB open dataset, CC BY 4.0, https://fpv-db.com. The bench data is propellers, not wheels: the default motor is the best-fitting one, not a validated car motor. Code licence not chosen yet.</p>
</div>
<script>
const MOTORS = {json.dumps(motors)};
const sel = document.getElementById('motor');
MOTORS.forEach((m, k) => {{ const o = document.createElement('option'); o.value = k; o.textContent = m.m + ' (KV ' + m.kv + ')'; sel.appendChild(o); }});
const el = id => document.getElementById(id);
const G = 9.81, RHO = 1.225;

function simulate(motor, p) {{
  const dt = 0.005, tEnd = 40;
  let v = 0, t = 0, t10 = null, traction = false;
  const trace = [];
  while (t < tEnd) {{
    const wm = v / p.wheel * p.gear;
    const iAvail = (p.v - motor.Ke * wm) / motor.R;
    const i = Math.max(0, Math.min(p.current, iAvail));
    const torque = motor.Ke * i;
    let f = torque * p.gear * 0.9 / p.wheel;
    const fTraction = 0.9 * p.mass * G;
    if (f > fTraction) {{ f = fTraction; traction = true; }}
    const fRoll = 0.02 * p.mass * G;
    const fDrag = 0.5 * RHO * 0.9 * 0.05 * v * v;
    const a = (f - fRoll - fDrag) / p.mass;
    if (a < 0.02 && v > 0) break;
    v = Math.max(0, v + a * dt); t += dt;
    if (t10 === null && v >= 10) t10 = t;
    if (Math.round(t * 100) % 5 === 0) trace.push([t, v * 3.6]);
  }}
  const wm = v / p.wheel * p.gear;
  const iTop = Math.max(0, Math.min(p.current, (p.v - motor.Ke * wm) / motor.R));
  return {{ top: v * 3.6, t10, iTop, trace, traction }};
}}

function draw(trace, label) {{
  const c = el('c'), ctx = c.getContext('2d'), W = c.width, H = c.height, pad = 60;
  ctx.clearRect(0, 0, W, H);
  const tmax = Math.max(...trace.map(p => p[0]), 1), vmax = Math.max(...trace.map(p => p[1]), 1) * 1.15;
  ctx.strokeStyle = '#2c3540'; ctx.beginPath(); ctx.moveTo(pad, H-pad); ctx.lineTo(W-20, H-pad); ctx.moveTo(pad, 20); ctx.lineTo(pad, H-pad); ctx.stroke();
  ctx.fillStyle = '#9aa7b4'; ctx.font = '18px sans-serif';
  for (let k = 0; k <= 4; k++) {{
    const y = H - pad - (k/4) * (H - pad - 30);
    ctx.strokeStyle = '#1c232b'; ctx.beginPath(); ctx.moveTo(pad, y); ctx.lineTo(W-20, y); ctx.stroke();
    ctx.fillText((vmax*k/4).toFixed(0), 12, y + 6);
  }}
  ctx.fillText('km/h', pad + 8, 26);
  for (let k = 0; k <= 4; k++) {{
    const x = pad + (k/4) * (W - pad - 30);
    ctx.strokeStyle = '#1c232b'; ctx.beginPath(); ctx.moveTo(x, H-pad); ctx.lineTo(x, 20); ctx.stroke();
    ctx.fillStyle = '#9aa7b4'; ctx.fillText((tmax*k/4).toFixed(1), x - 8, H - pad + 26);
  }}
  ctx.fillStyle = '#9aa7b4'; ctx.fillText('time (s)', pad, H - pad + 50);
  ctx.strokeStyle = '#7ee2a8'; ctx.lineWidth = 2.5; ctx.beginPath();
  trace.forEach((p, i) => {{
    const x = pad + (p[0] / tmax) * (W - pad - 30), y = H - pad - (p[1] / vmax) * (H - pad - 30);
    i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
  }});
  ctx.stroke();
  ctx.fillStyle = '#e6edf3'; ctx.font = '20px sans-serif'; ctx.fillText(label, pad + 12, 60);
}}

function update() {{
  const m = MOTORS[+sel.value];
  const p = {{ v: +el('v').value, gear: +el('g').value, wheel: +el('w').value, mass: +el('m').value, current: +el('i').value }};
  el('vv').textContent = p.v.toFixed(1); el('gv').textContent = p.gear.toFixed(1);
  el('wv').textContent = Math.round(p.wheel*1000) + ' mm'; el('mv').textContent = p.mass.toFixed(1);
  el('iv').textContent = p.current;
  el('fiterr').textContent = m.e.toFixed(1) + '% speed, ' + m.ec.toFixed(2) + ' A';
  const r = simulate(m, p);
  el('top').textContent = r.top.toFixed(1) + ' km/h';
  el('t10').textContent = r.t10 === null ? 'not reached' : r.t10.toFixed(2) + ' s';
  el('itop').textContent = r.iTop.toFixed(1) + ' A';
  draw(r.trace, m.m);
}}
['motor','v','g','w','m','i'].forEach(id => {{ el(id).addEventListener('input', update); }});
update();
</script>
</body></html>
"""
out = os.path.join(root, "demo/index.html")
open(out, "w").write(doc)
print("wrote", out, len(doc), "bytes")
