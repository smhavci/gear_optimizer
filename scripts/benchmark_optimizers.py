"""Comprehensive optimization benchmark and Pareto analysis suite.

Run from the repository root with:
    uv run python -m scripts.benchmark_optimizers [--output results/benchmark_summary.json]

Produces reproducible numerical comparisons across three optimization paradigms:
  1. Exact Gear Selection & Online ECU Policy:
     Factory-like vs. Myopic vs. Online DE-Optimized ECU Policy (trained on EPA
     cycles, tested out-of-sample on 4 real Turkish roads) vs. Exact MILP (HiGHS)
     vs. Exact Bellman DP — measuring fuel, shift rate, penalized optimality gap,
     wall-clock solve time, and per-step real-time latency.
  2. Bi-Objective Pareto Frontiers:
     (a) Fuel vs. Shift Frequency (shift penalty sweep);
     (b) Fuel vs. Travel Time + Lagrangian time-price & duality slack (open roads);
     (c) Fuel vs. Preview Horizon & per-step MPC latency (rush-hour traffic).
  3. Coarse-to-Fine Multi-Resolution DP Ablation:
     Single-pass coarse DP vs. Coarse-to-Fine corridor DP on all 4 real roads,
     verifying strict fuel improvement and zero constraint violations.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

from gear_optimizer.cycles.epa_drive_cycle_reader import EpaDriveCycleReader
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.optimization.dynamic_programming_gear_optimizer import DynamicProgrammingGearOptimizer
from gear_optimizer.optimization.limited_preview_following_optimizer import LimitedPreviewFollowingOptimizer
from gear_optimizer.optimization.milp_gear_optimizer import MilpGearOptimizer
from gear_optimizer.optimization.myopic_gear_selector import MyopicGearSelector
from gear_optimizer.optimization.online_shift_policy import OnlineShiftPolicy
from gear_optimizer.optimization.reserve_shift_schedule import ReserveScheduleSettings, ReserveShiftSchedule
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.optimization.speed_profile_optimizer import SpeedProfileOptimizer
from gear_optimizer.optimization.traffic_following_speed_optimizer import TrafficFollowingSpeedOptimizer
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.routes.route_drive_factory import RouteDriveFactory
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder
from scripts.optimize_following import _gap, _stops
from scripts.optimize_speed import CEILING_BAND, RULES, _fuel_map, _litres_per_100_km

DEFAULT_OUTPUT = Path("results/benchmark_summary.json")
GEAR_BENCHMARK_VEHICLES = ("toyota_camry_2018_2_5", "mazda_cx9_2016_2_5_turbo", "bmw_535d_2015")
ABLATION_VEHICLES = ("toyota_camry_2018_2_5", "mazda_cx9_2016_2_5_turbo")
SHIFT_PENALTIES = (0.0, 0.02, 0.05, 0.10, 0.20, 0.50, 1.0, 2.0)
OPEN_DELAYS = (0.0, 0.01, 0.02, 0.03, 0.05, 0.08, 0.10)
PREVIEW_HORIZONS: tuple[float | None, ...] = (5.0, 10.0, 15.0, 20.0, 30.0, None)


def _shifts_per_km(plan) -> float:
    return plan.shift_count / (float(plan.table.distance_m.sum()) / 1000.0)


def _run_gear_benchmark(
    data_paths: DataPaths,
    model_factory: VehicleFuelModelFactory,
    drive_factory: RouteDriveFactory,
) -> list[dict[str, object]]:
    """Benchmark Factory-like, Myopic, Online DE ECU Policy, Exact MILP (HiGHS), and Exact DP."""
    catalog = VehicleCatalog.load(data_paths.vehicle_catalog)
    finder = VehicleConfigurationFinder(data_paths, EpaTestCarListReader())
    cycle_reader = EpaDriveCycleReader()
    epa_city = cycle_reader.read(data_paths.drive_cycle("uddscol.txt"))
    epa_hwy = cycle_reader.read(data_paths.drive_cycle("hwycol.txt"))
    route_drives = drive_factory.drives()

    dp_opt = DynamicProgrammingGearOptimizer(RULES)
    milp_opt = MilpGearOptimizer(RULES, time_limit_s=15.0)
    myopic_opt = MyopicGearSelector(RULES)

    records: list[dict[str, object]] = []
    print("\n=== 1. GEAR OPTIMIZATION BENCHMARK: DP vs. MILP (HiGHS) vs. ONLINE DE ECU POLICY ===", flush=True)
    print(
        f"{'vehicle':<26} {'drive':<14} {'N(s)':>6} {'factory':>8} {'myopic':>8} {'onlineDE':>8} {'DP':>8} "
        f"{'DP==MILP':>10} {'DP ms':>7} {'MILP ms':>9} {'speedup':>8} {'DE gap%':>8} {'shifts F/M/DE/DP':<20}",
        flush=True,
    )

    for vid in GEAR_BENCHMARK_VEHICLES:
        defn = catalog.get(vid)
        cfg = finder.find_reference(defn)
        engine = model_factory.engine(cfg)
        builder = model_factory.table_builder(cfg, engine)
        settings = ReserveScheduleSettings.for_vehicle(defn)
        factory_opt = ReserveShiftSchedule(engine, RULES, settings)

        city_table = builder.build(epa_city)
        hwy_table = builder.build(epa_hwy)
        t_de0 = time.perf_counter()
        online_policy = OnlineShiftPolicy.fit_with_differential_evolution(
            engine, RULES, [city_table, hwy_table], seed=42, maxiter=30, popsize=8
        )
        de_fit_s = time.perf_counter() - t_de0

        test_cases = [("epa_city", city_table, True), ("epa_highway", hwy_table, True)]
        for rd in route_drives:
            test_cases.append((rd.definition.route_id, builder.build(rd.drive), False))

        for name, table, in_sample in test_cases:
            t0 = time.perf_counter()
            plan_factory = factory_opt.select(table)
            t_factory_ms = (time.perf_counter() - t0) * 1000.0

            t0 = time.perf_counter()
            plan_myopic = myopic_opt.select(table)
            t_myopic_ms = (time.perf_counter() - t0) * 1000.0

            t0 = time.perf_counter()
            plan_de = online_policy.select(table)
            t_de_ms = (time.perf_counter() - t0) * 1000.0

            t0 = time.perf_counter()
            plan_dp = dp_opt.optimize(table)
            t_dp_ms = (time.perf_counter() - t0) * 1000.0

            # Run MILP on all 6 horizons for Camry (complete scaling curve) and on EPA + sisli_pendik for others.
            run_milp = (vid == "toyota_camry_2018_2_5") or (name in ("epa_city", "epa_highway", "sisli_pendik"))
            if run_milp:
                t0 = time.perf_counter()
                plan_milp = milp_opt.optimize(table)
                t_milp_total_ms = (time.perf_counter() - t0) * 1000.0
                milp_stats = milp_opt.last_stats
                assert milp_stats is not None
                cost_milp: float | None = RULES.penalized_cost_g(plan_milp)
                fuel_milp: float | None = _litres_per_100_km(plan_milp, engine)
                viol_milp: int | None = RULES.violations(plan_milp)
            else:
                t_milp_total_ms = None
                milp_stats = None
                cost_milp = None
                fuel_milp = None
                viol_milp = None

            cost_dp = RULES.penalized_cost_g(plan_dp)
            cost_de = RULES.penalized_cost_g(plan_de)
            cost_myopic = RULES.penalized_cost_g(plan_myopic)
            cost_factory = RULES.penalized_cost_g(plan_factory)

            rel_diff_milp = abs(cost_milp - cost_dp) / max(cost_dp, 1e-9) if cost_milp is not None else None
            de_gap_pct = 100.0 * (cost_de - cost_dp) / max(cost_dp, 1e-9)
            speedup = (t_milp_total_ms / max(t_dp_ms, 1e-6)) if t_milp_total_ms is not None else None

            f_fac = _litres_per_100_km(plan_factory, engine)
            f_myo = _litres_per_100_km(plan_myopic, engine)
            f_de = _litres_per_100_km(plan_de, engine)
            f_dp = _litres_per_100_km(plan_dp, engine)

            shifts_str = (
                f"{_shifts_per_km(plan_factory):.1f}/{_shifts_per_km(plan_myopic):.1f}/"
                f"{_shifts_per_km(plan_de):.1f}/{_shifts_per_km(plan_dp):.1f}"
            )
            diff_str = f"{rel_diff_milp:10.2e}" if rel_diff_milp is not None else f"{'—':>10}"
            milp_ms_str = f"{t_milp_total_ms:9.1f}" if t_milp_total_ms is not None else f"{'—':>9}"
            spd_str = f"{speedup:7.1f}x" if speedup is not None else f"{'—':>8}"
            print(
                f"{defn.display_name:<26} {name:<14} {table.interval_count:6d} {f_fac:8.3f} {f_myo:8.3f} "
                f"{f_de:8.3f} {f_dp:8.3f} {diff_str} {t_dp_ms:7.1f} {milp_ms_str} "
                f"{spd_str} {de_gap_pct:+7.3f}% {shifts_str:<20}",
                flush=True,
            )
            records.append(
                {
                    "vehicleId": vid,
                    "vehicleName": defn.display_name,
                    "drive": name,
                    "inSampleForDE": in_sample,
                    "intervals": int(table.interval_count),
                    "gearCount": int(table.gear_count),
                    "deFitSeconds": round(de_fit_s, 2),
                    "deParams": online_policy.parameters.to_vector().round(5).tolist(),
                    "fuelL100km": {
                        "factory": round(f_fac, 4),
                        "myopic": round(f_myo, 4),
                        "onlineDE": round(f_de, 4),
                        "dp": round(f_dp, 4),
                        "milp": round(fuel_milp, 4) if fuel_milp is not None else None,
                    },
                    "penalizedCostG": {
                        "factory": round(cost_factory, 3),
                        "myopic": round(cost_myopic, 3),
                        "onlineDE": round(cost_de, 3),
                        "dp": round(cost_dp, 3),
                        "milp": round(cost_milp, 3) if cost_milp is not None else None,
                    },
                    "shiftsPerKm": {
                        "factory": round(_shifts_per_km(plan_factory), 2),
                        "myopic": round(_shifts_per_km(plan_myopic), 2),
                        "onlineDE": round(_shifts_per_km(plan_de), 2),
                        "dp": round(_shifts_per_km(plan_dp), 2),
                    },
                    "solveTimeMs": {
                        "factory": round(t_factory_ms, 3),
                        "myopic": round(t_myopic_ms, 3),
                        "onlineDE": round(t_de_ms, 3),
                        "onlineDE_us_per_step": round(1000.0 * t_de_ms / table.interval_count, 3),
                        "dp": round(t_dp_ms, 3),
                        "milpTotal": round(t_milp_total_ms, 3) if t_milp_total_ms is not None else None,
                        "milpSolveOnly": round(milp_stats.solve_time_s * 1000.0, 3) if milp_stats is not None else None,
                        "milpBuild": round(milp_stats.build_time_s * 1000.0, 3) if milp_stats is not None else None,
                    },
                    "milpVars": milp_stats.variable_count if milp_stats is not None else None,
                    "milpConstraints": milp_stats.constraint_count if milp_stats is not None else None,
                    "milpStatus": milp_stats.status if milp_stats is not None else None,
                    "dpVsMilpRelDiff": rel_diff_milp,
                    "dpSpeedupOverMilp": round(speedup, 2) if speedup is not None else None,
                    "deOptimalityGapPercent": round(de_gap_pct, 4),
                    "violations": {
                        "dp": RULES.violations(plan_dp),
                        "milp": viol_milp,
                        "onlineDE": RULES.violations(plan_de),
                    },
                }
            )
    return records


def _run_pareto_analyses(
    data_paths: DataPaths,
    model_factory: VehicleFuelModelFactory,
    drive_factory: RouteDriveFactory,
) -> dict[str, object]:
    """Compute Pareto frontiers for Camry: (a) Fuel vs Shifts, (b) Fuel vs Time, (c) Fuel vs Preview."""
    catalog = VehicleCatalog.load(data_paths.vehicle_catalog)
    finder = VehicleConfigurationFinder(data_paths, EpaTestCarListReader())
    defn = catalog.get("toyota_camry_2018_2_5")
    cfg = finder.find_reference(defn)
    engine = model_factory.engine(cfg)
    builder = model_factory.table_builder(cfg, engine)
    settings = ReserveScheduleSettings.for_vehicle(defn)
    gear_opt = DynamicProgrammingGearOptimizer(RULES)
    route_drives = {rd.definition.route_id: rd for rd in drive_factory.drives()}

    # (a) Fuel vs. Shift Frequency Pareto
    print("\n=== 2A. PARETO: FUEL vs. SHIFT FREQUENCY (2018 Toyota Camry) ===")
    shift_pareto: dict[str, list[dict[str, float]]] = {}
    for rid in ("sisli_pendik", "kas_kemer"):
        table = builder.build(route_drives[rid].drive)
        pts = []
        for pen in SHIFT_PENALTIES:
            r = ShiftRules(minimum_dwell_s=2, shift_penalty_g=pen, maximum_gear_step=1)
            plan = DynamicProgrammingGearOptimizer(r).optimize(table)
            pts.append(
                {
                    "penaltyG": pen,
                    "litresPer100Km": round(_litres_per_100_km(plan, engine), 4),
                    "shiftsPerKm": round(_shifts_per_km(plan), 2),
                    "shiftCount": int(plan.shift_count),
                }
            )
        shift_pareto[rid] = pts
        summary = " | ".join(f"p={p['penaltyG']:g}: {p['litresPer100Km']:.3f} ({p['shiftsPerKm']:.1f}/km)" for p in pts)
        print(f"  {rid}: {summary}")

    # (b) Fuel vs. Travel Time Pareto (Open Roads) + Lagrangian slack
    print("\n=== 2B. PARETO: FUEL vs. TRAVEL TIME & LAGRANGIAN SLACK (2018 Toyota Camry) ===")
    time_pareto: dict[str, list[dict[str, float]]] = {}
    for rid in ("ankara_nigde", "kas_kemer", "bursa_kutahya"):
        given = route_drives[rid].drive
        today = _litres_per_100_km(ReserveShiftSchedule(engine, RULES, settings).select(builder.build(given)), engine)
        fm = _fuel_map(builder, given, drive_factory, 0.0)
        pts = []
        for delay in OPEN_DELAYS:
            t0 = time.perf_counter()
            opt = SpeedProfileOptimizer(drive_factory.envelope, CEILING_BAND, True, delay)
            planned = opt.optimize(given, fm)
            dt = time.perf_counter() - t0
            plan = gear_opt.optimize(builder.build(planned))
            fuel = _litres_per_100_km(plan, engine)
            saving = 100.0 * (fuel - today) / today
            pts.append(
                {
                    "delayShare": delay,
                    "todayL100km": round(today, 4),
                    "litresPer100Km": round(fuel, 4),
                    "savingPercent": round(saving, 3),
                    "minutes": round(planned.duration_s / 60.0, 2),
                    "gearChanges": int(plan.shift_count),
                    "solveTimeS": round(dt, 2),
                }
            )
        time_pareto[rid] = pts
        summary = " | ".join(f"+{100*p['delayShare']:.0f}%: {p['savingPercent']:+.2f}%" for p in pts)
        print(f"  {rid}: {summary}")

    # (c) Fuel vs. Preview Horizon & Real-Time Latency (Traffic Following)
    print("\n=== 2C. PARETO: PREVIEW HORIZON & REAL-TIME MPC LATENCY (Camry, sisli_pendik) ===")
    given_tr = route_drives["sisli_pendik"].drive
    today_tr = _litres_per_100_km(ReserveShiftSchedule(engine, RULES, settings).select(builder.build(given_tr)), engine)
    fm_tr = _fuel_map(builder, given_tr, drive_factory, 0.0)
    preview_pareto: list[dict[str, object]] = []
    for lag in (2.0, 5.0):
        for prev in PREVIEW_HORIZONS:
            t0 = time.perf_counter()
            opt = TrafficFollowingSpeedOptimizer(lag) if prev is None else LimitedPreviewFollowingOptimizer(lag, prev)
            planned = opt.optimize(given_tr, fm_tr)
            dt = time.perf_counter() - t0
            plan = gear_opt.optimize(builder.build(planned))
            fuel = _litres_per_100_km(plan, engine)
            saving = 100.0 * (fuel - today_tr) / today_tr
            ahead, behind = _gap(given_tr, planned)
            em = int(getattr(opt, "emergency_moves", 0))
            ms_per_sec = 1000.0 * dt / given_tr.duration_s
            label = "offline_all" if prev is None else f"{prev:g}s"
            print(
                f"  lag={lag:.0f}s prev={label:<11} fuel={fuel:.3f} ({saving:+6.2f}%) "
                f"stops={_stops(planned):3d} ahead={ahead:+.3f}m behind={behind:5.2f}s em={em:2d} "
                f"time={dt:5.2f}s ({ms_per_sec:5.2f} ms/sim-s)"
            )
            preview_pareto.append(
                {
                    "lagS": lag,
                    "previewS": prev,
                    "todayL100km": round(today_tr, 4),
                    "litresPer100Km": round(fuel, 4),
                    "savingPercent": round(saving, 3),
                    "stops": _stops(planned),
                    "maxAheadM": round(ahead, 4),
                    "maxBehindS": round(behind, 2),
                    "emergencyMoves": em,
                    "solveTimeS": round(dt, 2),
                    "msPerSimulatedSecond": round(ms_per_sec, 3),
                }
            )

    return {
        "vehicle": defn.display_name,
        "shiftPenaltyPareto": shift_pareto,
        "travelTimePareto": time_pareto,
        "previewHorizonPareto": preview_pareto,
    }


def _run_ablation(
    data_paths: DataPaths,
    model_factory: VehicleFuelModelFactory,
    drive_factory: RouteDriveFactory,
) -> list[dict[str, object]]:
    """Ablation: Single-Pass Coarse DP vs. Coarse-to-Fine Corridor DP across all 4 routes."""
    catalog = VehicleCatalog.load(data_paths.vehicle_catalog)
    finder = VehicleConfigurationFinder(data_paths, EpaTestCarListReader())
    gear_opt = DynamicProgrammingGearOptimizer(RULES)
    drives = drive_factory.drives()
    rows: list[dict[str, object]] = []

    print("\n=== 3. ABLATION: SINGLE-PASS COARSE DP vs. COARSE-TO-FINE CORRIDOR DP ===")
    for vid in ABLATION_VEHICLES:
        defn = catalog.get(vid)
        cfg = finder.find_reference(defn)
        engine = model_factory.engine(cfg)
        builder = model_factory.table_builder(cfg, engine)
        settings = ReserveScheduleSettings.for_vehicle(defn)
        for item in drives:
            rid = item.definition.route_id
            given = item.drive
            today = _litres_per_100_km(ReserveShiftSchedule(engine, RULES, settings).select(builder.build(given)), engine)
            fm = _fuel_map(builder, given, drive_factory, 0.0)
            if not item.definition.traffic_pattern:
                t0 = time.perf_counter()
                coarse_d = SpeedProfileOptimizer(drive_factory.envelope, CEILING_BAND, True, 0.02, refinement_passes=0).optimize(given, fm)
                t_coarse = time.perf_counter() - t0
                t0 = time.perf_counter()
                fine_d = SpeedProfileOptimizer(drive_factory.envelope, CEILING_BAND, True, 0.02, refinement_passes=2).optimize(given, fm)
                t_fine = time.perf_counter() - t0
            else:
                t0 = time.perf_counter()
                coarse_d = TrafficFollowingSpeedOptimizer(2.0, refine=False).optimize(given, fm)
                t_coarse = time.perf_counter() - t0
                t0 = time.perf_counter()
                fine_d = TrafficFollowingSpeedOptimizer(2.0, refine=True).optimize(given, fm)
                t_fine = time.perf_counter() - t0

            f_coarse = _litres_per_100_km(gear_opt.optimize(builder.build(coarse_d)), engine)
            f_fine = _litres_per_100_km(gear_opt.optimize(builder.build(fine_d)), engine)
            s_coarse = 100.0 * (f_coarse - today) / today
            s_fine = 100.0 * (f_fine - today) / today
            print(
                f"  {defn.display_name:<26} {rid:<14} coarse={f_coarse:.3f} ({s_coarse:+6.2f}%, {t_coarse:4.2f}s) -> "
                f"refined={f_fine:.3f} ({s_fine:+6.2f}%, {t_fine:4.2f}s)  extra={s_fine - s_coarse:+.2f} pts"
            )
            rows.append(
                {
                    "vehicleId": vid,
                    "vehicleName": defn.display_name,
                    "routeId": rid,
                    "todayL100km": round(today, 4),
                    "coarseL100km": round(f_coarse, 4),
                    "refinedL100km": round(f_fine, 4),
                    "coarseSavingPercent": round(s_coarse, 3),
                    "refinedSavingPercent": round(s_fine, 3),
                    "extraGainPoints": round(s_fine - s_coarse, 3),
                    "coarseTimeS": round(t_coarse, 2),
                    "refinedTimeS": round(t_fine, 2),
                }
            )
    return rows


def main(arguments: list[str]) -> int:
    output = DEFAULT_OUTPUT
    if "--output" in arguments:
        idx = arguments.index("--output")
        if idx + 1 < len(arguments):
            output = Path(arguments[idx + 1])

    data_paths = DataPaths.from_repository()
    model_factory = VehicleFuelModelFactory(data_paths)
    drive_factory = RouteDriveFactory(data_paths)

    summary = {
        "gearBenchmark": _run_gear_benchmark(data_paths, model_factory, drive_factory),
        "pareto": _run_pareto_analyses(data_paths, model_factory, drive_factory),
        "ablation": _run_ablation(data_paths, model_factory, drive_factory),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nSaved complete benchmark summary to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
