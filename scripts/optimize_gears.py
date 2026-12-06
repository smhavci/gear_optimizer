"""Optimizes the gear plan of every study vehicle on the EPA city and highway cycles.

Run from the repository root with:
    uv run python -m scripts.optimize_gears [--routes [--no-grade-limit]] [--dwell <seconds>] [--penalty <grams> ...] [--any-step]
With --routes the real roads of data/curated/routes.json replace the two EPA cycles; --no-grade-limit
keeps the slopes read from terrain elevation instead of cutting them back to each road's design limit.
For each vehicle (its reference configuration) and cycle it prints four plans:
- factory-like: a rule-based schedule fitted to the gears real cars used (what the car does today);
- no look-ahead: the cheapest gear one second at a time under the shift rules;
- optimal: dynamic programming under the same rules;
- floor: the cheapest gear in every second, ignoring the shift rules (no plan can use less fuel).
Several --penalty values print one block each, to show the trade-off between fuel and shifting.
"""

import sys

import numpy as np

from gear_optimizer.cycles.epa_drive_cycle_reader import EpaDriveCycleReader
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import GearOptimizerError
from gear_optimizer.optimization.dynamic_programming_gear_optimizer import DynamicProgrammingGearOptimizer
from gear_optimizer.optimization.myopic_gear_selector import MyopicGearSelector
from gear_optimizer.optimization.reserve_shift_schedule import ReserveScheduleSettings, ReserveShiftSchedule
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.powertrain.cheapest_gear_selector import CheapestGearSelector
from gear_optimizer.powertrain.gear_plan import GearPlan
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.routes.acceleration_envelope import AccelerationEnvelope
from gear_optimizer.routes.congested_drive_builder import CongestedDriveBuilder
from gear_optimizer.routes.road_grade_profile import RoadGradeProfile
from gear_optimizer.routes.road_route_reader import RoadRouteReader
from gear_optimizer.routes.route_catalog import RouteCatalog
from gear_optimizer.routes.route_drive_builder import RouteDriveBuilder
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder

CYCLES = (("city", "uddscol.txt"), ("highway", "hwycol.txt"))
DEFAULT_DWELL_S = 2
DEFAULT_PENALTY_G = 0.1


def _values(arguments: list[str], flag: str) -> list[str]:
    return [arguments[index + 1] for index, value in enumerate(arguments[:-1]) if value == flag]


def _describe(plan: GearPlan, density: float) -> tuple[float, float]:
    fuel_g, distance_m = float(plan.fuel_g.sum()), float(plan.table.distance_m.sum())
    return fuel_g / 1000.0 / density / distance_m * 100_000.0, plan.shift_count / (distance_m / 1000.0)


def main(arguments: list[str]) -> int:
    try:
        dwell = int(_values(arguments, "--dwell")[0]) if "--dwell" in arguments else DEFAULT_DWELL_S
        penalties = [float(value) for value in _values(arguments, "--penalty")] or [DEFAULT_PENALTY_G]
    except ValueError:
        print("--dwell needs a whole number and --penalty a number", file=sys.stderr)
        return 2
    step = None if "--any-step" in arguments else 1
    try:
        data_paths = DataPaths.from_repository()
        factory = VehicleFuelModelFactory(data_paths)
        finder = VehicleConfigurationFinder(data_paths, EpaTestCarListReader())
        cycle_reader = EpaDriveCycleReader()
        cycles = [(name, cycle_reader.read(data_paths.drive_cycle(file_name))) for name, file_name in CYCLES]
        if "--routes" in arguments:
            free_flow_builder = RouteDriveBuilder(AccelerationEnvelope([cycle for _, cycle in cycles]))
            limit_grade = "--no-grade-limit" not in arguments
            cycles = []
            for route in RouteCatalog.load(data_paths.route_catalog).definitions:
                road = RoadRouteReader().read(
                    route.display_name, data_paths.route_road(route.route_id), data_paths.route_elevation(route.route_id)
                )
                grade_profile = RoadGradeProfile(road, route.maximum_grade if limit_grade else None)
                if route.traffic_pattern:
                    pattern = [cycle_reader.read(data_paths.drive_cycle(name)) for name in route.traffic_pattern]
                    drive = CongestedDriveBuilder(pattern).build(road, grade_profile)
                else:
                    drive = free_flow_builder.build(road, grade_profile)
                cycles.append((route.route_id, drive))
                standing = float(np.mean(drive.speed_mps == 0.0))
                print(
                    f"{route.display_name}: {drive.distance_m / 1000:.1f} km in {drive.duration_s / 60:.0f} min, "
                    f"mean {drive.distance_m / drive.duration_s * 3.6:.0f} km/h, top {drive.speed_mps.max() * 3.6:.0f} km/h, "
                    f"standing {100 * standing:.0f} % of the time, climb {grade_profile.total_climb_m:.0f} m, "
                    f"steepest slope {100 * np.abs(grade_profile.grade).max():.1f} % "
                    f"({100 * grade_profile.limited_share:.1f} % of the road cut back from up to "
                    f"{100 * np.abs(grade_profile.unlimited_grade).max():.1f} %)"
                )
        tables = []
        for definition in VehicleCatalog.load(data_paths.vehicle_catalog).definitions:
            configuration = finder.find_reference(definition)
            engine = factory.engine(configuration)
            builder = factory.table_builder(configuration, engine)
            for cycle_name, cycle in cycles:
                tables.append((definition, cycle_name, engine, builder.build(cycle)))
        for penalty in penalties:
            rules = ShiftRules(minimum_dwell_s=dwell, shift_penalty_g=penalty, maximum_gear_step=step)
            print(
                f"\nShift rules: at least {dwell} s in a gear, "
                f"{'any gear' if step is None else 'neighbouring gear only'}, penalty {penalty:g} g per change"
            )
            print("L/100 km; gain = optimal against the factory-like schedule; * = schedule fitted to another vehicle")
            print(
                f"{'vehicle':<32} {'cycle':<14} {'factory-like':>12} {'no look-ahead':>14} {'optimal':>8} {'floor':>6} "
                f"{'gain':>7}   {'changes/km: factory-like, no look-ahead, optimal':<48}"
            )
            for definition, cycle_name, engine, table in tables:
                density = engine.fuel_density_kg_per_l
                settings = ReserveScheduleSettings.for_vehicle(definition)
                schedule, schedule_shifts = _describe(ReserveShiftSchedule(engine, rules, settings).select(table), density)
                floor, _ = _describe(CheapestGearSelector().select(table), density)
                myopic, myopic_shifts = _describe(MyopicGearSelector(rules).select(table), density)
                optimal_plan = DynamicProgrammingGearOptimizer(rules).optimize(table)
                optimal, optimal_shifts = _describe(optimal_plan, density)
                if rules.violations(optimal_plan):
                    raise GearOptimizerError(f"{definition.display_name}: optimal plan breaks the shift rules")
                fitted = definition.factory_like_schedule
                mark = " " if fitted is not None and fitted.is_own else "*"
                print(
                    f"{definition.display_name:<32} {cycle_name:<14} {schedule:11.2f}{mark} {myopic:14.2f} "
                    f"{optimal:8.2f} {floor:6.2f} {100.0 * (optimal - schedule) / schedule:+6.1f}%   "
                    f"{schedule_shifts:8.1f} {myopic_shifts:8.1f} {optimal_shifts:8.1f}"
                )
    except GearOptimizerError as error:
        print(f"Could not run the optimization: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
