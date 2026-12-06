"""Writes the results the web page shows, as JSON files under ui/public/data.

Run from the repository root with:
    uv run python -m scripts.export_ui_data [--vehicle <vehicle id> ...] [--fresh]
For every vehicle and road it computes "today" (given drive, factory-like schedule), the optimal
gears on the given drive, and the planned speed with optimal gears: on open roads never faster than
the given drive and arriving 2, 5 or 10 % later; on the rush-hour road following the traffic within
2 or 5 s while knowing its next 30 s or its whole trip. It writes
- catalog.json: vehicles, roads (map line, elevation) and all result numbers;
- series/<vehicle>__<road>.json: speed, gear and fuel along the road for "today" and the main case.
The page only reads these files; no result is computed in the browser.
"""

import json
import sys
from pathlib import Path

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import GearOptimizerError
from gear_optimizer.optimization.dynamic_programming_gear_optimizer import DynamicProgrammingGearOptimizer
from gear_optimizer.optimization.engine_stop_at_standstill import EngineStopAtStandstill
from gear_optimizer.optimization.limited_preview_following_optimizer import LimitedPreviewFollowingOptimizer
from gear_optimizer.optimization.reserve_shift_schedule import ReserveScheduleSettings, ReserveShiftSchedule
from gear_optimizer.optimization.speed_profile_optimizer import SpeedProfileOptimizer
from gear_optimizer.optimization.traffic_following_speed_optimizer import TrafficFollowingSpeedOptimizer
from gear_optimizer.powertrain.gear_plan import GearPlan
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.routes.route_drive_factory import RouteDrive, RouteDriveFactory
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder
from scripts.optimize_speed import CEILING_BAND, RULES, _fuel_map
from scripts.vehicle_runs import REPOSITORY, Options, VehicleRunner

OUTPUT_DIRECTORY = REPOSITORY / "ui" / "public" / "data"
OPEN_ROAD_DELAYS = (0.02, 0.05, 0.10)
FOLLOWING_CASES: tuple[tuple[float, float | None], ...] = ((2.0, 30.0), (2.0, None), (5.0, 30.0), (5.0, None))
MAP_LINE_POINTS = 1500


def _position_m(drive: DriveCycle) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(0.5 * (drive.speed_mps[1:] + drive.speed_mps[:-1]))])


def _stops(drive: DriveCycle) -> int:
    standing = drive.speed_mps == 0.0
    return int(np.sum(standing[1:] & ~standing[:-1]))


def _numbers(plan: GearPlan, drive: DriveCycle, density_kg_per_l: float) -> dict[str, float | int]:
    """Fuel, time and gear changes of one plan, in the units the page shows."""
    litres = float(plan.fuel_g.sum()) / 1000.0 / density_kg_per_l
    kilometres = float(plan.table.distance_m.sum()) / 1000.0
    return {
        "litres": round(litres, 4),
        "litresPer100Km": round(100.0 * litres / kilometres, 3),
        "minutes": round(drive.duration_s / 60.0, 2),
        "stops": _stops(drive),
        "gearChanges": plan.shift_count,
    }


def _series(plan: GearPlan, drive: DriveCycle, density_kg_per_l: float) -> dict[str, list[float]]:
    """Speed, gear and fuel so far at each second, against distance; a standstill keeps its first and last second."""
    kilometres = _position_m(drive) / 1000.0
    litres = np.concatenate([[0.0], np.cumsum(plan.fuel_g)]) / 1000.0 / density_kg_per_l
    gear = np.append(plan.gear_numbers, plan.gear_numbers[-1])
    same_before = np.concatenate([[False], np.diff(kilometres) == 0.0])
    same_after = np.concatenate([np.diff(kilometres) == 0.0, [False]])
    keep = ~(same_before & same_after)
    return {
        "km": np.round(kilometres[keep], 3).tolist(),
        "speedKmh": np.round(3.6 * drive.speed_mps[keep], 1).tolist(),
        "gear": gear[keep].astype(int).tolist(),
        "litres": np.round(litres[keep], 4).tolist(),
    }


def vehicle_rows(vehicle_id: str, options: Options) -> list[str]:
    """One JSON document per road with this vehicle's result numbers and main-case series."""
    data_paths = DataPaths.from_repository()
    model_factory = VehicleFuelModelFactory(data_paths)
    drive_factory = RouteDriveFactory(data_paths)
    gear_optimizer = DynamicProgrammingGearOptimizer(RULES)
    engine_stop = EngineStopAtStandstill()
    definition = VehicleCatalog.load(data_paths.vehicle_catalog).get(vehicle_id)
    configuration = VehicleConfigurationFinder(data_paths, EpaTestCarListReader()).find_reference(definition)
    engine = model_factory.engine(configuration)
    density = engine.fuel_density_kg_per_l
    builder = model_factory.table_builder(configuration, engine)
    settings = ReserveScheduleSettings.for_vehicle(definition)
    documents = []
    for item in drive_factory.drives():
        given = item.drive
        given_table = builder.build(given)
        today = ReserveShiftSchedule(engine, RULES, settings).select(given_table)
        fuel_map = _fuel_map(builder, given, drive_factory, 0.0)
        cases = []
        main_series = None
        if item.definition.traffic_pattern:
            for lag, preview in FOLLOWING_CASES:
                if preview is None:
                    optimizer = TrafficFollowingSpeedOptimizer(lag)
                else:
                    optimizer = LimitedPreviewFollowingOptimizer(lag, preview)
                planned = optimizer.optimize(given, fuel_map)
                plan = gear_optimizer.optimize(builder.build(planned))
                numbers = _numbers(plan, planned, density)
                burned = float(plan.fuel_g.sum())
                share = {flag: engine_stop.fuel_g(plan, only_worthwhile_stops=flag) / burned for flag in (True, False)}
                cases.append(
                    {
                        "kind": "following",
                        "lagSeconds": lag,
                        "previewSeconds": preview,
                        **numbers,
                        "litresPer100KmEngineOffLongStops": round(numbers["litresPer100Km"] * share[True], 3),
                        "litresPer100KmEngineOffEveryStop": round(numbers["litresPer100Km"] * share[False], 3),
                    }
                )
                if main_series is None:
                    main_series = _series(plan, planned, density)
        else:
            for delay in OPEN_ROAD_DELAYS:
                optimizer = SpeedProfileOptimizer(drive_factory.envelope, CEILING_BAND, True, delay)
                planned = optimizer.optimize(given, fuel_map)
                plan = gear_optimizer.optimize(builder.build(planned))
                cases.append({"kind": "ceiling", "delayShare": delay, **_numbers(plan, planned, density)})
                if main_series is None:
                    main_series = _series(plan, planned, density)
        documents.append(
            json.dumps(
                {
                    "vehicleId": vehicle_id,
                    "routeId": item.definition.route_id,
                    "today": _numbers(today, given, density),
                    "gearsOnly": _numbers(gear_optimizer.optimize(given_table), given, density),
                    "cases": cases,
                    "series": {"today": _series(today, given, density), "planned": main_series},
                }
            )
        )
    return documents


def _route_entry(item: RouteDrive) -> dict[str, object]:
    road, drive = item.road, item.drive
    if road.longitude_deg is None or road.latitude_deg is None:
        raise GearOptimizerError(f"{road.name}: the road has no map positions")
    every = max(1, int(np.ceil(road.distance_m.size / MAP_LINE_POINTS)))
    chosen = np.unique(np.concatenate([np.arange(0, road.distance_m.size, every), [road.distance_m.size - 1]]))
    return {
        "id": item.definition.route_id,
        "name": item.definition.display_name,
        "character": item.definition.character,
        "kind": "traffic" if item.definition.traffic_pattern else "open",
        "distanceKm": round(drive.distance_m / 1000.0, 1),
        "meanSpeedKmh": round(3.6 * drive.distance_m / drive.duration_s, 1),
        "totalClimbM": round(item.grade_profile.total_climb_m),
        "line": {
            "km": np.round(road.distance_m[chosen] / 1000.0, 3).tolist(),
            "latitude": np.round(road.latitude_deg[chosen], 6).tolist(),
            "longitude": np.round(road.longitude_deg[chosen], 6).tolist(),
        },
        "elevation": {
            "km": np.round(road.elevation_distance_m / 1000.0, 3).tolist(),
            "metres": np.round(road.elevation_m).astype(int).tolist(),
        },
    }


def _write(path: Path, document: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, separators=(",", ":")), encoding="utf-8")


def main(arguments: list[str]) -> int:
    asked = [arguments[index + 1] for index, value in enumerate(arguments[:-1]) if value == "--vehicle"]
    try:
        data_paths = DataPaths.from_repository()
        definitions = [
            item for item in VehicleCatalog.load(data_paths.vehicle_catalog).definitions if not asked or item.vehicle_id in asked
        ]
        routes = [_route_entry(item) for item in RouteDriveFactory(data_paths).drives()]
        results = []
        runner = VehicleRunner("export_ui_data", vehicle_rows)
        vehicle_ids = [item.vehicle_id for item in definitions]
        for definition, documents in zip(definitions, runner.run(vehicle_ids, (), use_stored="--fresh" not in arguments)):
            for text in documents:
                document = json.loads(text)
                series = document.pop("series")
                _write(OUTPUT_DIRECTORY / "series" / f"{document['vehicleId']}__{document['routeId']}.json", series)
                results.append(document)
            print(f"{definition.display_name}: done", flush=True)
        vehicles = [
            {
                "id": item.vehicle_id,
                "name": item.display_name,
                "gearCount": item.gear_count,
                "ownShiftSchedule": item.factory_like_schedule is not None and item.factory_like_schedule.is_own,
            }
            for item in definitions
        ]
        _write(
            OUTPUT_DIRECTORY / "catalog.json",
            {
                "vehicles": vehicles,
                "routes": routes,
                "results": results,
                "mainCase": {"delayShare": OPEN_ROAD_DELAYS[0], "lagSeconds": FOLLOWING_CASES[0][0], "previewSeconds": FOLLOWING_CASES[0][1]},
            },
        )
        print(f"Wrote {len(results)} results to {OUTPUT_DIRECTORY}")
    except GearOptimizerError as error:
        print(f"Could not export the results: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
