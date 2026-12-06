"""Tests of the real-road drives: reading the downloaded files, the generated speed profile and the slope."""

import numpy as np
import pytest

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.cycles.epa_drive_cycle_reader import EpaDriveCycleReader
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import DataValidationError
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.routes.acceleration_envelope import AccelerationEnvelope
from gear_optimizer.routes.congested_drive_builder import CongestedDriveBuilder
from gear_optimizer.routes.road_grade_profile import RoadGradeProfile
from gear_optimizer.routes.road_route import RoadRoute
from gear_optimizer.routes.road_route_reader import RoadRouteReader
from gear_optimizer.routes.route_catalog import RouteCatalog
from gear_optimizer.routes.route_drive_builder import COMFORT_LATERAL_ACCELERATION_G, STANDARD_GRAVITY_MPS2, RouteDriveBuilder
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder

MAP_SPEED_MPS = 25.0
BEND_RADIUS_M = 100.0


@pytest.fixture(scope="module")
def data_paths() -> DataPaths:
    return DataPaths.from_repository()


@pytest.fixture(scope="module")
def envelope(data_paths: DataPaths) -> AccelerationEnvelope:
    reader = EpaDriveCycleReader()
    return AccelerationEnvelope([reader.read(data_paths.drive_cycle(name)) for name in ("uddscol.txt", "hwycol.txt")])


def _road(east: np.ndarray, north: np.ndarray, rise_m: float) -> RoadRoute:
    distance = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(east), np.diff(north)))])
    height_distance = np.linspace(0.0, distance[-1], 60)
    return RoadRoute(
        name="synthetic",
        distance_m=distance,
        east_m=east,
        north_m=north,
        map_speed_mps=np.full(distance.size - 1, MAP_SPEED_MPS),
        elevation_distance_m=height_distance,
        elevation_m=rise_m * height_distance / distance[-1],
    )


def test_straight_road_drive_starts_and_ends_at_rest_and_respects_the_limits(envelope: AccelerationEnvelope) -> None:
    east = np.linspace(0.0, 3000.0, 301)
    road = _road(east, np.zeros(east.size), rise_m=90.0)
    drive = RouteDriveBuilder(envelope).build(road, RoadGradeProfile(road))
    change = np.diff(drive.speed_mps)
    assert drive.speed_mps[0] == 0.0 and drive.speed_mps[-1] == 0.0
    assert abs(drive.distance_m - 3000.0) < 5.0
    assert drive.speed_mps.max() == pytest.approx(MAP_SPEED_MPS, abs=0.01)
    assert change.max() <= float(envelope.maximum_acceleration_mps2(0.0)) + 1e-6
    assert change.min() >= -envelope.maximum_braking_mps2 - 0.25
    assert drive.grade is not None
    assert np.median(drive.grade) == pytest.approx(0.03, abs=0.002)


def test_bend_slows_the_drive_to_the_comfort_speed(envelope: AccelerationEnvelope) -> None:
    straight = np.linspace(0.0, 1000.0, 101)
    angle = np.linspace(0.0, np.pi / 2.0, 40)[1:]
    east = np.concatenate([straight, 1000.0 + BEND_RADIUS_M * np.sin(angle)])
    north = np.concatenate([np.zeros(straight.size), BEND_RADIUS_M * (1.0 - np.cos(angle))])
    last_east, last_north = east[-1], north[-1]
    east = np.concatenate([east, np.full(100, last_east)])
    north = np.concatenate([north, last_north + np.linspace(10.0, 1000.0, 100)])
    road = _road(east, north, rise_m=0.0)
    drive = RouteDriveBuilder(envelope).build(road, RoadGradeProfile(road))
    position = np.concatenate([[0.0], np.cumsum(0.5 * (drive.speed_mps[1:] + drive.speed_mps[:-1]))])
    # The bend's radius is measured over a 30 m baseline, so its first and last 30 m blend into the straights.
    in_bend = (position > 1035.0) & (position < 1000.0 + 0.5 * np.pi * BEND_RADIUS_M - 35.0)
    comfort_speed = np.sqrt(COMFORT_LATERAL_ACCELERATION_G * STANDARD_GRAVITY_MPS2 * BEND_RADIUS_M)
    assert in_bend.any()
    assert drive.speed_mps[in_bend].max() <= 1.05 * comfort_speed
    assert drive.speed_mps.max() > 1.5 * comfort_speed


def test_gentle_bend_drawn_with_few_points_does_not_slow_the_drive(envelope: AccelerationEnvelope) -> None:
    # A 1000 m radius motorway bend drawn with a corner every 120 m: comfort speed there is 178 km/h.
    angle = np.arange(0.0, 3.0, 0.12)
    road = _road(1000.0 * np.sin(angle), 1000.0 * (1.0 - np.cos(angle)), rise_m=0.0)
    drive = RouteDriveBuilder(envelope).build(road, RoadGradeProfile(road))
    cruising = slice(60, drive.speed_mps.size - 60)
    assert drive.speed_mps[cruising].min() == pytest.approx(MAP_SPEED_MPS, abs=0.01)


def test_downloaded_roads_are_read_with_their_length_and_elevation(data_paths: DataPaths) -> None:
    catalog = RouteCatalog.load(data_paths.route_catalog)
    assert [route.route_id for route in catalog.definitions] == ["ankara_nigde", "kas_kemer", "bursa_kutahya", "sisli_pendik"]
    assert catalog.get("ankara_nigde").maximum_grade == pytest.approx(0.04)
    assert catalog.get("kas_kemer").traffic_pattern == ()
    assert len(catalog.get("sisli_pendik").traffic_pattern) == 5
    road = RoadRouteReader().read("Kas - Kemer", data_paths.route_road("kas_kemer"), data_paths.route_elevation("kas_kemer"))
    assert road.length_m == pytest.approx(139_600.0, rel=0.005)
    assert road.elevation_m.min() >= -10.0 and road.elevation_m.max() == pytest.approx(649.0)
    with pytest.raises(DataValidationError):
        RoadRouteReader().read("mixed", data_paths.route_road("kas_kemer"), data_paths.route_elevation("ankara_nigde"))


def test_grade_limit_cuts_back_only_the_slopes_above_it() -> None:
    east = np.linspace(0.0, 3000.0, 301)
    road = _road(east, np.zeros(east.size), rise_m=300.0)
    free = RoadGradeProfile(road)
    limited = RoadGradeProfile(road, maximum_grade=0.06)
    gentle = RoadGradeProfile(road, maximum_grade=0.20)
    assert np.median(free.grade) == pytest.approx(0.10, abs=0.005)
    assert np.abs(limited.grade).max() == pytest.approx(0.06)
    assert limited.limited_share > 0.5
    assert gentle.limited_share == 0.0 and np.array_equal(gentle.grade, free.grade)
    assert limited.total_climb_m < free.total_climb_m
    with pytest.raises(DataValidationError):
        RoadGradeProfile(road, maximum_grade=6.0)


def test_rush_hour_drive_repeats_the_measured_pattern_over_the_whole_road(data_paths: DataPaths) -> None:
    reader = EpaDriveCycleReader()
    stop_and_go = reader.read(data_paths.drive_cycle("epa_new_york_city_cycle.txt"))
    assert stop_and_go.duration_s == 600.0
    city = reader.read(data_paths.drive_cycle("uddscol.txt"))
    istanbul_pattern = CongestedDriveBuilder([stop_and_go] * 4 + [city])
    assert istanbul_pattern.pattern_mean_speed_mps * 3.6 == pytest.approx(18.7, abs=0.1)
    assert stop_and_go.distance_m == pytest.approx(1.18 * 1609.344, rel=0.01)
    east = np.linspace(0.0, 5000.0, 501)
    road = _road(east, np.zeros(east.size), rise_m=100.0)
    builder = CongestedDriveBuilder([stop_and_go])
    drive = builder.build(road, RoadGradeProfile(road))
    assert drive.speed_mps[0] == 0.0 and drive.speed_mps[-1] == 0.0
    assert abs(drive.distance_m - 5000.0) < 20.0
    assert drive.speed_mps.max() <= stop_and_go.speed_mps.max() + 1e-9
    assert np.array_equal(drive.speed_mps[: stop_and_go.speed_mps.size], stop_and_go.speed_mps)
    assert drive.distance_m / drive.duration_s == pytest.approx(builder.pattern_mean_speed_mps, rel=0.1)
    moving = DriveCycle("never stops", np.arange(3.0), np.array([0.0, 5.0, 5.0]))
    with pytest.raises(DataValidationError):
        CongestedDriveBuilder([moving])


def test_climbing_costs_fuel_and_descending_saves_it(data_paths: DataPaths) -> None:
    definition = VehicleCatalog.load(data_paths.vehicle_catalog).get("chevrolet_malibu_2013_2_5")
    configuration = VehicleConfigurationFinder(data_paths, EpaTestCarListReader()).find_reference(definition)
    factory = VehicleFuelModelFactory(data_paths)
    builder = factory.table_builder(configuration, factory.engine(configuration))
    time = np.arange(61.0)
    speed = np.full(time.size, 25.0)

    def cheapest_fuel(grade: float | None) -> float:
        cycle = DriveCycle("steady", time, speed, None if grade is None else np.full(time.size, grade))
        table = builder.build(cycle)
        return float((table.fuel_rate_gps.min(axis=1) * table.step_s).sum())

    flat = cheapest_fuel(None)
    assert cheapest_fuel(0.0) == pytest.approx(flat)
    assert cheapest_fuel(0.03) > 1.5 * flat
    assert cheapest_fuel(-0.03) < 0.5 * flat
    with pytest.raises(DataValidationError):
        DriveCycle("broken", time, speed, np.full(time.size, 0.5))
