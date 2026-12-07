"""Checks how much the motorway results depend on the speed the car is assumed to drive today.

Run from the repository root with:
    uv run python -m scripts.check_motorway_speed [--limit <km/h>] [--vehicle <vehicle id> ...] [--fresh]
The free-flow drive takes its speed from the map service's routing speeds, which on the motorway are
about 112 km/h: a travel-time estimate, not the posted limit. This check builds the Ankara - Nigde
drive a second time with every motorway stretch (routing speed of 110 km/h or more) raised to the
legal limit for cars (130 km/h unless --limit says otherwise) and repeats the main case on both
drives: the factory-like schedule ("today"), the optimal gears, and the planned speed that is never
faster and arrives 2 % later, with optimal gears. Everything else (bends, acceleration limits, slope,
stretches off the motorway) is unchanged. The results in the paper stay those of the map-speed drive.
"""

import sys
from dataclasses import replace

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import GearOptimizerError
from gear_optimizer.optimization.dynamic_programming_gear_optimizer import DynamicProgrammingGearOptimizer
from gear_optimizer.optimization.reserve_shift_schedule import ReserveScheduleSettings, ReserveShiftSchedule
from gear_optimizer.optimization.speed_profile_optimizer import SpeedProfileOptimizer
from gear_optimizer.powertrain.cheapest_fuel_rate_map import CheapestFuelRateMap
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.routes.route_drive_builder import RouteDriveBuilder
from gear_optimizer.routes.route_drive_factory import RouteDrive, RouteDriveFactory
from gear_optimizer.units import KMH_PER_METER_PER_SECOND
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder
from scripts.optimize_speed import CEILING_BAND, RULES, _litres_per_100_km, _map_ranges
from scripts.vehicle_runs import Options, VehicleRunner

ROUTE_ID = "ankara_nigde"
# The map service gives 110 to 114 km/h on the motorway itself (84 % of this road) and at most
# 105 km/h everywhere else, so this line separates the two.
MOTORWAY_MAP_SPEED_KMH = 110.0
# Posted limit for cars on motorways run by the General Directorate of Highways; see data/sources.md 3k.
DEFAULT_LIMIT_KMH = 130.0
DELAY_SHARE = 0.02


def _drive_at_limit(item: RouteDrive, factory: RouteDriveFactory, limit_kmh: float) -> DriveCycle:
    """The road's free-flow drive with the motorway stretches at the legal limit instead of the map speed."""
    map_speed = item.road.map_speed_mps
    motorway = map_speed * KMH_PER_METER_PER_SECOND >= MOTORWAY_MAP_SPEED_KMH
    if not motorway.any():
        raise GearOptimizerError(f"{item.road.name}: the map gives no stretch at motorway speed")
    faster = replace(item.road, map_speed_mps=np.where(motorway, limit_kmh / KMH_PER_METER_PER_SECOND, map_speed))
    return RouteDriveBuilder(factory.envelope).build(faster, item.grade_profile)


def vehicle_rows(vehicle_id: str, options: Options) -> list[str]:
    """The printed rows of one vehicle; `options` is (legal limit in km/h,)."""
    (limit_kmh,) = options
    if not isinstance(limit_kmh, float):
        raise GearOptimizerError("check_motorway_speed: the option must be the limit in km/h")
    data_paths = DataPaths.from_repository()
    model_factory = VehicleFuelModelFactory(data_paths)
    drive_factory = RouteDriveFactory(data_paths)
    matching = [item for item in drive_factory.drives() if item.definition.route_id == ROUTE_ID]
    if len(matching) != 1:
        raise GearOptimizerError(f"check_motorway_speed: road '{ROUTE_ID}' is not in the route catalog")
    item = matching[0]
    gear_optimizer = DynamicProgrammingGearOptimizer(RULES)
    speed_optimizer = SpeedProfileOptimizer(drive_factory.envelope, CEILING_BAND, True, DELAY_SHARE)
    definition = VehicleCatalog.load(data_paths.vehicle_catalog).get(vehicle_id)
    configuration = VehicleConfigurationFinder(data_paths, EpaTestCarListReader()).find_reference(definition)
    engine = model_factory.engine(configuration)
    builder = model_factory.table_builder(configuration, engine)
    settings = ReserveScheduleSettings.for_vehicle(definition)
    rows = []
    drives = [("map speed", item.drive), (f"{limit_kmh:.0f} km/h limit", _drive_at_limit(item, drive_factory, limit_kmh))]
    for label, given in drives:
        given_table = builder.build(given)
        today = _litres_per_100_km(ReserveShiftSchedule(engine, RULES, settings).select(given_table), engine)
        gears = _litres_per_100_km(gear_optimizer.optimize(given_table), engine)
        fuel_map = CheapestFuelRateMap(builder, *_map_ranges(given, drive_factory, 0.0))
        planned = speed_optimizer.optimize(given, fuel_map)
        both = _litres_per_100_km(gear_optimizer.optimize(builder.build(planned)), engine)
        if abs(planned.distance_m - given.distance_m) > 0.002 * given.distance_m:
            raise GearOptimizerError(f"{given.name}: planned drive covers a different distance")
        mean_kmh = given.distance_m / given.duration_s * KMH_PER_METER_PER_SECOND
        rows.append(
            f"{definition.display_name:<32} {label:<16} {mean_kmh:9.1f} {today:7.2f} {gears:7.2f} {both:12.2f} "
            f"{100 * (gears - today) / today:+10.1f}% {100 * (both - today) / today:+9.1f}% "
            f"{given.duration_s / 60:12.1f} {planned.duration_s / 60:10.1f}"
        )
    return rows


def main(arguments: list[str]) -> int:
    asked = [arguments[index + 1] for index, value in enumerate(arguments[:-1]) if value == "--vehicle"]
    limits = [arguments[index + 1] for index, value in enumerate(arguments[:-1]) if value == "--limit"]
    try:
        limit_kmh = float(limits[0]) if limits else DEFAULT_LIMIT_KMH
    except ValueError:
        print("--limit needs a speed in km/h such as 130", file=sys.stderr)
        return 2
    if not MOTORWAY_MAP_SPEED_KMH < limit_kmh <= 160.0:
        print(f"--limit must be above {MOTORWAY_MAP_SPEED_KMH:.0f} and at most 160 km/h", file=sys.stderr)
        return 2
    try:
        definitions = VehicleCatalog.load(DataPaths.from_repository().vehicle_catalog).definitions
        vehicle_ids = asked or [item.vehicle_id for item in definitions]
        print(f"Ankara - Nigde, never faster than the given drive and arriving {100 * DELAY_SHARE:.0f} % later; L/100 km")
        print(
            f"{'vehicle':<32} {'given drive':<16} {'mean km/h':>9} {'today':>7} {'gears':>7} {'speed+gears':>12} "
            f"{'gain gears':>11} {'gain both':>10} {'minutes: given, planned':>24}"
        )
        runner = VehicleRunner("check_motorway_speed", vehicle_rows)
        for rows in runner.run(vehicle_ids, (limit_kmh,), use_stored="--fresh" not in arguments):
            print("\n".join(rows), flush=True)
    except GearOptimizerError as error:
        print(f"Could not run the check: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
