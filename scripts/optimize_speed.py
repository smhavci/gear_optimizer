"""Optimizes speed and gears together on the real roads, for every study vehicle.

Run from the repository root with:
    uv run python -m scripts.optimize_speed [--band <share> | --delay <share> ...] [--route <route id>] [--vehicle <vehicle id>] [--gear-aware] [--fresh]
--gear-aware adds, for every case, a plan whose speed is chosen together with the gears.
Vehicles are computed side by side and finished results are stored; --fresh computes them again.
With --delay (e.g. --delay 0.02 --delay 0.05) the open roads are planned under a ceiling instead of a
band: never faster than the given drive, which already runs at the road's limits, and arriving at most
that share later.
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
from gear_optimizer.optimization.gear_aware_speed_profile_optimizer import GearAwareSpeedProfileOptimizer
from gear_optimizer.optimization.reserve_shift_schedule import ReserveScheduleSettings, ReserveShiftSchedule
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.optimization.speed_profile_optimizer import SpeedProfileOptimizer
from gear_optimizer.powertrain.cheapest_fuel_rate_map import CheapestFuelRateMap
from gear_optimizer.powertrain.gear_fuel_rate_map import GearFuelRateMap
from gear_optimizer.powertrain.gear_fuel_table_builder import GearFuelTableBuilder
from gear_optimizer.powertrain.gear_plan import GearPlan
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.routes.route_drive_factory import RouteDriveFactory
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder
from scripts.vehicle_runs import Options, VehicleRunner

RULES = ShiftRules(minimum_dwell_s=2, shift_penalty_g=0.1, maximum_gear_step=1)
DEFAULT_BAND = 0.10
MAP_MARGIN = 1.25
COMPARISON_MINIMUM_SPEED_MPS = 20.0 / 3.6
# Under a speed ceiling the plan may drop to half the given speed; the allowed delay keeps it from doing so for long.
CEILING_BAND = 0.5


def _value(arguments: list[str], flag: str) -> str | None:
    found = [arguments[index + 1] for index, value in enumerate(arguments[:-1]) if value == flag]
    return found[0] if found else None


def _litres_per_100_km(plan: GearPlan, engine: EngineModel) -> float:
    fuel_g, distance_m = float(plan.fuel_g.sum()), float(plan.table.distance_m.sum())
    return fuel_g / 1000.0 / engine.fuel_density_kg_per_l / distance_m * 100_000.0


def _map_ranges(drive: DriveCycle, factory: RouteDriveFactory, band: float) -> tuple[float, tuple[float, float], tuple[float, float]]:
    """Top speed, acceleration range and slope range a fuel map must cover to plan around this drive."""
    envelope = factory.envelope
    grade = drive.grade if drive.grade is not None else np.zeros(1)
    hardest_acceleration = max(float(envelope.maximum_acceleration_mps2(0.0)), float(np.diff(drive.speed_mps).max()))
    hardest_braking = max(envelope.maximum_braking_mps2, float(-np.diff(drive.speed_mps).min()))
    return (
        float(drive.speed_mps.max()) * (1.0 + band) + 1.0,
        (-MAP_MARGIN * hardest_braking, MAP_MARGIN * hardest_acceleration),
        (float(grade.min()) - 0.0025, float(grade.max()) + 0.0025),
    )


def _fuel_map(builder: GearFuelTableBuilder, drive: DriveCycle, factory: RouteDriveFactory, band: float) -> CheapestFuelRateMap:
    return CheapestFuelRateMap(builder, *_map_ranges(drive, factory, band))


def _largest_speed_change_kmh(given: DriveCycle, planned: DriveCycle) -> float:
    """Largest difference between planned and given speed at the same place, where the given drive is cruising."""
    given_position = np.concatenate([[0.0], np.cumsum(0.5 * (given.speed_mps[1:] + given.speed_mps[:-1]))])
    distinct, first_index = np.unique(given_position, return_index=True)
    planned_position = np.concatenate([[0.0], np.cumsum(0.5 * (planned.speed_mps[1:] + planned.speed_mps[:-1]))])
    # Between samples the square of the speed, not the speed, changes evenly with distance.
    given_speed_there = np.sqrt(np.interp(planned_position, distinct, given.speed_mps[first_index] ** 2))
    # Next to a stop a metre of road is several km/h of speed: compare away from stops.
    cruising = given_speed_there > COMPARISON_MINIMUM_SPEED_MPS
    return float(np.abs(planned.speed_mps - given_speed_there)[cruising].max()) * 3.6


def vehicle_rows(vehicle_id: str, options: Options) -> list[str]:
    """The printed rows of one vehicle; `options` is (band, allowed delay shares, only this route or None)."""
    band, delays, only_route, gear_aware = options
    if not isinstance(band, float) or not isinstance(delays, tuple):
        raise GearOptimizerError("optimize_speed: options must be (band, delays, route, gear-aware)")
    data_paths = DataPaths.from_repository()
    model_factory = VehicleFuelModelFactory(data_paths)
    drive_factory = RouteDriveFactory(data_paths)
    route_drives = [item for item in drive_factory.drives() if only_route in (None, item.definition.route_id)]
    gear_optimizer = DynamicProgrammingGearOptimizer(RULES)
    if delays:
        # The free-flow drives already run at the road's limits; rush-hour roads are planned by optimize_following.
        route_drives = [item for item in route_drives if not item.definition.traffic_pattern]
        cases = [(f"{100 * delay:.0f} % later", (CEILING_BAND, True, float(delay))) for delay in delays]
        band = 0.0
    else:
        cases = [("same time", (band, False, 0.0))]
    envelope = drive_factory.envelope
    speed_optimizers: list[tuple[str, SpeedProfileOptimizer]] = [
        (label, SpeedProfileOptimizer(envelope, *settings)) for label, settings in cases
    ]
    if gear_aware:
        speed_optimizers += [
            (f"{label}, gear-aware", GearAwareSpeedProfileOptimizer(envelope, RULES, *settings))
            for label, settings in cases
        ]
    definition = VehicleCatalog.load(data_paths.vehicle_catalog).get(vehicle_id)
    configuration = VehicleConfigurationFinder(data_paths, EpaTestCarListReader()).find_reference(definition)
    engine = model_factory.engine(configuration)
    builder = model_factory.table_builder(configuration, engine)
    settings = ReserveScheduleSettings.for_vehicle(definition)
    fitted = definition.factory_like_schedule
    mark = " " if fitted is not None and fitted.is_own else "*"
    rows = []
    for item in route_drives:
        given = item.drive
        given_table = builder.build(given)
        today = _litres_per_100_km(ReserveShiftSchedule(engine, RULES, settings).select(given_table), engine)
        gears = _litres_per_100_km(gear_optimizer.optimize(given_table), engine)
        fuel_map = _fuel_map(builder, given, drive_factory, band)
        gear_map = GearFuelRateMap(builder, *_map_ranges(given, drive_factory, band)) if gear_aware else None
        for arrival, speed_optimizer in speed_optimizers:
            if isinstance(speed_optimizer, GearAwareSpeedProfileOptimizer):
                planned = speed_optimizer.optimize(given, gear_map)
            else:
                planned = speed_optimizer.optimize(given, fuel_map)
            both = _litres_per_100_km(gear_optimizer.optimize(builder.build(planned)), engine)
            if abs(planned.distance_m - given.distance_m) > 0.002 * given.distance_m:
                raise GearOptimizerError(f"{given.name}: planned drive covers a different distance")
            rows.append(
                f"{definition.display_name:<32} {item.definition.route_id:<14} {arrival:<24} {today:6.2f}{mark} "
                f"{gears:7.2f} {both:12.2f} {100 * (gears - today) / today:+10.1f}% "
                f"{100 * (both - today) / today:+9.1f}% {given.duration_s / 60:12.1f} "
                f"{planned.duration_s / 60:10.1f} {_largest_speed_change_kmh(given, planned):16.1f} km/h"
            )
    return rows


def main(arguments: list[str]) -> int:
    try:
        band = float(_value(arguments, "--band") or DEFAULT_BAND)
        delays = [float(arguments[index + 1]) for index, value in enumerate(arguments[:-1]) if value == "--delay"]
    except ValueError:
        print("--band and --delay need numbers such as 0.1", file=sys.stderr)
        return 2
    only_route, only_vehicle = _value(arguments, "--route"), _value(arguments, "--vehicle")
    try:
        definitions = VehicleCatalog.load(DataPaths.from_repository().vehicle_catalog).definitions
        vehicle_ids = [item.vehicle_id for item in definitions if only_vehicle in (None, item.vehicle_id)]
        if delays:
            print("Never above the given drive's speed, arriving at most the stated share later; L/100 km; * = schedule fitted to another vehicle")
        else:
            print(f"Speed band +/-{100 * band:.0f} % around the given drive; L/100 km; * = schedule fitted to another vehicle")
        print(
            f"{'vehicle':<32} {'road':<14} {'arrival':<24} {'today':>7} {'gears':>7} {'speed+gears':>12} {'gain gears':>11} "
            f"{'gain both':>10} {'minutes: given, planned':>24} {'largest speed change':>21}"
        )
        runner = VehicleRunner("optimize_speed", vehicle_rows)
        options = (band, tuple(delays), only_route, "--gear-aware" in arguments)
        for rows in runner.run(vehicle_ids, options, use_stored="--fresh" not in arguments):
            print("\n".join(rows), flush=True)
    except GearOptimizerError as error:
        print(f"Could not run the optimization: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
