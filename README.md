# Fuel-Optimal Speed and Gear Planning for Automatic Transmissions

Term project for **CSE 413 – Optimization Theory and Applications** (Akdeniz University, Fall 2026–2027).  
Author: **Semih Avcı** (`20220808018`)

## Problem Overview

For a vehicle with an automatic transmission driving along a known road or through stop-and-go traffic, we jointly optimize the vehicle's **gear trajectory** and **longitudinal speed profile** to minimize total fuel consumption subject to engine operating bounds (measured EPA ALPHA BSFC maps, full/closed throttle curves, torque converter slip, measured driveline torque losses), shift rules (minimum dwell, neighboring-gear step limit, shift penalty), road grade and speed ceilings, acceleration envelopes, and collision-free traffic following.

Ten production automatic vehicles (6-speed and 8-speed, naturally aspirated, turbocharged gasoline, and turbocharged diesel) are evaluated across standard EPA certification cycles (UDDS, HWFET), EPA 10 Hz chassis-dynamometer recordings, and four real Turkish roads (Ankara–Niğde motorway, Kaş–Kemer coastal/mountain road, Bursa–Kütahya highway, and Şişli–Pendik Istanbul rush-hour traffic).

## Optimization Methods Implemented

| Module | Problem Class | Method | Role |
|---|---|---|---|
| `gear_optimizer/optimization/dynamic_programming_gear_optimizer.py` | Non-convex integer sequential decision | **Exact Bellman DP** ($O(T \cdot G^2 \cdot D)$) | Global lower bound for gear selection under shift rules |
| `gear_optimizer/optimization/milp_gear_optimizer.py` | Mixed-Integer Linear Program | **Exact MILP (SciPy HiGHS)** | Independent global optimality proof (`DP == MILP`) & scalability comparison |
| `gear_optimizer/optimization/online_shift_policy.py` | Black-box parametric policy optimization | **Differential Evolution** → $O(G)$/step causal ECU controller | Zero-look-ahead real-time controller tested out-of-sample on unseen roads |
| `gear_optimizer/optimization/speed_profile_optimizer.py` | Non-convex MIOCP with global time coupling | **Coarse-to-Fine Multi-Resolution Corridor DP + Lagrangian Relaxation** | Open-road eco-driving speed optimization with strict ceiling & envelope preservation |
| `gear_optimizer/optimization/gear_aware_speed_profile_optimizer.py` | Joint speed + gear MIOCP | **Gear-Aware Coarse-to-Fine Spatial DP** | Co-optimizes speed and gears under shift rules |
| `gear_optimizer/optimization/traffic_following_speed_optimizer.py` | State-constrained optimal following | **Coarse-to-Fine Corridor Backward DP** | Offline oracle lower bound in stop-and-go traffic |
| `gear_optimizer/optimization/limited_preview_following_optimizer.py` | Finite-horizon predictive control | **Multi-Step Fine Receding-Horizon MPC** with physics-derived kinetic-energy terminal cost-to-go | Causal limited-preview traffic following (5–30 s horizon) |

## Repository Layout

| Path | Content |
|---|---|
| `data/raw/` | Unmodified U.S. EPA engine maps, transmission test packages, drive cycles, vehicle test records, and OSRM/SRTM route files |
| `data/curated/` | Study vehicle catalog (`vehicles.json`), road routes (`routes.json`), and recorded benchmark tests (`recorded_tests.json`) |
| `data/sources.md` | Complete provenance and traceability log for every number and assumption |
| `gear_optimizer/` | Core Python package (engines, transmissions, powertrain physics, routes, optimization solvers, validation) |
| `scripts/` | Reproducible experiment, validation, benchmark, plotting, and UI export CLI scripts |
| `tests/` | Automated unit and physical-constraint verification suite (`pytest`) |
| `ui/` | Interactive React + ECharts + Leaflet results explorer |

## Reproducing Every Result

Requires [uv](https://docs.astral.sh/uv/). From the repository root:

```bash
# 1. Run full unit & constraint-verification test suite
uv run pytest

# 2. Powertrain validation against EPA certification & 10 Hz recorded drives
uv run python -m scripts.compare_with_epa
uv run python -m scripts.compare_with_recorded_drive

# 3. Gear-only, open-road speed+gear, and traffic-following optimization
uv run python -m scripts.optimize_gears
uv run python -m scripts.optimize_speed --delay 0.02 --delay 0.05 --delay 0.10
uv run python -m scripts.optimize_following --lag 2 --lag 5 --preview 30 --preview all

# 4. Full optimizer benchmark (DP vs. MILP vs. Online DE, Pareto frontiers, Coarse-to-Fine ablation)
uv run python -m scripts.benchmark_optimizers
uv run python -m scripts.plot_pareto_and_benchmarks

# 5. Sensitivity checks (discretization resolution and motorway posted speed limit)
uv run python -m scripts.check_resolution
uv run python -m scripts.check_motorway_speed

# 6. Export full 10-vehicle dataset for the web dashboard and launch UI
uv run python -m scripts.export_ui_data --fresh
cd ui && npm install && npm run dev
```

All results are reported in metric units (`L/100 km`, `km/h`, `kg`). Original EPA source files stay unmodified in U.S. units and are converted upon loading.
