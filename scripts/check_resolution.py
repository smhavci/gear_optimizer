"""Checks that the speed-planning results do not depend on how finely the calculation is divided.

Run from the repository root with:
    uv run python -m scripts.check_resolution [--vehicle <vehicle id> ...] [--fresh]
For each vehicle (two by default) it repeats one case on the rush-hour road (following within 2 s,
whole trip known) and one on each open road (never faster, 2 % later) with each division made twice
as fine in turn, and prints the fuel (L/100 km) of the resulting drive with the optimal gear plan and
the gain against "today". If the numbers barely move, the standard divisions are fine enough.
"""

import sys

from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import GearOptimizerError
from gear_optimizer.optimization.dynamic_programming_gear_optimizer import DynamicProgrammingGearOptimizer
from gear_optimizer.optimization.reserve_shift_schedule import ReserveScheduleSettings, ReserveShiftSchedule
from gear_optimizer.optimization.speed_profile_optimizer import CEILING_SPEED_LEVELS, SpeedProfileOptimizer
from gear_optimizer.optimization.traffic_following_speed_optimizer import (
    LAG_STEP_S,
    SPEED_STEP_MPS,
    TrafficFollowingSpeedOptimizer,
)
from gear_optimizer.powertrain.cheapest_fuel_rate_map import CheapestFuelRateMap
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.routes.route_drive_factory import RouteDriveFactory
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder
from scripts.optimize_speed import CEILING_BAND, RULES, _litres_per_100_km, _map_ranges
from scripts.vehicle_runs import Options, VehicleRunner

DEFAULT_VEHICLES = ("toyota_camry_2018_2_5", "mazda_cx9_2016_2_5_turbo")
LAG_S = 2.0
DELAY_SHARE = 0.02


def vehicle_rows(vehicle_id: str, options: Options) -> list[str]:
    """The printed rows of one vehicle; there are no options."""
    data_paths = DataPaths.from_repository()
    model_factory = VehicleFuelModelFactory(data_paths)
    drive_factory = RouteDriveFactory(data_paths)
    gear_optimizer = DynamicProgrammingGearOptimizer(RULES)
    definition = VehicleCatalog.load(data_paths.vehicle_catalog).get(vehicle_id)
    configuration = VehicleConfigurationFinder(data_paths, EpaTestCarListReader()).find_reference(definition)
    engine = model_factory.engine(configuration)
    builder = model_factory.table_builder(configuration, engine)
    settings = ReserveScheduleSettings.for_vehicle(definition)
    envelope = drive_factory.envelope
    rows = []
    for item in drive_factory.drives():
        given = item.drive
        today = _litres_per_100_km(ReserveShiftSchedule(engine, RULES, settings).select(builder.build(given)), engine)
        ranges = _map_ranges(given, drive_factory, 0.0)
        standard_map = CheapestFuelRateMap(builder, *ranges)
        finer_map = CheapestFuelRateMap(builder, *ranges, finer_by=2)
        if item.definition.traffic_pattern:
            cases = [
                ("standard", TrafficFollowingSpeedOptimizer(LAG_S), standard_map),
                ("speed step halved", TrafficFollowingSpeedOptimizer(LAG_S, SPEED_STEP_MPS / 2), standard_map),
                ("delay step halved", TrafficFollowingSpeedOptimizer(LAG_S, lag_step_s=LAG_STEP_S / 2), standard_map),
                ("fuel map twice as fine", TrafficFollowingSpeedOptimizer(LAG_S), finer_map),
            ]
        else:
            more_levels = 2 * CEILING_SPEED_LEVELS - 1
            cases = [
                ("standard", SpeedProfileOptimizer(envelope, CEILING_BAND, True, DELAY_SHARE), standard_map),
                (
                    "speed levels doubled",
                    SpeedProfileOptimizer(envelope, CEILING_BAND, True, DELAY_SHARE, more_levels),
                    standard_map,
                ),
                ("fuel map twice as fine", SpeedProfileOptimizer(envelope, CEILING_BAND, True, DELAY_SHARE), finer_map),
            ]
        standard = None
        for label, optimizer, fuel_map in cases:
            planned = optimizer.optimize(given, fuel_map)
            fuel = _litres_per_100_km(gear_optimizer.optimize(builder.build(planned)), engine)
            standard = fuel if standard is None else standard
            rows.append(
                f"{definition.display_name:<28} {item.definition.route_id:<14} {label:<24} {today:7.3f} {fuel:12.3f} "
                f"{100 * (fuel - today) / today:+9.2f}% {100 * (fuel - standard) / standard:+21.2f}%"
            )
    return rows


def main(arguments: list[str]) -> int:
    asked = [arguments[index + 1] for index, value in enumerate(arguments[:-1]) if value == "--vehicle"]
    try:
        print("Speed plan with the optimal gear plan, L/100 km; each division made twice as fine in turn")
        print(
            f"{'vehicle':<28} {'road':<14} {'division':<24} {'today':>7} {'speed+gears':>12} {'gain':>10} "
            f"{'change from standard':>22}"
        )
        runner = VehicleRunner("check_resolution", vehicle_rows)
        for rows in runner.run(asked or list(DEFAULT_VEHICLES), (), use_stored="--fresh" not in arguments):
            print("\n".join(rows), flush=True)
    except GearOptimizerError as error:
        print(f"Could not run the check: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
