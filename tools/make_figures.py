"""Regenerate every README figure from the committed result files.

Inputs are committed result files only, so the figures can be rebuilt without the
dataset:

    results/fit_results.json    per-motor fit, held-out score, held-out predictions
    results/vehicle_sim.json    one simulated vehicle run

Outputs:

    results/validation.png      held-out parity for the best motor + error of all 51
    results/error_landscape.png labelled vs fitted Kv, and error vs amount of bench data
    results/gear_map.png        simulated gear-ratio sweep
    results/gear_sweep.gif      animated gear sweep, dark to match the demo page
    results/thermal_derating.png  continuous current against the assumed thermal path

Run: python3 tools/make_figures.py
"""
import json
import math
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap, LogNorm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from drivelab import audit, thermal, vehicle

INK = "#0d1117"
SLATE = "#57606a"
GRID = "#e6eaee"
ACCENT = "#e8590c"
TEAL = "#0b7285"
AMBER = "#b45309"

plt.rcParams.update({
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "savefig.facecolor": "white",
    "font.family": "DejaVu Sans",
    "font.size": 10.5,
    "axes.edgecolor": "#b6bfc9",
    "axes.labelcolor": INK,
    "axes.titlecolor": INK,
    "xtick.color": SLATE,
    "ytick.color": SLATE,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.8,
    "axes.axisbelow": True,
})

FIT = json.load(open(os.path.join(ROOT, "results", "fit_results.json")))
ROWS = FIT["rows"]
SUM = FIT["summary"]
BEST = ROWS[0]


def short(name, limit=34):
    return name if len(name) <= limit else name[: limit - 1] + "\u2026"


# ---------------------------------------------------------------- validation
def fig_validation():
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.4, 5.9), dpi=170,
                                   gridspec_kw={"width_ratios": [1, 1.35]})

    pairs = np.array(BEST["holdout"]["rpm"], dtype=float)
    meas, pred = pairs[:, 0], pairs[:, 1]
    lim = max(meas.max(), pred.max()) * 1.08
    lo = 0.0
    ax1.fill_between([lo, lim], [lo * 0.9, lim * 0.9], [lo * 1.1, lim * 1.1],
                     color=TEAL, alpha=0.10, lw=0, label="\u00b110% band")
    ax1.plot([lo, lim], [lo, lim], color=SLATE, lw=1.0, ls="--", label="perfect prediction")
    ax1.scatter(meas, pred, s=42, color=TEAL, edgecolor="white", linewidth=0.8, zorder=3)
    ax1.set_xlim(lo, lim)
    ax1.set_ylim(lo, lim)
    ax1.set_xlabel("measured rpm, held-out propeller")
    ax1.set_ylabel("predicted rpm")
    ax1.set_title("Best group: %s" % short(BEST["motor"], 40), loc="left", fontsize=12,
                  fontweight="bold", pad=10)
    ax1.text(0.03, 0.95,
             "%s held out\nmedian speed error %.1f%%\n%d rows never used in the fit"
             % (BEST["held_out_prop"], BEST["err_speed_pct"], BEST["n_test"]),
             transform=ax1.transAxes, va="top", ha="left", fontsize=9.5, color=SLATE)
    ax1.legend(loc="lower right", frameon=False, fontsize=9)

    errs = np.array([r["err_speed_pct"] for r in ROWS])
    order = np.argsort(errs)
    xmin = max(errs.min() * 0.6, 0.3)
    for i, idx in enumerate(order):
        r = ROWS[idx]
        color = ACCENT if r.get("kv_label_mismatch") else TEAL
        ax2.plot(errs[idx], i, "o", ms=5.0, color=color, mec="white", mew=0.7, zorder=3)
    ax2.set_xscale("log")
    ax2.set_xlim(xmin, 320)
    ax2.set_ylim(-2.5, len(ROWS) + 1.5)
    ax2.set_yticks([])
    ax2.set_xlabel("median held-out speed error (%, log scale)")
    ax2.set_title("All %d scored motors, worst at the top" % len(ROWS), loc="left",
                  fontsize=12, fontweight="bold", pad=10)
    med = SUM["median_err_speed_pct"]
    ax2.axvline(med, color=INK, lw=1.0, ls=":")
    ax2.text(med * 1.07, len(ROWS) - 7.0, "median %.1f%%" % med, fontsize=9, color=INK)
    best_i, worst_i = 0, len(ROWS) - 1
    rb, rw = ROWS[order[0]], ROWS[order[-1]]
    ax2.annotate("best: %s  %.1f%%" % (short(rb["motor"], 24), rb["err_speed_pct"]),
                 xy=(errs[order[0]], best_i), xytext=(10, 4), textcoords="offset points",
                 fontsize=8.8, color=SLATE, va="center")
    ax2.annotate("worst: %s  %.1f%%" % (short(rw["motor"], 22), rw["err_speed_pct"]),
                 xy=(errs[order[-1]], worst_i), xytext=(-8, 8), textcoords="offset points",
                 fontsize=8.8, color=SLATE, ha="right")
    ax2.text(0.02, 0.995, "teal = fitted Kv within 40% of the printed label\n"
                          "orange = the label disagrees with the bench fit",
             transform=ax2.transAxes, fontsize=8.6, color=SLATE, va="top")
    fig.tight_layout()
    out = os.path.join(ROOT, "results", "validation.png")
    fig.savefig(out)
    plt.close(fig)
    print("wrote", out)


# ----------------------------------------------------------- error landscape
def fig_landscape():
    pts = [r for r in ROWS if r.get("kv_label")]
    label = np.array([float(r["kv_label"]) for r in pts])
    fitted = np.array([r["kv_fit"] for r in pts])
    err = np.array([r["err_speed_pct"] for r in pts])
    ntrain = np.array([r["n_train"] for r in pts])

    cmap = LinearSegmentedColormap.from_list("dl", ["#a9d3d8", "#0b7285", "#e8590c"])
    norm = LogNorm(vmin=max(err.min(), 0.5), vmax=err.max())

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.4, 5.6), dpi=170,
                                   gridspec_kw={"width_ratios": [1.05, 1]})

    lo, hi = 300.0, 9000.0
    ax1.fill_between([lo, hi], [lo * 0.6, hi * 0.6], [lo * 1.4, hi * 1.4],
                     color=SLATE, alpha=0.09, lw=0, label="label within \u00b140% of fit")
    ax1.plot([lo, hi], [lo, hi], color=SLATE, lw=1.0, ls="--", label="label = fit")
    sc = ax1.scatter(label, fitted, c=err, cmap=cmap, norm=norm, s=34 + ntrain * 0.9,
                     edgecolor="white", linewidth=0.7, zorder=3)
    ax1.set_xscale("log")
    ax1.set_yscale("log")
    ax1.set_xlim(lo, hi)
    ax1.set_ylim(lo, hi)
    ax1.set_xlabel("Kv printed on the datasheet (rpm/V)")
    ax1.set_ylabel("Kv from the bench fit (rpm/V)")
    ax1.set_title("The label is not the measurement", loc="left", fontsize=12,
                  fontweight="bold", pad=10)
    mism = [r for r in pts if r.get("kv_label_mismatch")]
    ax1.text(0.03, 0.96, "%d of %d motors: bench fit misses the printed Kv by >40%%\n"
                         "median fitted / labelled = %.2f"
             % (len(mism), len(pts), SUM["median_kv_fit_over_label"]),
             transform=ax1.transAxes, va="top", fontsize=9.5, color=SLATE)
    ax1.legend(loc="lower right", frameon=False, fontsize=8.8)
    cb = fig.colorbar(sc, ax=ax1, pad=0.02, fraction=0.045)
    cb.set_label("held-out speed error (%)", color=SLATE, fontsize=9)
    cb.ax.tick_params(labelsize=8.5, colors=SLATE)
    cb.outline.set_edgecolor("#d0d7de")

    ax2.scatter(err, [r["err_current_abs_a"] for r in pts], s=34, color=TEAL, alpha=0.75,
                edgecolor="white", linewidth=0.6)
    ax2.set_xscale("log")
    ax2.set_yscale("log")
    ax2.set_xlabel("held-out speed error (%)")
    ax2.set_ylabel("held-out current error (A)")
    ax2.set_title("Speed and current fail independently", loc="left", fontsize=12,
                  fontweight="bold", pad=10)
    ax2.axvline(SUM["median_err_speed_pct"], color=INK, lw=1.0, ls=":")
    ax2.axhline(SUM["median_err_current_abs_a"], color=INK, lw=1.0, ls=":")
    ax2.text(SUM["median_err_speed_pct"] * 1.06, ax2.get_ylim()[1] * 0.55,
             "median %.1f%%" % SUM["median_err_speed_pct"], fontsize=8.8, color=INK)
    ax2.text(ax2.get_xlim()[0] * 1.05, SUM["median_err_current_abs_a"] * 1.1,
             "median %.1f A" % SUM["median_err_current_abs_a"], fontsize=8.8, color=INK)
    ce = [r["err_current_abs_a"] for r in pts if r["err_current_abs_a"]]
    xe = [r["err_speed_pct"] for r in pts if r["err_current_abs_a"]]
    rho2 = float(np.corrcoef(np.log(xe), np.log(ce))[0, 1])
    ax2.text(0.03, 0.06, "log-log correlation %.2f: the two errors move together,\n"
                         "but current stays the weak output (median %.1f A)"
             % (rho2, SUM["median_err_current_abs_a"]),
             transform=ax2.transAxes, fontsize=9, color=SLATE)
    fig.tight_layout()
    out = os.path.join(ROOT, "results", "error_landscape.png")
    fig.savefig(out)
    plt.close(fig)
    print("wrote", out, "speed-current r=%.2f" % rho2)


# --------------------------------------------------------------- gear sweep
def gear_curves(gears, battery=11.1, wheel=0.035, mass=1.2, current=30.0, target=10.0):
    motor = {"Ke": BEST["Ke"], "R_ohm": BEST["R_mohm"] / 1000.0}
    out = []
    for g in gears:
        r = vehicle.simulate(motor, battery_v=battery, gear_ratio=g, wheel_radius_m=wheel,
                             mass_kg=mass, current_limit_a=current, t_end=25, dt=0.002,
                             target_speed_mps=target)
        tr = [(p["t"], p["v"] * 3.6) for p in r["trace"]]
        out.append({
            "gear": g,
            "top_kmh": r["simulated_top_speed_kmh"],
            "t_target": r["simulated_0_to_target_s"],
            "i_top": r["current_at_top_speed_a"],
            "trace": tr,
        })
    return out


def fig_gear_map():
    gears = [1 + 0.5 * i for i in range(27)]
    data = gear_curves(gears)
    g = np.array([d["gear"] for d in data])
    top = np.array([d["top_kmh"] for d in data])
    tt = np.array([d["t_target"] if d["t_target"] else np.nan for d in data])
    it = np.array([d["i_top"] for d in data])

    fig, ax = plt.subplots(1, 3, figsize=(13.4, 4.3), dpi=170)
    fig.suptitle("One motor, one 1.2 kg car on 11.1 V with 35 mm wheels: the gear ratio decides "
                 "top speed, launch time and current  \u00b7  simulated, not validated",
                 x=0.006, ha="left", fontsize=10.5, color=SLATE, y=0.995)

    peak = int(np.argmax(top))
    ax[0].plot(g, top, color=TEAL, lw=2.0)
    ax[0].plot(g[peak], top[peak], "o", color=ACCENT, ms=6, zorder=3)
    ax[0].annotate("%.0f km/h at gear %.1f" % (top[peak], g[peak]),
                   xy=(g[peak], top[peak]), xytext=(46, -30), textcoords="offset points",
                   fontsize=9, color=ACCENT, ha="left",
                   arrowprops=dict(arrowstyle="-", color=ACCENT, lw=0.8,
                                   shrinkA=0, shrinkB=3))
    ax[0].set_title("Simulated top speed", loc="left", fontsize=11.5, fontweight="bold", pad=8)
    ax[0].set_ylabel("km/h")
    ax[0].set_ylim(0, top.max() * 1.12)

    reach = np.isfinite(tt)
    ax[1].plot(g[reach], tt[reach], color=TEAL, lw=2.0)
    ax[1].set_title("Simulated 0 to 10 m/s", loc="left", fontsize=11.5, fontweight="bold", pad=8)
    ax[1].set_ylabel("seconds")
    ax[1].set_ylim(0, np.nanmax(tt) * 1.15)
    if (~reach).any():
        gx = g[~reach].min()
        ax[1].axvspan(gx, g.max(), color=SLATE, alpha=0.07, lw=0)
        ax[1].text(gx + 0.3, np.nanmax(tt) * 0.55, "10 m/s never reached", fontsize=8.8,
                   color=SLATE)

    ax[2].plot(g, it, color=TEAL, lw=2.0)
    ax[2].axhline(30.0, color=ACCENT, lw=1.0, ls="--")
    ax[2].text(g[0] + 0.2, 28.4, "30 A current limit", fontsize=8.8, color=ACCENT, va="top")
    ax[2].set_title("Current at top speed", loc="left", fontsize=11.5, fontweight="bold", pad=8)
    ax[2].set_ylabel("A")
    ax[2].set_ylim(0, 34)

    for a in ax:
        a.set_xlabel("gear ratio (motor : wheel)")
        a.axvline(6.0, color=SLATE, lw=0.8, ls=":")
    ax[0].text(6.15, 2.0, "demo default", fontsize=8.6, color=SLATE)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    out = os.path.join(ROOT, "results", "gear_map.png")
    fig.savefig(out)
    plt.close(fig)
    print("wrote", out)


def fig_gear_gif():
    gears = [2, 3, 4, 5, 6, 8, 10, 12]
    data = gear_curves(gears)
    ymax = max(d["top_kmh"] for d in data) * 1.14
    tmax = 12.0
    bg, fg, grid, dim = "#0d1117", "#e6edf3", "#232a33", "#8b949e"
    live, past = "#3fb950", "#3d4a57"

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.4, 3.7), dpi=110,
                                   gridspec_kw={"width_ratios": [1.55, 1]})

    def style(a):
        a.set_facecolor(bg)
        for sp in a.spines.values():
            sp.set_color(grid)
        a.tick_params(colors=dim, labelsize=8.5)
        a.grid(color=grid, lw=0.7)
        a.set_axisbelow(True)
        a.xaxis.label.set_color(dim)
        a.yaxis.label.set_color(dim)

    def frame(i):
        for a in (ax1, ax2):
            a.clear()
            style(a)
        d = data[i]
        for other in data[:i]:
            ax1.plot([p[0] for p in other["trace"]], [p[1] for p in other["trace"]],
                     color=past, lw=1.1, solid_capstyle="round")
        ax1.plot([p[0] for p in d["trace"]], [p[1] for p in d["trace"]],
                 color=live, lw=2.3, solid_capstyle="round")
        ax1.set_xlim(0, tmax)
        ax1.set_ylim(0, ymax)
        ax1.set_xlabel("time (s)", fontsize=9)
        ax1.set_ylabel("speed (km/h)", fontsize=9)
        ax1.set_title("gear ratio %g   \u00b7   top speed %.0f km/h" % (d["gear"], d["top_kmh"]),
                      loc="left", fontsize=11, fontweight="bold", color=fg)

        ax2.plot([x["gear"] for x in data], [x["top_kmh"] for x in data],
                 color=past, lw=1.4, zorder=1)
        ax2.axvline(d["gear"], color=grid, lw=0.8, zorder=0)
        ax2.plot(d["gear"], d["top_kmh"], "o", color=live, ms=9, zorder=3)
        right_side = d["gear"] < 9
        ax2.annotate("%.0f km/h" % d["top_kmh"], xy=(d["gear"], d["top_kmh"]),
                     xytext=(11 if right_side else -11, 4), textcoords="offset points",
                     ha="left" if right_side else "right",
                     fontsize=9.5, fontweight="bold", color=live)
        ax2.set_xlim(1.4, 12.6)
        ax2.set_ylim(0, ymax)
        ax2.set_xlabel("gear ratio", fontsize=9)
        ax2.set_title("top speed vs gear", loc="left", fontsize=11, fontweight="bold", color=fg)
        fig.patch.set_facecolor(bg)
        fig.text(0.012, 0.975, "drivelab   \u00b7   simulated gear-ratio sweep, not validated "
                               "against a real car", fontsize=8.6, color=dim, ha="left")
        return []

    fig.subplots_adjust(left=0.09, right=0.985, top=0.83, bottom=0.16, wspace=0.28)
    from matplotlib.animation import FuncAnimation, PillowWriter
    anim = FuncAnimation(fig, frame, frames=len(data), interval=760, blit=False)
    out = os.path.join(ROOT, "results", "gear_sweep.gif")
    anim.save(out, writer=PillowWriter(fps=1.3))
    plt.close(fig)

    # A GIF carries one 256-colour palette for the whole file. Pillow picks it per
    # frame, which greys out the thin bright titles, so rebuild the file on a single
    # palette taken from every frame.
    from PIL import Image, ImageSequence
    src = Image.open(out)
    frames = [f.convert("RGB") for f in ImageSequence.Iterator(src)]
    w, h = frames[0].size
    sheet = Image.new("RGB", (w, h * len(frames)))
    for i, f in enumerate(frames):
        sheet.paste(f, (0, i * h))
    palette = sheet.quantize(colors=255, method=Image.MEDIANCUT)
    quantised = [f.quantize(palette=palette, dither=Image.NONE) for f in frames]
    quantised[0].save(out, save_all=True, append_images=quantised[1:],
                      duration=src.info.get("duration", 770), loop=0, optimize=True)
    print("wrote", out, os.path.getsize(out), "bytes")


def fig_thermal():
    """What the assumed thermal path is worth: the answer moves a lot with it."""
    with open(os.path.join(ROOT, "results", "fit_results.json")) as fh:
        rows = json.load(fh)["rows"]
    picks = rows[:3]
    rth = np.linspace(0.4, 5.0, 80)
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.1))

    for r, colour in zip(picks, (TEAL, ACCENT, AMBER)):
        R = r["R_mohm"] / 1000.0
        cur = [thermal.continuous_current(R, x) for x in rth]
        ax[0].plot(rth, cur, lw=2.2, color=colour, label=short(r["motor"], 26))
        ax[0].plot([2.0], [thermal.continuous_current(R, 2.0)], "o", color=colour, ms=6)
    ax[0].axvline(2.0, color=SLATE, lw=1, ls=":")
    ax[0].text(2.06, ax[0].get_ylim()[1] * 0.96, "assumed 2 K/W", fontsize=9, color=SLATE, va="top")
    ax[0].set_xlabel("thermal resistance (K/W)")
    ax[0].set_ylabel("continuous current (A)")
    ax[0].set_title("One assumed number moves the whole answer")
    ax[0].legend(fontsize=8.5, frameon=False)

    mult = np.linspace(1.0, 4.0, 120)
    ax[1].plot(mult, [thermal.duty_cycle(m, 1.0) for m in mult], lw=2.4, color=TEAL)
    ax[1].set_xlabel("peak current as a multiple of the continuous limit")
    ax[1].set_ylabel("fraction of the time allowed")
    ax[1].set_title("Average heating: duty falls with the square of the peak")
    for m in (2.0, 3.0):
        ax[1].plot([m], [thermal.duty_cycle(m, 1.0)], "o", color=ACCENT, ms=6)
        ax[1].text(m + 0.08, thermal.duty_cycle(m, 1.0) + 0.03,
                   "%.0f%% at %.0fx" % (100 * thermal.duty_cycle(m, 1.0), m),
                   fontsize=9, color=ACCENT)
    ax[1].set_ylim(0, 1.05)
    ax[1].grid(True, color=GRID, lw=0.8)
    ax[0].grid(True, color=GRID, lw=0.8)

    fig.tight_layout()
    out = os.path.join(ROOT, "results", "thermal_derating.png")
    fig.savefig(out, dpi=140, bbox_inches="tight")
    plt.close(fig)
    print("wrote", out)


def fig_audit():
    """How many fitted groups are usable, and what the residual says about the rest."""
    with open(os.path.join(ROOT, "results", "fit_results.json")) as fh:
        rows = json.load(fh)["rows"]
    fun = audit.funnel(rows)
    groups = audit.table(rows)

    fig, ax = plt.subplots(1, 2, figsize=(11.2, 4.2))

    labels = [s["label"] for s in fun["steps"]]
    counts = [s["n"] for s in fun["steps"]]
    ys = list(range(len(labels)))[::-1]
    # a bar is highlighted only when it actually removed groups
    colours = [TEAL] + [ACCENT if counts[i] < counts[i - 1] else TEAL
                        for i in range(1, len(counts))]
    ax[0].barh(ys, counts, color=colours, height=0.62)
    for y, c in zip(ys, counts):
        ax[0].text(c + 0.8, y, str(c), va="center", fontsize=9.5, color=SLATE)
    ax[0].set_yticks(ys)
    ax[0].set_yticklabels(labels, fontsize=9)
    ax[0].set_xlim(0, counts[0] * 1.12)
    ax[0].set_xlabel("motor groups surviving")
    ax[0].set_title("%d of %d groups clear every bar" % (fun["usable"], counts[0]))
    ax[0].grid(True, axis="x", color=GRID, lw=0.8)

    xs = [100 * g["resid_rel"] for g in groups if g["resid_rel"] is not None]
    es = [g["err_speed_pct"] for g in groups if g["resid_rel"] is not None]
    ok = [g["passes"] for g in groups if g["resid_rel"] is not None]
    ax[1].scatter([x for x, k in zip(xs, ok) if not k], [e for e, k in zip(es, ok) if not k],
                  s=22, color=SLATE, alpha=0.55, lw=0, label="fails a bar")
    ax[1].scatter([x for x, k in zip(xs, ok) if k], [e for e, k in zip(es, ok) if k],
                  s=46, color=TEAL, lw=0, label="usable")
    ax[1].axvline(100 * audit.BARS[0][1], color=ACCENT, lw=1.3, ls="--")
    ax[1].text(100 * audit.BARS[0][1] * 1.06, ax[1].get_ylim()[1] * 0.55,
               "bar: %.0f%% of bus" % (100 * audit.BARS[0][1]), fontsize=9, color=ACCENT)
    ax[1].set_xscale("log")
    ax[1].set_yscale("log")
    ax[1].set_xlabel("residual of the measured rows (% of bus voltage, RMS)")
    ax[1].set_ylabel("held-out speed error (%)")
    ax[1].set_title("Residual predicts the error, and it is large for most groups")
    ax[1].grid(True, which="both", color=GRID, lw=0.6)
    ax[1].legend(fontsize=8.5, frameon=False, loc="lower right")

    fig.tight_layout()
    out = os.path.join(ROOT, "results", "audit.png")
    fig.savefig(out, dpi=140, bbox_inches="tight")
    plt.close(fig)
    print("wrote", out)


if __name__ == "__main__":
    fig_validation()
    fig_landscape()
    fig_gear_map()
    fig_gear_gif()
    fig_thermal()
    fig_audit()
