"""Generates all paper figures and the standalone graphical abstract in paper/.

Run from the repository root with:
    uv run python -m scripts.generate_paper_figures

Reads `ui/public/data/catalog.json`, `ui/public/data/series/*.json`, and
`results/benchmark_summary.json`, writes publication figures into
`paper/figures/` (PDF + PNG) and `paper/graphical_abstract.{png,pdf}`.
"""

import json
import shutil
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np

CATALOG_PATH = Path("ui/public/data/catalog.json")
SERIES_DIR = Path("ui/public/data/series")
BENCHMARK_PATH = Path("results/benchmark_summary.json")
BENCHMARK_FIG_DIR = Path("results/figures")
PAPER_FIG_DIR = Path("paper/figures")
GA_STEM = Path("paper/graphical_abstract")


def _configure_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 8.5,
            "axes.titlesize": 9.5,
            "axes.labelsize": 8.5,
            "legend.fontsize": 7.8,
            "xtick.labelsize": 7.8,
            "ytick.labelsize": 7.8,
            "axes.grid": True,
            "grid.alpha": 0.25,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )


def _save(fig: plt.Figure, out_stem: Path, dpi: int = 300) -> None:
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_stem.with_suffix(".png"), dpi=dpi, bbox_inches="tight")
    fig.savefig(out_stem.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)


def plot_fleet_routes(catalog: dict) -> None:
    """Four-panel grouped bar chart of 10-vehicle fuel savings on all 4 Turkish roads."""
    vehicles = catalog["vehicles"]
    short_names = [
        v["name"]
        .replace("2014 ", "")
        .replace("2018 ", "")
        .replace("2016 ", "")
        .replace("2013 ", "")
        .replace("2015 ", "")
        .replace(" 1.6L EcoBoost", " 1.6T")
        .replace(" 2.5L Turbo", " 2.5T")
        .replace(" 3.0L Diesel", " 3.0d")
        .replace("Chevrolet ", "Chevy ")
        for v in vehicles
    ]
    res = {(r["vehicleId"], r["routeId"]): r for r in catalog["results"]}
    routes = [
        ("ankara_nigde", "Ankara–Niğde (Motorway, 324 km)", "2% delay", "10% delay"),
        ("bursa_kutahya", "Bursa–Kütahya (Highway, 180 km)", "2% delay", "10% delay"),
        ("kas_kemer", "Kaş–Kemer (Coastal/Mountain, 140 km)", "2% delay", "10% delay"),
        ("sisli_pendik", "Şişli–Pendik (Istanbul Rush Hour, 38 km)", "2 s lag, 30 s MPC", "5 s lag, offline DP"),
    ]

    fig, axes = plt.subplots(2, 2, figsize=(10.5, 6.2), sharex=False)
    y = np.arange(len(vehicles))
    h = 0.26

    for ax, (rid, title, lbl_main, lbl_max) in zip(axes.ravel(), routes):
        gears_sav, main_sav, max_sav = [], [], []
        for v in vehicles:
            r = res[(v["id"], rid)]
            today = r["today"]["litresPer100Km"]
            gears_sav.append(100.0 * (today - r["gearsOnly"]["litresPer100Km"]) / today)
            main_sav.append(100.0 * (today - r["cases"][0]["litresPer100Km"]) / today)
            max_sav.append(100.0 * (today - r["cases"][-1]["litresPer100Km"]) / today)

        ax.barh(y + h, gears_sav, h, color="#94a3b8", label="Gears only (DP)")
        ax.barh(y, main_sav, h, color="#1f5a99", label=f"Speed + Gears ({lbl_main})")
        ax.barh(y - h, max_sav, h, color="#1b8a5a", label=f"Speed + Gears ({lbl_max})")
        ax.axvline(float(np.mean(main_sav)), color="#1f5a99", ls="--", lw=1.0, alpha=0.8)
        ax.set_yticks(y)
        ax.set_yticklabels(short_names, fontsize=7.5)
        ax.invert_yaxis()
        ax.set_xlabel("Fuel saved vs. today (%)")
        ax.set_title(title, fontweight="bold", pad=16)
        ax.legend(
            frameon=False,
            loc="lower center",
            bbox_to_anchor=(0.5, 1.00),
            ncol=3,
            fontsize=6.6,
            columnspacing=0.9,
            handletextpad=0.4,
        )

    fig.tight_layout()
    _save(fig, PAPER_FIG_DIR / "fig_fleet_routes")


def plot_trajectory_closeup(catalog: dict) -> None:
    """Three-panel physical trajectory close-up: Camry on Kaş–Kemer (5 km high-saving stretch)."""
    route = next(r for r in catalog["routes"] if r["id"] == "kas_kemer")
    series = json.loads((SERIES_DIR / "toyota_camry_2018_2_5__kas_kemer.json").read_text(encoding="utf-8"))

    tk = np.asarray(series["today"]["km"], dtype=float)
    tv = np.asarray(series["today"]["speedKmh"], dtype=float)
    tg = np.asarray(series["today"]["gear"], dtype=float)
    tl = np.asarray(series["today"]["litres"], dtype=float)

    pk = np.asarray(series["planned"]["km"], dtype=float)
    pv = np.asarray(series["planned"]["speedKmh"], dtype=float)
    pg = np.asarray(series["planned"]["gear"], dtype=float)
    pl = np.asarray(series["planned"]["litres"], dtype=float)

    ek = np.asarray(route["elevation"]["km"], dtype=float)
    em = np.asarray(route["elevation"]["metres"], dtype=float)

    # Interpolate onto a common 0.05 km distance grid to find the 5 km stretch with largest fuel saving
    km_grid = np.arange(0.0, min(tk[-1], pk[-1]), 0.05)
    utk, idx_t = np.unique(tk, return_index=True)
    upk, idx_p = np.unique(pk, return_index=True)
    tl_g = np.interp(km_grid, utk, tl[idx_t])
    pl_g = np.interp(km_grid, upk, pl[idx_p])
    saved_g = tl_g - pl_g
    win = int(round(5.0 / 0.05))
    window_gain = saved_g[win:] - saved_g[:-win]
    best_i = int(np.argmax(window_gain))
    x0, x1 = float(km_grid[best_i]), float(km_grid[best_i + win])

    mt = (tk >= x0) & (tk <= x1)
    mp = (pk >= x0) & (pk <= x1)
    me = (ek >= x0) & (ek <= x1)
    mg = (km_grid >= x0) & (km_grid <= x1)

    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(8.2, 5.4), sharex=True, gridspec_kw={"height_ratios": [1.3, 1.0, 1.0]})

    # (a) Speed + Road elevation on twin axis
    ax1.plot(tk[mt], tv[mt], color="#6b7280", lw=1.3, label="Today (brisk driver, factory-like gears)")
    ax1.plot(pk[mp], pv[mp], color="#1f5a99", lw=1.6, label="Optimized (Coarse-to-Fine DP, +2% delay)")
    ax1.fill_between(
        km_grid[mg],
        np.interp(km_grid[mg], upk, pv[idx_p]),
        np.interp(km_grid[mg], utk, tv[idx_t]),
        color="#1f5a99",
        alpha=0.10,
    )
    ax1.set_ylabel("Speed (km/h)")
    ax1.set_title(f"Physical Eco-Driving Mechanism: 2018 Toyota Camry on Kaş–Kemer (km {x0:.1f}–{x1:.1f})", fontweight="bold")
    ax1_r = ax1.twinx()
    ax1_r.fill_between(ek[me], em[me].min() - 10, em[me], color="#94a3b8", alpha=0.18)
    ax1_r.plot(ek[me], em[me], color="#64748b", lw=0.9, ls="--", label="Road elevation")
    ax1_r.set_ylabel("Elevation (m)", color="#64748b")
    ax1_r.tick_params(axis="y", colors="#64748b")
    ax1_r.spines["top"].set_visible(False)
    ax1.legend(frameon=True, facecolor="white", framealpha=0.9, edgecolor="none", loc="upper right")

    # (b) Gear selection
    ax2.step(tk[mt], tg[mt], where="post", color="#6b7280", lw=1.1, alpha=0.85, label="Today gear")
    ax2.step(pk[mp], pg[mp], where="post", color="#1f5a99", lw=1.4, label="Optimized gear")
    ax2.set_yticks(range(1, 9))
    ax2.set_ylim(0.5, 8.5)
    ax2.set_ylabel("Engaged gear")
    ax2.legend(frameon=True, facecolor="white", framealpha=0.9, edgecolor="none", loc="lower right")

    # (c) Cumulative fuel saved over this 12 km stretch
    local_saved = saved_g[mg] - saved_g[mg][0]
    ax3.fill_between(km_grid[mg], 0.0, local_saved, color="#1b8a5a", alpha=0.18)
    ax3.plot(km_grid[mg], local_saved, color="#1b8a5a", lw=1.8, label="Cumulative fuel saved on stretch")
    ax3.set_xlabel("Distance along Kaş–Kemer road (km)")
    ax3.set_ylabel("Fuel saved (L)")
    ax3.legend(frameon=True, facecolor="white", framealpha=0.9, edgecolor="none", loc="upper left")

    fig.tight_layout()
    _save(fig, PAPER_FIG_DIR / "fig_trajectory_closeup")


def plot_graphical_abstract(catalog: dict, bench: dict) -> None:
    """Clean 16:9 300-DPI IEEE Graphical Abstract summarizing problem, methods, and key results."""
    fig = plt.figure(figsize=(13.5, 7.2), dpi=300)
    fig.patch.set_facecolor("#f8fafc")

    # Main background axes for structured layout (0..1 x 0..1)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # Top title banner
    banner = mpatches.FancyBboxPatch(
        (0.018, 0.855), 0.964, 0.125, boxstyle="round,pad=0.008,rounding_size=0.015",
        facecolor="#0f2942", edgecolor="none"
    )
    ax.add_patch(banner)
    ax.text(
        0.50, 0.935,
        "Fuel-Optimal Speed and Gear Planning for Automatic Transmissions",
        color="white", fontsize=17.5, fontweight="bold", ha="center", va="center",
    )
    ax.text(
        0.50, 0.885,
        "Multi-Paradigm Optimization (Exact Bellman DP, MILP, Differential Evolution & Receding-Horizon MPC) on Measured EPA Data & Real Turkish Roads",
        color="#cbd5e1", fontsize=9.8, ha="center", va="center",
    )

    def add_card(x: float, y: float, w: float, h: float, title: str, accent: str) -> None:
        card = mpatches.FancyBboxPatch(
            (x, y), w, h, boxstyle="round,pad=0.006,rounding_size=0.015",
            facecolor="white", edgecolor="#cbd5e1", linewidth=1.2
        )
        ax.add_patch(card)
        header = mpatches.FancyBboxPatch(
            (x, y + h - 0.068), w, 0.068, boxstyle="round,pad=0.006,rounding_size=0.015",
            facecolor=accent, edgecolor="none"
        )
        ax.add_patch(header)
        # Flatten bottom corners of header strip
        flat = mpatches.Rectangle((x - 0.006, y + h - 0.074), w + 0.012, 0.025, facecolor=accent, edgecolor="none")
        ax.add_patch(flat)
        ax.text(x + w / 2, y + h - 0.036, title, color="white", fontsize=11.0, fontweight="bold", ha="center", va="center")

    # Three structured columns
    add_card(0.022, 0.075, 0.275, 0.750, "1. Problem & Measured Data", "#334155")
    add_card(0.327, 0.075, 0.346, 0.750, "2. Multi-Paradigm Optimization", "#1f5a99")
    add_card(0.703, 0.075, 0.275, 0.750, "3. Key Quantitative Results", "#1b8a5a")

    # Flow arrows between columns
    for x_arr in (0.300, 0.676):
        ax.annotate(
            "", xy=(x_arr + 0.023, 0.45), xytext=(x_arr - 0.002, 0.45),
            arrowprops=dict(arrowstyle="-|>,head_length=0.8,head_width=0.5", lw=2.5, color="#475569"),
        )

    # --- Column 1 Content ---
    c1_blocks = [
        ("10 Production Automatic Vehicles",
         "• 6-speed & 8-speed AT (NA, Turbo, Diesel)\n• EPA ALPHA fuel maps & torque converters\n• Validated vs. EPA bags & 10 Hz Camry tests"),
        ("4 Real Turkish Roads (OSRM + SRTM)",
         "• Ankara–Niğde motorway (324 km)\n• Bursa–Kütahya highway (180 km)\n• Kaş–Kemer coastal/mountain (140 km)\n• Şişli–Pendik rush hour (38 km, 18.6 km/h)"),
        ("Strict Physical Constraints",
         "• Engine RPM, full/closed torque limits\n• Min dwell (2 s), step ≤ 1, shift penalty (0.1 g)\n• Speed ceiling, accel/brake envelope\n• Zero overtaking (ahead = 0.000 m)"),
    ]
    y_cur = 0.715
    for heading, body in c1_blocks:
        box = mpatches.FancyBboxPatch(
            (0.036, y_cur - 0.165), 0.247, 0.175, boxstyle="round,pad=0.004,rounding_size=0.01",
            facecolor="#f1f5f9", edgecolor="#e2e8f0", lw=0.9
        )
        ax.add_patch(box)
        ax.text(0.048, y_cur - 0.015, heading, fontsize=9.2, fontweight="bold", color="#0f172a", va="top")
        ax.text(0.048, y_cur - 0.052, body, fontsize=7.9, color="#334155", va="top", linespacing=1.42)
        y_cur -= 0.215

    # --- Column 2 Content ---
    c2_blocks = [
        ("A. Gear Selection (Non-Convex Integer Sequential)",
         "#dbeafe", "#1e40af",
         "• Exact Bellman DP: O(T·G²·D) — solves 3 h trip in 0.37 s\n"
         "• Exact MILP (HiGHS): proves DP == MILP (0.00e+00 on 8\n"
         "  solved runs); DP is 7×–71× faster (MILP caps at 15 s)\n"
         "• Causal Online ECU (Differential Evolution): O(G)/step,\n"
         "  matches greedy fuel with 39–87% fewer open-road shifts (<1% gap)"),
        ("B. Open-Road Speed + Gear Co-Optimization (MIOCP)",
         "#e0f2fe", "#0369a1",
         "• Coarse-to-Fine Corridor DP (3 passes, ~11× finer grid)\n"
         "• Warm-started Lagrangian Relaxation for arrival time\n"
         "• Grid-converged within ±0.05%; strict ceiling clamping"),
        ("C. Rush-Hour Traffic Following (DP Oracle & MPC)",
         "#dcfce7", "#166534",
         "• Offline DP: 4× fine speed corridor (0.125 m/s) + 0.125 s lag\n"
         "• Multi-Step Fine MPC (0.25 m/s) + KE Terminal Cost-to-Go\n"
         "• Real-time latency: 3.3–6.2 ms/sim-s; 0 emergency moves\n"
         "• Multi-step braking lookahead: 0 collision & 0 brake excess"),
    ]
    y_cur = 0.720
    for heading, bg, title_col, body in c2_blocks:
        box = mpatches.FancyBboxPatch(
            (0.341, y_cur - 0.185), 0.318, 0.193, boxstyle="round,pad=0.004,rounding_size=0.01",
            facecolor=bg, edgecolor=title_col, lw=1.0, alpha=0.95
        )
        ax.add_patch(box)
        ax.text(0.352, y_cur - 0.013, heading, fontsize=8.8, fontweight="bold", color=title_col, va="top")
        ax.text(0.352, y_cur - 0.046, body, fontsize=7.6, color="#1e293b", va="top", linespacing=1.35)
        y_cur -= 0.215

    # --- Column 3 Content: Embedded Chart + KPI Badges ---
    # KPI Badges at top of Column 3
    kpis = [
        ("130 / 130", "Cases Improved\nvs. Coarse DP"),
        ("7–71×", "DP Speedup\nover Exact MILP"),
        ("0 Violations", "Ceiling, Brake,\nOvertaking, EM"),
    ]
    for idx_k, (big, sub) in enumerate(kpis):
        kx = 0.715 + idx_k * 0.086
        kbox = mpatches.FancyBboxPatch(
            (kx, 0.635), 0.080, 0.095, boxstyle="round,pad=0.003,rounding_size=0.008",
            facecolor="#ecfdf5", edgecolor="#10b981", lw=1.0
        )
        ax.add_patch(kbox)
        ax.text(kx + 0.040, 0.700, big, fontsize=9.2, fontweight="bold", color="#065f46", ha="center", va="center")
        ax.text(kx + 0.040, 0.658, sub, fontsize=6.5, color="#047857", ha="center", va="center", linespacing=1.2)

    # Embedded Mini Bar Chart: 10-Vehicle Mean Fuel Savings Across All 4 Roads
    ax_bar = fig.add_axes([0.728, 0.345, 0.232, 0.255])
    ax_bar.set_facecolor("white")
    res = {(r["vehicleId"], r["routeId"]): r for r in catalog["results"]}
    route_ids = ["ankara_nigde", "bursa_kutahya", "kas_kemer", "sisli_pendik"]
    r_labels = ["Ankara–\nNiğde", "Bursa–\nKütahya", "Kaş–\nKemer", "Şişli–\nPendik"]
    g_means, m_means, x_means = [], [], []
    for rid in route_ids:
        items = [res[(v["id"], rid)] for v in catalog["vehicles"]]
        g_means.append(float(np.mean([100 * (it["today"]["litresPer100Km"] - it["gearsOnly"]["litresPer100Km"]) / it["today"]["litresPer100Km"] for it in items])))
        m_means.append(float(np.mean([100 * (it["today"]["litresPer100Km"] - it["cases"][0]["litresPer100Km"]) / it["today"]["litresPer100Km"] for it in items])))
        x_means.append(float(np.mean([100 * (it["today"]["litresPer100Km"] - it["cases"][-1]["litresPer100Km"]) / it["today"]["litresPer100Km"] for it in items])))

    xb = np.arange(4)
    wb = 0.26
    ax_bar.bar(xb - wb, g_means, wb, color="#94a3b8", label="Gears only")
    b_m = ax_bar.bar(xb, m_means, wb, color="#1f5a99", label="Main case")
    b_x = ax_bar.bar(xb + wb, x_means, wb, color="#1b8a5a", label="Max flex")
    for bar, val in zip(b_m, m_means):
        ax_bar.text(bar.get_x() + bar.get_width() / 2 - 0.05, val + 0.6, f"{val:.1f}%", ha="center", va="bottom", fontsize=5.8, fontweight="bold", color="#1f5a99")
    for bar, val in zip(b_x, x_means):
        ax_bar.text(bar.get_x() + bar.get_width() / 2 + 0.05, val + 0.6, f"{val:.1f}%", ha="center", va="bottom", fontsize=5.8, color="#1b8a5a")
    ax_bar.set_xticks(xb)
    ax_bar.set_xticklabels(r_labels, fontsize=6.8)
    ax_bar.set_ylabel("Mean fuel saved (%)", fontsize=7.2)
    ax_bar.set_ylim(0, 33)
    ax_bar.set_title("10-Vehicle Mean Fuel Savings", fontsize=8.4, fontweight="bold", pad=6)
    ax_bar.legend(frameon=False, fontsize=6.5, loc="upper left")
    ax_bar.spines["top"].set_visible(False)
    ax_bar.spines["right"].set_visible(False)
    ax_bar.grid(axis="y", alpha=0.25)

    # Bottom takeaway box in Column 3
    takeaway = mpatches.FancyBboxPatch(
        (0.715, 0.095), 0.251, 0.200, boxstyle="round,pad=0.004,rounding_size=0.01",
        facecolor="#f8fafc", edgecolor="#cbd5e1", lw=0.9
    )
    ax.add_patch(takeaway)
    ax.text(0.725, 0.282, "Main Takeaway", fontsize=8.8, fontweight="bold", color="#0f172a", va="top")
    ax.text(
        0.725, 0.248,
        "• Gears alone save only 0.6–4.8% (modern\n"
        "  ATs are near-optimal at fixed speed).\n"
        "• Co-optimizing speed + gears unlocks\n"
        "  5.4–18.8% (main) up to 27.9% savings.\n"
        "• Real-time 5–30 s MPC captures 75–93%\n"
        "  of offline oracle gain at <6.2 ms/step.",
        fontsize=7.3, color="#334155", va="top", linespacing=1.35,
    )

    # Footer bar
    ax.text(
        0.50, 0.032,
        "CSE 413 Optimization Theory & Applications  •  Semih Avcı (Akdeniz University)  •  Fully Reproducible Python + EPA + OSRM/SRTM Codebase",
        color="#64748b", fontsize=8.2, ha="center", va="center",
    )

    _save(fig, GA_STEM, dpi=300)


def main() -> int:
    _configure_style()
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    bench = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))

    PAPER_FIG_DIR.mkdir(parents=True, exist_ok=True)
    # Sync existing benchmark figures into paper/figures/ so paper/ is self-contained for Overleaf
    for stem in ("fig_dp_milp_online_de", "fig_pareto_frontiers", "fig_ablation_coarse_to_fine"):
        for ext in (".pdf", ".png"):
            src = BENCHMARK_FIG_DIR / f"{stem}{ext}"
            if src.exists():
                shutil.copy2(src, PAPER_FIG_DIR / f"{stem}{ext}")

    plot_fleet_routes(catalog)
    plot_trajectory_closeup(catalog)
    plot_graphical_abstract(catalog, bench)
    print(f"Generated all paper figures in {PAPER_FIG_DIR} and graphical abstract at {GA_STEM}.{{png,pdf}}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
