"""Optimizes speed and gears on the rush-hour road for a car that follows the traffic ahead of it.

Run from the repository root with:
    uv run python -m scripts.optimize_following [--lag <seconds> ...] [--preview <seconds>|all ...] [--vehicle <vehicle id>] [--fresh]
Vehicles are computed side by side and finished results are stored; --fresh computes them again.
The given drive is the vehicle in front. The planned drive never gets ahead of it and passes every
place at most <lag> seconds after it. Without --preview the planner knows the leader's whole trip;
with --preview it only knows the leader's next <seconds> and re-plans at every step ('all' adds the
all-knowing plan for comparison). For each vehicle and case it prints, in L/100 km:
- today: the given drive with the factory-like shift schedule;
- gears: the given drive with the optimal gear plan;
- speed+gears: the planned following drive with the optimal gear plan;
and how the planned drive differs: its duration, number of full stops, and how far it was ever ahead
of or behind the leader. The last two columns are a supplementary estimate kept apart from the main
result: the gain against "today" if the planned drive also switched its engine off at stops longer
than the restart cost, or at every stop ("today" itself always idles).
"""

import sys

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import GearOptimizerError
from gear_optimizer.optimization.dynamic_programming_gear_optimizer import DynamicProgrammingGearOptimizer
from gear_optimizer.optimization.engine_stop_at_standstill import EngineStopAtStandstill
from gear_optimizer.optimization.limited_preview_following_optimizer import LimitedPreviewFollowingOptimizer
from gear_optimizer.optimization.reserve_shift_schedule import ReserveScheduleSettings, ReserveShiftSchedule
from gear_optimizer.optimization.traffic_following_speed_optimizer import TrafficFollowingSpeedOptimizer
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.routes.route_drive_factory import RouteDriveFactory
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder
from scripts.optimize_speed import RULES, _fuel_map, _litres_per_100_km, _value
from scripts.vehicle_runs import Options, VehicleRunner

DEFAULT_LAGS_S = (2.0, 5.0, 10.0)
PLACE_TOLERANCE_M = 2.0


def _position(drive: DriveCycle) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(0.5 * (drive.speed_mps[1:] + drive.speed_mps[:-1]))])


def _stops(drive: DriveCycle) -> int:
    standing = drive.speed_mps == 0.0
    return int(np.sum(standing[1:] & ~standing[:-1]))


def _gap(leader: DriveCycle, follower: DriveCycle) -> tuple[float, float]:
    """Largest distance ahead of the leader (m) and largest delay behind it (s) over the whole drive."""
    leader_position, follower_position = _position(leader), _position(follower)
    seconds = min(leader.time_s.size, follower.time_s.size)
    ahead = float((follower_position[:seconds] - leader_position[:seconds]).max())
    # When the leader left each place: the last moment it was there.
    place, last_index = np.unique(leader_position[::-1], return_index=True)
    left_at = (leader_position.size - 1 - last_index).astype(float)
    # The planner works to within 2 m, and next to a queue 2 m of road can be a minute of standing:
    # the follower counts as having reached a place once it is within 2 m of it.
    near = place[place > PLACE_TOLERANCE_M] - PLACE_TOLERANCE_M
    distinct, first_index = np.unique(follower_position, return_index=True)
    reached = np.interp(near, distinct, follower.time_s[first_index])
    return ahead, float((reached - left_at[place > PLACE_TOLERANCE_M]).max())


def vehicle_rows(vehicle_id: str, options: Options) -> list[str]:
    """The printed rows of one vehicle; `options` is (delays behind the leader, previews with None = whole trip)."""
    lags, previews = options
    if not isinstance(lags, tuple) or not isinstance(previews, tuple):
        raise GearOptimizerError("optimize_following: options must be (lags, previews)")
    data_paths = DataPaths.from_repository()
    model_factory = VehicleFuelModelFactory(data_paths)
    drive_factory = RouteDriveFactory(data_paths)
    gear_optimizer = DynamicProgrammingGearOptimizer(RULES)
    engine_stop = EngineStopAtStandstill()
    definition = VehicleCatalog.load(data_paths.vehicle_catalog).get(vehicle_id)
    configuration = VehicleConfigurationFinder(data_paths, EpaTestCarListReader()).find_reference(definition)
    engine = model_factory.engine(configuration)
    builder = model_factory.table_builder(configuration, engine)
    settings = ReserveScheduleSettings.for_vehicle(definition)
    fitted = definition.factory_like_schedule
    mark = " " if fitted is not None and fitted.is_own else "*"
    rows = []
    for item in drive_factory.drives():
        if not item.definition.traffic_pattern:
            continue
        given = item.drive
        given_table = builder.build(given)
        today = _litres_per_100_km(ReserveShiftSchedule(engine, RULES, settings).select(given_table), engine)
        gears = _litres_per_100_km(gear_optimizer.optimize(given_table), engine)
        fuel_map = _fuel_map(builder, given, drive_factory, 0.0)
        for lag, preview in [(lag, preview) for lag in lags for preview in previews]:
            optimizer: TrafficFollowingSpeedOptimizer
            if preview is None:
                optimizer, sees = TrafficFollowingSpeedOptimizer(float(lag)), "all"
            else:
                optimizer, sees = LimitedPreviewFollowingOptimizer(float(lag), float(preview)), f"{preview:g} s"
            planned = optimizer.optimize(given, fuel_map)
            plan = gear_optimizer.optimize(builder.build(planned))
            both = _litres_per_100_km(plan, engine)
            burned = float(plan.fuel_g.sum())
            off_worthwhile = both * engine_stop.fuel_g(plan, only_worthwhile_stops=True) / burned
            off_always = both * engine_stop.fuel_g(plan, only_worthwhile_stops=False) / burned
            ahead, behind = _gap(given, planned)
            if isinstance(optimizer, LimitedPreviewFollowingOptimizer) and optimizer.emergency_moves:
                sees += f" ({optimizer.emergency_moves} emergency brakings)"
            rows.append(
                f"{definition.display_name:<32} {item.definition.route_id:<13} {lag:5.0f} {sees:>5} {today:6.2f}{mark} {gears:7.2f} "
                f"{both:12.2f} {100 * (gears - today) / today:+10.1f}% {100 * (both - today) / today:+9.1f}% "
                f"{given.duration_s / 60:12.1f} {planned.duration_s / 60:10.1f} {_stops(given):11d} {_stops(planned):9d} "
                f"{ahead:13.1f} {behind:14.1f} {100 * (off_worthwhile - today) / today:+16.1f}% {100 * (off_always - today) / today:+13.1f}%"
            )
    return rows


def main(arguments: list[str]) -> int:
    try:
        lags = [float(arguments[index + 1]) for index, value in enumerate(arguments[:-1]) if value == "--lag"]
        previews: list[float | None] = [
            None if arguments[index + 1] == "all" else float(arguments[index + 1])
            for index, value in enumerate(arguments[:-1])
            if value == "--preview"
        ]
    except ValueError:
        print("--lag needs a number of seconds and --preview a number of seconds or 'all'", file=sys.stderr)
        return 2
    only_vehicle = _value(arguments, "--vehicle")
    try:
        definitions = VehicleCatalog.load(DataPaths.from_repository().vehicle_catalog).definitions
        vehicle_ids = [item.vehicle_id for item in definitions if only_vehicle in (None, item.vehicle_id)]
        print("L/100 km; * = schedule fitted to another vehicle; gains are against 'today'")
        print(
            f"{'vehicle':<32} {'road':<13} {'lag s':>5} {'sees':>5} {'today':>7} {'gears':>7} {'speed+gears':>12} {'gain gears':>11} "
            f"{'gain both':>10} {'minutes: given, planned':>24} {'stops: given, planned':>22} {'most ahead m':>13} {'most behind s':>14} "
            f"{'+off, stops>10s':>17} {'+off, always':>14}"
        )
        options = (tuple(lags or DEFAULT_LAGS_S), tuple(previews or [None]))
        runner = VehicleRunner("optimize_following", vehicle_rows)
        for rows in runner.run(vehicle_ids, options, use_stored="--fresh" not in arguments):
            print("\n".join(rows), flush=True)
    except GearOptimizerError as error:
        print(f"Could not run the optimization: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
