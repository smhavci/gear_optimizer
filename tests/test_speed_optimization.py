"""Tests of the speed profile optimization and of the fuel rate lookup it plans with."""

import numpy as np
import pytest

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.cycles.epa_drive_cycle_reader import EpaDriveCycleReader
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import DataValidationError
from gear_optimizer.optimization.speed_profile_optimizer import SpeedProfileOptimizer
from gear_optimizer.powertrain.cheapest_fuel_rate_map import CheapestFuelRateMap
from gear_optimizer.powertrain.gear_fuel_table_builder import GearFuelTableBuilder
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.routes.acceleration_envelope import AccelerationEnvelope
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder

BAND = 0.10


@pytest.fixture(scope="module")
def data_paths() -> DataPaths:
    return DataPaths.from_repository()


@pytest.fixture(scope="module")
def city_cycle(data_paths: DataPaths) -> DriveCycle:
    return EpaDriveCycleReader().read(data_paths.drive_cycle("uddscol.txt"))


@pytest.fixture(scope="module")
def envelope(data_paths: DataPaths, city_cycle: DriveCycle) -> AccelerationEnvelope:
    highway = EpaDriveCycleReader().read(data_paths.drive_cycle("hwycol.txt"))
    return AccelerationEnvelope([city_cycle, highway])


@pytest.fixture(scope="module")
def builder(data_paths: DataPaths) -> GearFuelTableBuilder:
    definition = VehicleCatalog.load(data_paths.vehicle_catalog).get("chevrolet_malibu_2013_2_5")
    configuration = VehicleConfigurationFinder(data_paths, EpaTestCarListReader()).find_reference(definition)
    factory = VehicleFuelModelFactory(data_paths)
    return factory.table_builder(configuration, factory.engine(configuration))


@pytest.fixture(scope="module")
def fuel_map(builder: GearFuelTableBuilder) -> CheapestFuelRateMap:
    return CheapestFuelRateMap(builder, 30.0, (-2.0, 2.0), (-0.01, 0.01))


def _cheapest_fuel_g(builder: GearFuelTableBuilder, drive: DriveCycle) -> float:
    table = builder.build(drive)
    return float((table.fuel_rate_gps.min(axis=1) * table.step_s).sum())


def test_fuel_rate_map_matches_the_model_on_and_between_its_grid_points(
    builder: GearFuelTableBuilder, fuel_map: CheapestFuelRateMap
) -> None:
    speed, acceleration, grade = np.array([10.0, 20.5]), np.array([0.5, 0.0]), np.array([0.0, 0.0025])
    assert fuel_map.rate_gps(speed, acceleration, grade) == pytest.approx(
        builder.cheapest_fuel_rate_gps(speed, acceleration, grade)
    )
    between = fuel_map.rate_gps(np.array([20.2]), np.array([0.02]), np.array([0.001]))
    exact = fuel_map.exact_rate_gps(np.array([20.2]), np.array([0.02]), np.array([0.001]))
    assert between == pytest.approx(exact, rel=0.05)
    assert np.isinf(fuel_map.rate_gps(np.array([40.0]), np.array([0.0]), np.array([0.0])))
    assert np.isinf(fuel_map.rate_gps(np.array([25.0]), np.array([2.5]), np.array([0.0])))
    # No gear gives a 1.6 t car 6 m/s2 at 108 km/h: the model itself says so.
    assert np.isinf(builder.cheapest_fuel_rate_gps(np.array([30.0]), np.array([6.0]), np.array([0.0])))


def test_cheapest_fuel_rate_agrees_with_the_table_of_a_steady_drive(builder: GearFuelTableBuilder) -> None:
    time = np.arange(11.0)
    table = builder.build(DriveCycle("steady", time, np.full(time.size, 22.0), np.full(time.size, 0.01)))
    direct = builder.cheapest_fuel_rate_gps(np.array([22.0]), np.array([0.0]), np.array([0.01]))
    assert direct[0] == pytest.approx(table.fuel_rate_gps.min(axis=1)[5])


def test_planned_speed_saves_fuel_without_arriving_late_or_leaving_the_band(
    builder: GearFuelTableBuilder,
    fuel_map: CheapestFuelRateMap,
    envelope: AccelerationEnvelope,
    city_cycle: DriveCycle,
) -> None:
    given = DriveCycle("city start", city_cycle.time_s[:341], city_cycle.speed_mps[:341].copy())
    assert given.speed_mps[-1] == 0.0
    planned = SpeedProfileOptimizer(envelope, BAND).optimize(given, fuel_map)
    assert planned.speed_mps[0] == 0.0 and planned.speed_mps[-1] == 0.0
    assert planned.duration_s <= given.duration_s + 1.0
    assert planned.distance_m == pytest.approx(given.distance_m, rel=0.002)
    assert _cheapest_fuel_g(builder, planned) < _cheapest_fuel_g(builder, given)
    given_position = np.concatenate([[0.0], np.cumsum(0.5 * (given.speed_mps[1:] + given.speed_mps[:-1]))])
    planned_position = np.concatenate([[0.0], np.cumsum(0.5 * (planned.speed_mps[1:] + planned.speed_mps[:-1]))])
    distinct, first_index = np.unique(given_position, return_index=True)
    given_there = np.interp(planned_position, distinct, given.speed_mps[first_index])
    fast = given_there > 10.0
    assert np.all(np.abs(planned.speed_mps[fast] / given_there[fast] - 1.0) <= BAND + 0.03)
    assert planned.grade is None


def test_speed_optimizer_rejects_bad_input(envelope: AccelerationEnvelope, fuel_map: CheapestFuelRateMap) -> None:
    with pytest.raises(DataValidationError):
        SpeedProfileOptimizer(envelope, 0.0)
    moving_end = DriveCycle("no stop", np.arange(4.0), np.array([0.0, 3.0, 6.0, 6.0]))
    with pytest.raises(DataValidationError):
        SpeedProfileOptimizer(envelope, BAND).optimize(moving_end, fuel_map)
