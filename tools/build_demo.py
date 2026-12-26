"""Generate demo/index.html from the real result files: an interactive page, not a mockup.

The vehicle simulation here is a JavaScript port of drivelab/vehicle.py so the page can run
offline with no server. The motor constants are the fitted ones from results/fit_results.json.
"""
import json, os, html, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from drivelab import audit as audit_mod, jsonout

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fit = json.load(open(os.path.join(root, "results/fit_results.json")))
rows, summ, audit = fit["rows"], fit["summary"], fit["audit"]

#: short names for the audit's bars, so the page can say which one a motor fails
SHORT = {"plane residual": "residual", "one battery voltage": "voltage",
         "Ke pinned to 10%": "Ke", "R pinned to 25%": "R",
         "held-out prop agrees": "holdout"}

motors = []
for r in rows:
    g = audit_mod.group(r)
    motors.append({"m": r["motor"], "kv": r["kv_label"], "R": r["R_mohm"] / 1000.0, "Ke": r["Ke"],
                   "kvfit": round(r["kv_fit"]), "e": round(r["err_speed_pct"], 2),
                   "ec": round(r["err_current_abs_a"], 2), "n": r["n_train"] + r["n_test"],
                   "bad": [SHORT.get(x, x) for x in g["fails"] + g["unmeasured"]]})
n_usable = sum(1 for m in motors if not m["bad"])

table_rows = "\n".join(
    f"<tr><td>{html.escape(r['motor'])}</td><td>{r['kv_label']}</td><td>{r['R_mohm']:.1f}</td>"
    f"<td>{r['kv_fit']:.0f}</td><td>{r['err_speed_pct']:.1f}%</td>"
    f"<td>{('%.2fx' % r['ke_spread_ratio']) if r.get('ke_spread_ratio') else 'n/a'}</td>"
    f"<td>{r['err_current_abs_a']:.2f}</td>"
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
 canvas {{ width:100%; height:340px; display:block; background:#161b22; border:1px solid #232a33; border-radius:8px; }}
 table {{ width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums; }}
 th, td {{ text-align:left; padding:6px 8px; border-bottom:1px solid #232a33; font-size:14px; }}
 th {{ color:#9aa7b4; font-weight:600; }}
 .badge {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:12px; }}
 .warn {{ color:#f59f00; }}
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
    <div class="row"><span>usable for a car number</span><span id="usable">—</span></div>
    <label for="v">battery (V)</label><input id="v" type="range" min="3.7" max="25" step="0.1" value="11.1"><div class="row"><span>3.7</span><span id="vv">11.1</span></div>
    <label for="rp">pack resistance (mOhm, assumed)</label><input id="rp" type="range" min="0" max="80" step="5" value="0"><div class="row"><span>0</span><span id="rpv">0</span></div>
    <label for="drop">device drop (V, assumed)</label><input id="drop" type="range" min="0" max="2" step="0.1" value="0"><div class="row"><span>0</span><span id="dropv">0.0</span></div>
    <label for="esc">drive efficiency (assumed)</label><input id="esc" type="range" min="85" max="100" step="1" value="100"><div class="row"><span>85%</span><span id="escv">100%</span></div>
    <label for="g">gear ratio (motor : wheel)</label><input id="g" type="range" min="1" max="20" step="0.1" value="6"><div class="row"><span>1</span><span id="gv">6.0</span></div>
    <label for="w">wheel radius (m)</label><input id="w" type="range" min="0.015" max="0.08" step="0.001" value="0.035"><div class="row"><span>15 mm</span><span id="wv">35 mm</span></div>
    <label for="m">vehicle mass (kg)</label><input id="m" type="range" min="0.3" max="8" step="0.1" value="1.2"><div class="row"><span>0.3</span><span id="mv">1.2</span></div>
    <label for="ri">rotor inertia (g cm2, assumed)</label><input id="ri" type="range" min="0" max="80" step="2" value="0"><div class="row"><span>0</span><span id="riv">0</span></div>
    <label for="i">current limit (A)</label><input id="i" type="range" min="5" max="80" step="1" value="30"><div class="row"><span>5</span><span id="iv">30</span></div>
    <label for="gr">road grade (%, positive uphill)</label><input id="gr" type="range" min="0" max="40" step="1" value="0"><div class="row"><span>0%</span><span id="grv">0%</span></div>
  </div>
  <div>
    <div class="grid" style="grid-template-columns:repeat(3,1fr); margin-bottom:12px;">
      <div class="card"><div class="k">top speed</div><div class="out" id="top">—</div></div>
      <div class="card"><div class="k">0 to 10 m/s</div><div class="out" id="t10">—</div></div>
      <div class="card"><div class="k">current at top</div><div class="out" id="itop">—</div></div>
      <div class="card"><div class="k">launch on the traction cap</div><div class="out" id="trac">—</div></div>
    </div>
    <canvas id="c" width="1400" height="600"></canvas>
    <p class="note"><span class="badge sim">simulated</span> Model: rolling resistance, drag, drivetrain efficiency, a constant device drop in series with the winding, current limit, traction cap, and the rotor's inertia added to the mass through gear squared over wheel radius squared. The traction card is the share of the 0-10 m/s time the drive is asking for more force than the tyre can give, so it is the part of the launch the motor is not in charge of. The wheels' own inertia is left out, so this slider is the rotor alone. Not validated against a real vehicle.</p>
  </div>
</div>

<h2>Which motor reaches it</h2>
<div class="panel">
  <div class="controls">
    <label for="tspeed">target top speed (km/h)</label>
    <input id="tspeed" type="range" min="10" max="80" step="1" value="40">
    <div class="row"><span>10</span><span id="tspeedv">40</span></div>
    <label for="tgear">gear ratio for the search (motor : wheel)</label>
    <input id="tgear" type="range" min="1" max="20" step="0.1" value="6">
    <div class="row"><span>1</span><span id="tgearv">6.0</span></div>
    <p class="note">Battery, pack resistance, device drop, wheel radius, mass, rotor inertia, current limit and grade come from the sliders above, so this answers the question for the car you set there.</p>
  </div>
  <div>
    <div class="row" style="margin-bottom:8px"><span>fitted motors that reach it</span><span id="nreach">—</span></div>
    <table><tr><th>motor</th><th>kv label</th><th>fitted Kv</th><th>bench error</th><th>usable</th><th>top speed</th><th>0 to 10 m/s</th></tr>
    <tbody id="reachrows"></tbody></table>
    <p class="note"><span class="badge meas">measured</span> The bench error is that motor's held-out fit error, so it says how much to trust the motor model the answer rests on. The speeds themselves are simulated. Sorted by fit error, so the answer leans on the motors this repository can vouch for first. The usable
column is the audit's verdict, and {n_usable} of the {len(motors)} fitted motors clear every bar; the rest are fitted but their own standard errors or their pooled voltages say not to quote a car number from them.</p>
  </div>
</div>

<h2>Measured side: held-out propeller validation</h2>
<p class="note"><span class="badge meas">measured</span> Fit on every propeller but one, score on the one left out. {audit['scored']} of {audit['considered']} candidate motors had enough usable bench rows. Median error {summ['median_err_speed_pct']:.1f}%, best {summ['best_err_speed_pct']:.1f}%, worst {summ['worst_err_speed_pct']:.1f}%.</p>
<table><tr><th>motor</th><th>kv label</th><th>R mOhm</th><th>fitted Kv</th><th>speed err</th><th>Ke spread</th><th>current err</th><th>rows train/test</th></tr>
{table_rows}
</table>
<p class="note">The Ke spread column is how far apart the back-EMF constants are that each of a motor's propellers implies on its own, largest over smallest: one motor measured honestly gives about 1.0, and a wide spread is why a row can be badly wrong however the fit is done. It tracks the held-out error (rank correlation {summ['rank_corr_err_vs_ke_spread']:.2f}), which is why it sits beside it.</p>
<p class="note">Data: FPV-DB open dataset, CC BY 4.0, https://fpv-db.com. The bench data is propellers, not wheels: the fitted resistance and back-EMF constant transfer to a wheel because the voltage equation does not contain the load, but the accuracy beside each motor was measured at propeller operating points, so the default motor is the best-fitting one and not a validated car motor. Code licence not chosen yet.</p>
</div>
<script>
const MOTORS = {jsonout.dumps(motors)};
const sel = document.getElementById('motor');
MOTORS.forEach((m, k) => {{ const o = document.createElement('option'); o.value = k; o.textContent = m.m + ' (KV ' + m.kv + ')'; sel.appendChild(o); }});
const el = id => document.getElementById(id);
const G = 9.81, RHO = 1.225;

function simulate(motor, p) {{
  const dt = 0.005, tEnd = 40;
  // the drive's own loss is a bus scale: the same current flows through the bridge as through the
  // winding, so a constant efficiency is exactly a lower bus (drivelab/vehicle.py, esc_efficiency)
  const vbus = p.v * (p.esc === undefined ? 1 : p.esc);
  let v = 0, t = 0, t10 = null, traction = false, tTraction = 0, vRelease = null;
  const trace = [];
  while (t < tEnd) {{
    const wm = v / p.wheel * p.gear;
    // a bridge's own drop is a constant in series with the winding: it comes off the voltage
    // before the resistance does, so it costs the same at every current (drivelab/vehicle.py,
    // esc_drop_v)
    const iAvail = (vbus - (p.drop || 0) - motor.Ke * wm) / (motor.R + p.rpack);
    const i = Math.max(0, Math.min(p.current, iAvail));
    const mEff = p.mass + p.gear * p.gear * p.ri / (p.wheel * p.wheel);
    const torque = motor.Ke * i;
    let f = torque * p.gear * 0.9 / p.wheel;
    const fTraction = 0.9 * p.mass * G;
    if (f > fTraction) {{ f = fTraction; traction = true; tTraction += dt; }}
    else if (traction && vRelease === null) {{ vRelease = v; }}
    const fRoll = 0.02 * p.mass * G;
    const fGrade = p.mass * G * Math.sin(Math.atan(p.grade / 100));
    const fDrag = 0.5 * RHO * 0.9 * 0.05 * v * v;
    const a = (f - fRoll - fGrade - fDrag) / mEff;
    if (a < 0.02 && v > 0) break;
    v = Math.max(0, v + a * dt); t += dt;
    if (t10 === null && v >= 10) t10 = t;
    if (Math.round(t * 100) % 5 === 0) trace.push([t, v * 3.6]);
  }}
  const wm = v / p.wheel * p.gear;
  const iTop = Math.max(0, Math.min(p.current,
    (vbus - (p.drop || 0) - motor.Ke * wm) / (motor.R + p.rpack)));
  return {{ top: v * 3.6, t10, iTop, trace, traction, tTraction, vRelease }};
}}

function niceStep(span, ticks) {{
  const raw = span / ticks;
  if (!(raw > 0)) return 1;
  const mag = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / mag;
  const mult = n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10;
  return mult * mag;
}}

function draw(trace, label) {{
  const c = el('c'), ctx = c.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  const box = c.getBoundingClientRect();
  const W = Math.round(box.width) || 700, H = Math.round(box.height) || 340;
  if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) {{
    c.width = Math.round(W * dpr); c.height = Math.round(H * dpr);
  }}
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  const L = 84, R = 26, T = 54, B = 72;
  const pw = Math.max(W - L - R, 10), ph = Math.max(H - T - B, 10);
  const tEnd = Math.max(...trace.map(p => p[0]), 0.5);
  const vPeak = Math.max(...trace.map(p => p[1]), 1);
  const vStep = niceStep(vPeak * 1.08, 4), vMax = Math.max(Math.ceil(vPeak * 1.08 / vStep) * vStep, vStep);
  const tStep = niceStep(tEnd, 5), tMax = Math.max(Math.ceil(tEnd / tStep) * tStep, tStep);
  const X = t => L + (t / tMax) * pw, Y = v => T + ph - (v / vMax) * ph;
  const font = '-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif';

  ctx.font = '13px ' + font;
  ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
  for (let v = 0; v <= vMax + 1e-9; v += vStep) {{
    const y = Math.round(Y(v)) + 0.5;
    ctx.strokeStyle = v === 0 ? '#39434f' : '#1c232b';
    ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(L + pw, y); ctx.stroke();
    ctx.fillStyle = '#9aa7b4';
    ctx.fillText(String(Math.round(v * 100) / 100), L - 12, y);
  }}

  ctx.textAlign = 'center'; ctx.textBaseline = 'top';
  for (let t = 0; t <= tMax + 1e-9; t += tStep) {{
    const x = Math.round(X(t)) + 0.5;
    ctx.strokeStyle = '#1c232b';
    ctx.beginPath(); ctx.moveTo(x, T); ctx.lineTo(x, T + ph); ctx.stroke();
    ctx.fillStyle = '#9aa7b4';
    const txt = tStep < 1 ? t.toFixed(2) : String(Math.round(t * 100) / 100);
    ctx.fillText(txt, Math.min(Math.max(x, L + 12), L + pw - 12), T + ph + 12);
  }}

  ctx.fillStyle = '#c3ccd6';
  ctx.fillText('time (s)', L + pw / 2, H - 20);
  ctx.save();
  ctx.translate(24, T + ph / 2); ctx.rotate(-Math.PI / 2);
  ctx.fillText('speed (km/h)', 0, 0);
  ctx.restore();

  ctx.strokeStyle = '#7ee2a8'; ctx.lineWidth = 2.5; ctx.lineJoin = 'round'; ctx.beginPath();
  trace.forEach((p, i) => {{
    i ? ctx.lineTo(X(p[0]), Y(p[1])) : ctx.moveTo(X(p[0]), Y(p[1]));
  }});
  ctx.stroke();

  ctx.textBaseline = 'middle';
  ctx.textAlign = 'left';
  ctx.fillStyle = '#e6edf3'; ctx.font = '600 15px ' + font;
  ctx.fillText(label, L, 26);
  ctx.textAlign = 'right';
  ctx.fillStyle = '#e8c07d'; ctx.font = '12px ' + font;
  ctx.fillText('simulated', L + pw, 26);
}}

function updatePicker() {{
  const target = +el('tspeed').value, gear = +el('tgear').value;
  el('tspeedv').textContent = target;
  el('tgearv').textContent = gear.toFixed(1);
  const p = {{ v: +el('v').value, gear: gear, wheel: +el('w').value, mass: +el('m').value, current: +el('i').value, rpack: +el('rp').value / 1000, drop: +el('drop').value, grade: +el('gr').value, ri: +el('ri').value * 1e-7, esc: +el('esc').value / 100 }};
  const hits = [];
  MOTORS.forEach((m) => {{
    const r = simulate(m, p);
    if (r.top >= target) hits.push({{ m: m, r: r }});
  }});
  hits.sort((a, b) => a.m.e - b.m.e);
  el('nreach').textContent = hits.length + ' of ' + MOTORS.length;
  const rows = hits.slice(0, 8).map((h) => '<tr><td>' + h.m.m + '</td><td>' + h.m.kv + '</td><td>' +
    h.m.kvfit + '</td><td>' + h.m.e.toFixed(1) + '% speed, ' + h.m.ec.toFixed(2) + ' A</td><td' +
    (h.m.bad.length ? ' class="warn">fails ' + h.m.bad.join(', ') : '>yes') + '</td><td>' +
    h.r.top.toFixed(1) + ' km/h</td><td>' + (h.r.t10 === null ? 'not reached' : h.r.t10.toFixed(2) + ' s') +
    '</td></tr>');
  el('reachrows').innerHTML = rows.length ? rows.join('') :
    '<tr><td colspan="7">no fitted motor reaches ' + target + ' km/h with this car</td></tr>';
}}

function update() {{
  const m = MOTORS[+sel.value];
  const p = {{ v: +el('v').value, gear: +el('g').value, wheel: +el('w').value, mass: +el('m').value, current: +el('i').value, rpack: +el('rp').value / 1000, drop: +el('drop').value, grade: +el('gr').value, ri: +el('ri').value * 1e-7, esc: +el('esc').value / 100 }};
  el('vv').textContent = p.v.toFixed(1); el('gv').textContent = p.gear.toFixed(1);
  el('wv').textContent = Math.round(p.wheel*1000) + ' mm'; el('mv').textContent = p.mass.toFixed(1);
  el('iv').textContent = p.current;
  el('rpv').textContent = Math.round(p.rpack * 1000);
  el('dropv').textContent = p.drop.toFixed(1);
  el('escv').textContent = Math.round(p.esc * 100) + '%';
  el('grv').textContent = p.grade + '%';
  el('riv').textContent = Math.round(p.ri * 1e7);
  el('fiterr').textContent = m.e.toFixed(1) + '% speed, ' + m.ec.toFixed(2) + ' A';
  const usable = el('usable');
  usable.textContent = m.bad.length ? 'no, fails ' + m.bad.join(', ') : 'yes, all five bars';
  usable.className = m.bad.length ? 'warn' : '';
  const r = simulate(m, p);
  el('top').textContent = r.top.toFixed(1) + ' km/h';
  el('t10').textContent = r.t10 === null ? 'not reached' : r.t10.toFixed(2) + ' s';
  el('itop').textContent = r.iTop.toFixed(1) + ' A';
  el('trac').textContent = (r.t10 === null || r.t10 <= 0) ? '—'
    : Math.round(100 * Math.min(1, r.tTraction / r.t10)) + '% of 0-10 s';
  draw(r.trace, m.m);
}}
['motor','v','g','w','m','i','rp','esc'].forEach(id => {{ el(id).addEventListener('input', update); }});
['tspeed','tgear','v','w','m','i','rp','esc'].forEach(id => {{ el(id).addEventListener('input', updatePicker); }});
update();
updatePicker();
</script>
</body></html>
"""
out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(root, "demo/index.html")
open(out, "w").write(doc)
print("wrote", out, len(doc), "bytes")
