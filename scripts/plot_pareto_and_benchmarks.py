"""Generates publication-ready PNG/PDF figures from results/benchmark_summary.json.

Run from the repository root with:
    uv run python -m scripts.plot_pareto_and_benchmarks [--input results/benchmark_summary.json] [--outdir results/figures]
"""

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

DEFAULT_INPUT = Path("results/benchmark_summary.json")
DEFAULT_OUTDIR = Path("results/figures")

# Clean IEEE-friendly palette and typography
COLORS = {
    "dp": "#1f5a99",
    "milp": "#c0392b",
    "online": "#1b8a5a",
    "myopic": "#d97706",
    "factory": "#6b7280",
    "coarse": "#94a3b8",
    "refined": "#1f5a99",
}


def _configure_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.titlesize": 10,
            "axes.labelsize": 9,
            "legend.fontsize": 8,
            "xtick.labelsize": 8,
            "ytick.labelsize": 8,
            "axes.grid": True,
            "grid.alpha": 0.25,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )


def _save(fig: plt.Figure, outdir: Path, stem: str) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    fig.savefig(outdir / f"{stem}.png", dpi=300, bbox_inches="tight")
    fig.savefig(outdir / f"{stem}.pdf", bbox_inches="tight")
    plt.close(fig)


def plot_dp_vs_milp_scalability(data: dict, outdir: Path) -> None:
    """Two-panel figure: (a) DP vs MILP solve time scalability, (b) Online DE out-of-sample optimality gap."""
    rows = data["gearBenchmark"]
    camry = [r for r in rows if r["vehicleId"] == "toyota_camry_2018_2_5"]
    camry_sorted = sorted(camry, key=lambda r: r["intervals"])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.2, 3.6))

    ns = [r["intervals"] for r in camry_sorted]
    t_dp = [r["solveTimeMs"]["dp"] for r in camry_sorted]
    t_milp = [r["solveTimeMs"]["milpTotal"] for r in camry_sorted]
    t_de = [r["solveTimeMs"]["onlineDE"] for r in camry_sorted]
    milp_solved = [r.get("milpStatus", 0) == 0 for r in camry_sorted]

    ax1.plot(ns, t_milp, "-", color=COLORS["milp"], lw=1.4, alpha=0.55)
    solved_x = [n for n, ok in zip(ns, milp_solved) if ok]
    solved_y = [y for y, ok in zip(t_milp, milp_solved) if ok]
    timeout_x = [n for n, ok in zip(ns, milp_solved) if not ok]
    timeout_y = [y for y, ok in zip(t_milp, milp_solved) if not ok]
    if solved_x:
        ax1.plot(solved_x, solved_y, "o", color=COLORS["milp"], ms=6, label="Exact MILP (HiGHS, proven)")
    if timeout_x:
        ax1.plot(
            timeout_x,
            timeout_y,
            "o",
            mfc="white",
            mec=COLORS["milp"],
            mew=1.8,
            ms=6.5,
            label="MILP hit 15 s limit (unproven)",
        )
        ax1.axhline(15_000.0, color=COLORS["milp"], ls=":", lw=1.0, alpha=0.7)
    ax1.plot(ns, t_dp, "s-", color=COLORS["dp"], lw=1.8, label="Exact Bellman DP (proven)")
    ax1.plot(ns, t_de, "^--", color=COLORS["online"], lw=1.6, label="Online DE Policy ($O(G)$/step)")
    ax1.set_yscale("log")
    ax1.set_xlabel("Horizon length $T$ (seconds)")
    ax1.set_ylabel("Wall-clock runtime (ms, log scale)")
    ax1.set_title("(a) Runtime Scaling (2018 Camry 8AT)")
    ax1.legend(frameon=True, facecolor="white", framealpha=0.92, edgecolor="none", loc="center right", bbox_to_anchor=(0.99, 0.72), fontsize=7.3)

    # Panel (b): Penalized cost gap (fuel + 0.1 g/shift) vs Offline DP on the 3 fully unseen roads + Şişli–Pendik
    unseen = [r for r in rows if not r["inSampleForDE"]]
    routes = ["ankara_nigde", "bursa_kutahya", "kas_kemer", "sisli_pendik"]
    route_labels = ["Ankara–Niğde", "Bursa–Kütahya", "Kaş–Kemer", "Şişli–Pendik*"]

    def mean_gap(method_key: str) -> list[float]:
        out = []
        for rid in routes:
            vals = [
                100.0 * (r["penalizedCostG"][method_key] - r["penalizedCostG"]["dp"]) / r["penalizedCostG"]["dp"]
                for r in unseen
                if r["drive"] == rid
            ]
            out.append(float(np.mean(vals)))
        return out

    x = np.arange(len(routes))
    w = 0.25
    ax2.bar(x - w, mean_gap("factory"), w, color=COLORS["factory"], label="Factory-like baseline")
    ax2.bar(x, mean_gap("myopic"), w, color=COLORS["myopic"], label="Myopic (greedy fuel)")
    ax2.bar(x + w, mean_gap("onlineDE"), w, color=COLORS["online"], label="Online DE ECU (same fuel, −40–50% shifts)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(route_labels, rotation=15, ha="right")
    ax2.set_ylabel("Penalized cost gap vs. DP (fuel + 0.1 g/shift, %)")
    ax2.set_title("(b) Causal Controllers vs. Offline DP (3-Vehicle Mean)")
    ax2.legend(frameon=False, fontsize=7.5)

    fig.tight_layout()
    _save(fig, outdir, "fig_dp_milp_online_de")


def plot_pareto_frontiers(data: dict, outdir: Path) -> None:
    """Three-panel Pareto figure: (a) Fuel vs Shifts, (b) Fuel vs Delay, (c) Fuel vs Preview Horizon."""
    pareto = data["pareto"]
    fig, axes = plt.subplots(1, 3, figsize=(11.5, 3.5))

    # (a) Fuel vs Shifts
    ax = axes[0]
    for rid, label, color, marker in [
        ("sisli_pendik", "Şişli–Pendik (rush hour)", "#c0392b", "o"),
        ("kas_kemer", "Kaş–Kemer (mountain)", "#1f5a99", "s"),
    ]:
        pts = pareto["shiftPenaltyPareto"][rid]
        ax.plot([p["shiftsPerKm"] for p in pts], [p["litresPer100Km"] for p in pts], f"{marker}-", color=color, lw=1.6, label=label)
        knee = next(p for p in pts if abs(p["penaltyG"] - 0.1) < 1e-9)
        ax.scatter([knee["shiftsPerKm"]], [knee["litresPer100Km"]], s=55, zorder=5, edgecolor="black", facecolor="gold")
    ax.set_xlabel("Gear changes per km")
    ax.set_ylabel("Fuel consumption (L/100 km)")
    ax.set_title("(a) Fuel vs. Shift Rate (gold = 0.1 g)")
    ax.legend(frameon=False)

    # (b) Fuel vs Travel Time Delay
    ax = axes[1]
    for rid, label, color, marker in [
        ("ankara_nigde", "Ankara–Niğde (motorway)", "#1f5a99", "o"),
        ("bursa_kutahya", "Bursa–Kütahya (highway)", "#1b8a5a", "s"),
        ("kas_kemer", "Kaş–Kemer (coastal/mountain)", "#d97706", "^"),
    ]:
        pts = pareto["travelTimePareto"][rid]
        ax.plot([100.0 * p["delayShare"] for p in pts], [-p["savingPercent"] for p in pts], f"{marker}-", color=color, lw=1.6, label=label)
    ax.set_xlabel("Allowed arrival delay (%)")
    ax.set_ylabel("Fuel saved vs. today (%)")
    ax.set_title("(b) Fuel Savings vs. Travel Time")
    ax.legend(frameon=False)

    # (c) Preview Horizon vs Fuel Savings (Traffic Following)
    ax = axes[2]
    prev_pts = pareto["previewHorizonPareto"]
    for lag, color, marker in [(2.0, "#1f5a99", "o"), (5.0, "#1b8a5a", "s")]:
        finite = [p for p in prev_pts if p["lagS"] == lag and p["previewS"] is not None]
        oracle = next(p for p in prev_pts if p["lagS"] == lag and p["previewS"] is None)
        ax.plot([p["previewS"] for p in finite], [-p["savingPercent"] for p in finite], f"{marker}-", color=color, lw=1.6, label=f"MPC (lag ≤ {lag:.0f} s)")
        ax.axhline(-oracle["savingPercent"], color=color, ls="--", lw=1.2, alpha=0.8, label=f"Offline DP oracle ({lag:.0f} s)")
    ax.set_xlabel("Preview horizon (seconds)")
    ax.set_ylabel("Fuel saved vs. today (%)")
    ax.set_title("(c) Value of Preview (Şişli–Pendik)")
    ax.legend(frameon=False, fontsize=7.5)

    fig.tight_layout()
    _save(fig, outdir, "fig_pareto_frontiers")


def plot_ablation(data: dict, outdir: Path) -> None:
    """Coarse Single-Pass DP vs Coarse-to-Fine Corridor DP savings comparison."""
    rows = data["ablation"]
    camry = [r for r in rows if r["vehicleId"] == "toyota_camry_2018_2_5"]
    labels = ["Ankara–Niğde\n(2% delay)", "Kaş–Kemer\n(2% delay)", "Bursa–Kütahya\n(2% delay)", "Şişli–Pendik\n(2 s lag)"]
    order = ["ankara_nigde", "kas_kemer", "bursa_kutahya", "sisli_pendik"]
    ordered = [next(r for r in camry if r["routeId"] == rid) for rid in order]

    fig, ax = plt.subplots(figsize=(6.8, 3.4))
    x = np.arange(len(ordered))
    w = 0.34
    coarse = [-r["coarseSavingPercent"] for r in ordered]
    refined = [-r["refinedSavingPercent"] for r in ordered]
    b1 = ax.bar(x - w / 2, coarse, w, color=COLORS["coarse"], label="Single-Pass Coarse DP")
    b2 = ax.bar(x + w / 2, refined, w, color=COLORS["refined"], label="Coarse-to-Fine Corridor DP")
    for bar, val in zip(b1, coarse):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 0.35, f"{val:.1f}%", ha="center", va="bottom", fontsize=7.5)
    for bar, val in zip(b2, refined):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 0.35, f"{val:.1f}%", ha="center", va="bottom", fontsize=7.5, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Fuel saved vs. today (%)")
    ax.set_ylim(0, max(refined) * 1.18)
    ax.set_title("Coarse-to-Fine Multi-Resolution DP Gain (2018 Toyota Camry)")
    ax.legend(frameon=False)

    fig.tight_layout()
    _save(fig, outdir, "fig_ablation_coarse_to_fine")


def main(arguments: list[str]) -> int:
    inp = DEFAULT_INPUT
    outdir = DEFAULT_OUTDIR
    if "--input" in arguments:
        inp = Path(arguments[arguments.index("--input") + 1])
    if "--outdir" in arguments:
        outdir = Path(arguments[arguments.index("--outdir") + 1])

    _configure_style()
    data = json.loads(inp.read_text(encoding="utf-8"))
    plot_dp_vs_milp_scalability(data, outdir)
    plot_pareto_frontiers(data, outdir)
    plot_ablation(data, outdir)
    print(f"Wrote publication figures to {outdir}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
