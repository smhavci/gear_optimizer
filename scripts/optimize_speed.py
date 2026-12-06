"""Optimizes speed and gears together on the real roads, for every study vehicle.

Run from the repository root with:
    uv run python -m scripts.optimize_speed [--band <share>] [--route <route id>] [--vehicle <vehicle id>]
For each vehicle and road it prints, in L/100 km:
- today: the given drive with the factory-like shift schedule;
- gears: the given drive with the optimal gear plan;
- speed+gears: the planned speed (within the band around the given drive, no later arrival) with the
  optimal gear plan;
and the gain of each against "today", the travel times and the largest difference between planned
and given speed at the same place (where the given drive is above 20 km/h).
"""

import sys

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.engines.engine_model import EngineModel
from gear_optimizer.errors import GearOptimizerError
from gear_optimizer.optimization.dynamic_programming_gear_optimizer import DynamicProgrammingGearOptimizer
from gear_optimizer.optimization.reserve_shift_schedule import ReserveScheduleSettings, ReserveShiftSchedule
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.optimization.speed_profile_optimizer import SpeedProfileOptimizer
from gear_optimizer.powertrain.cheapest_fuel_rate_map import CheapestFuelRateMap
from gear_optimizer.powertrain.gear_fuel_table_builder import GearFuelTableBuilder
from gear_optimizer.powertrain.gear_plan import GearPlan
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.routes.route_drive_factory import RouteDriveFactory
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder

RULES = ShiftRules(minimum_dwell_s=2, shift_penalty_g=0.1, maximum_gear_step=1)
DEFAULT_BAND = 0.10
MAP_MARGIN = 1.25
COMPARISON_MINIMUM_SPEED_MPS = 20.0 / 3.6


def _value(arguments: list[str], flag: str) -> str | None:
    found = [arguments[index + 1] for index, value in enumerate(arguments[:-1]) if value == flag]
    return found[0] if found else None


def _litres_per_100_km(plan: GearPlan, engine: EngineModel) -> float:
    fuel_g, distance_m = float(plan.fuel_g.sum()), float(plan.table.distance_m.sum())
    return fuel_g / 1000.0 / engine.fuel_density_kg_per_l / distance_m * 100_000.0


def _fuel_map(builder: GearFuelTableBuilder, drive: DriveCycle, factory: RouteDriveFactory, band: float) -> CheapestFuelRateMap:
    envelope = factory.envelope
    grade = drive.grade if drive.grade is not None else np.zeros(1)
    hardest_acceleration = max(float(envelope.maximum_acceleration_mps2(0.0)), float(np.diff(drive.speed_mps).max()))
    hardest_braking = max(envelope.maximum_braking_mps2, float(-np.diff(drive.speed_mps).min()))
    return CheapestFuelRateMap(
        builder,
        maximum_speed_mps=float(drive.speed_mps.max()) * (1.0 + band) + 1.0,
        acceleration_range_mps2=(-MAP_MARGIN * hardest_braking, MAP_MARGIN * hardest_acceleration),
        grade_range=(float(grade.min()) - 0.0025, float(grade.max()) + 0.0025),
    )


def main(arguments: list[str]) -> int:
    try:
        band = float(_value(arguments, "--band") or DEFAULT_BAND)
    except ValueError:
        print("--band needs a number such as 0.1", file=sys.stderr)
        return 2
    only_route, only_vehicle = _value(arguments, "--route"), _value(arguments, "--vehicle")
    try:
        data_paths = DataPaths.from_repository()
        model_factory = VehicleFuelModelFactory(data_paths)
        finder = VehicleConfigurationFinder(data_paths, EpaTestCarListReader())
        drive_factory = RouteDriveFactory(data_paths)
        route_drives = [item for item in drive_factory.drives() if only_route in (None, item.definition.route_id)]
        speed_optimizer = SpeedProfileOptimizer(drive_factory.envelope, band)
        gear_optimizer = DynamicProgrammingGearOptimizer(RULES)
        print(f"Speed band +/-{100 * band:.0f} % around the given drive; L/100 km; * = schedule fitted to another vehicle")
        print(
            f"{'vehicle':<32} {'road':<14} {'today':>7} {'gears':>7} {'speed+gears':>12} {'gain gears':>11} "
            f"{'gain both':>10} {'minutes: given, planned':>24} {'largest speed change':>21}"
        )
        for definition in VehicleCatalog.load(data_paths.vehicle_catalog).definitions:
            if only_vehicle not in (None, definition.vehicle_id):
                continue
            configuration = finder.find_reference(definition)
            engine = model_factory.engine(configuration)
            builder = model_factory.table_builder(configuration, engine)
            settings = ReserveScheduleSettings.for_vehicle(definition)
            fitted = definition.factory_like_schedule
            mark = " " if fitted is not None and fitted.is_own else "*"
            for item in route_drives:
                given = item.drive
                given_table = builder.build(given)
                today = _litres_per_100_km(ReserveShiftSchedule(engine, RULES, settings).select(given_table), engine)
                gears = _litres_per_100_km(gear_optimizer.optimize(given_table), engine)
                planned = speed_optimizer.optimize(given, _fuel_map(builder, given, drive_factory, band))
                both = _litres_per_100_km(gear_optimizer.optimize(builder.build(planned)), engine)
                if abs(planned.distance_m - given.distance_m) > 0.002 * given.distance_m:
                    raise GearOptimizerError(f"{given.name}: planned drive covers a different distance")
                given_position = np.concatenate([[0.0], np.cumsum(0.5 * (given.speed_mps[1:] + given.speed_mps[:-1]))])
                planned_position = np.concatenate(
                    [[0.0], np.cumsum(0.5 * (planned.speed_mps[1:] + planned.speed_mps[:-1]))]
                )
                distinct, first_index = np.unique(given_position, return_index=True)
                # Between samples the square of the speed, not the speed, changes evenly with distance.
                given_speed_there = np.sqrt(np.interp(planned_position, distinct, given.speed_mps[first_index] ** 2))
                # Next to a stop a metre of road is several km/h of speed, so the comparison is made away from stops.
                cruising = given_speed_there > COMPARISON_MINIMUM_SPEED_MPS
                largest_change = float(np.abs(planned.speed_mps - given_speed_there)[cruising].max()) * 3.6
                print(
                    f"{definition.display_name:<32} {item.definition.route_id:<14} {today:6.2f}{mark} {gears:7.2f} "
                    f"{both:12.2f} {100 * (gears - today) / today:+10.1f}% {100 * (both - today) / today:+9.1f}% "
                    f"{given.duration_s / 60:12.1f} {planned.duration_s / 60:10.1f} {largest_change:16.1f} km/h"
                )
    except GearOptimizerError as error:
        print(f"Could not run the optimization: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
