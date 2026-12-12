"""Animated gear-ratio sweep for the README. Built from the same fitted motor and the same
simulation as the CLI, so the GIF shows real output rather than a drawing."""
import json, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from drivelab import vehicle

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fit = json.load(open(os.path.join(root, "results/fit_results.json")))
best = fit["rows"][0]
motor = {"Ke": best["Ke"], "R_ohm": best["R_mohm"] / 1000.0}
gears = [2, 3, 4, 5, 6, 8, 10, 12]
curves = {}
for g in gears:
    r = vehicle.simulate(motor, battery_v=11.1, gear_ratio=g, wheel_radius_m=0.035,
                         mass_kg=1.2, current_limit_a=30, t_end=12, dt=0.002,
                         target_speed_mps=10.0)
    curves[g] = ([(p["t"], p["v"] * 3.6) for p in r["trace"]], r["simulated_top_speed_kmh"])

YMAX = max(c[1] for c in curves.values()) * 1.12
fig, ax = plt.subplots(figsize=(7, 4.2))
ax.set_xlim(0, 12); ax.set_ylim(0, YMAX)
ax.set_xlabel("time (s)"); ax.set_ylabel("speed (km/h)")
ax.set_title("simulated, not validated: gear ratio sweep")
ax.grid(alpha=0.25)

def update(i):
    ax.clear()
    ax.set_xlim(0, 12); ax.set_ylim(0, YMAX)
    ax.set_xlabel("time (s)"); ax.set_ylabel("speed (km/h)")
    ax.set_title(f"simulated, not validated: gear ratio {gears[i]}  ·  top {curves[gears[i]][1]:.0f} km/h")
    ax.grid(alpha=0.25)
    for j in range(i + 1):
        g = gears[j]
        tr, top = curves[g]
        ax.plot([p[0] for p in tr], [p[1] for p in tr], lw=2.2 if j == i else 1.0,
                alpha=1.0 if j == i else 0.35, color="#1f77b4" if j < i else "#d62728")
    return []

anim = FuncAnimation(fig, update, frames=len(gears), interval=700, blit=False)
out = os.path.join(root, "results/gear_sweep.gif")
anim.save(out, writer=PillowWriter(fps=1.4))
print("wrote", out, os.path.getsize(out), "bytes")
