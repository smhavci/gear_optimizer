"""Checks that every source file loads and that the study vehicles are found in the EPA data."""

from pathlib import Path

import numpy as np
import pytest

from gear_optimizer.cycles.epa_drive_cycle_reader import EpaDriveCycleReader
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.engines.alpha_engine_package_reader import AlphaEnginePackageReader
from gear_optimizer.errors import DataNotFoundError, DataValidationError
from gear_optimizer.units import METERS_PER_SECOND_PER_MPH, RPM_PER_RADIAN_PER_SECOND
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder

DATA_PATHS = DataPaths.from_repository()
CATALOG = VehicleCatalog.load(DATA_PATHS.vehicle_catalog)
FINDER = VehicleConfigurationFinder(DATA_PATHS, EpaTestCarListReader())
VEHICLE_IDS = [definition.vehicle_id for definition in CATALOG.definitions]


def test_catalog_holds_the_ten_study_vehicles() -> None:
    assert len(CATALOG.definitions) == 10


@pytest.mark.parametrize("vehicle_id", VEHICLE_IDS)
def test_engine_loads_with_plausible_values(vehicle_id: str) -> None:
    definition = CATALOG.get(vehicle_id)
    engine = AlphaEnginePackageReader().read(DATA_PATHS.engine_map(definition.engine_map_file))
    idle_rpm = engine.idle_speed_by_vehicle_speed.y * RPM_PER_RADIAN_PER_SECOND
    assert engine.displacement_l == pytest.approx(definition.displacement_l, abs=0.05)
    assert 4000 <= engine.maximum_speed_radps * RPM_PER_RADIAN_PER_SECOND <= 7500
    assert 150 < engine.full_throttle_torque.y.max() < 650
    assert np.all((500 <= idle_rpm) & (idle_rpm <= 1100))
    assert np.all(engine.closed_throttle_torque.y < 0)
    expected_fuel = "Diesel" if definition.fuel == "diesel" else ""
    assert expected_fuel in engine.fuel_description


def test_engine_fuel_rate_reproduces_grid_points_and_never_goes_negative() -> None:
    engine = AlphaEnginePackageReader().read(DATA_PATHS.engine_map("mazda_2018_2_5l_skyactiv_g_tier2.zip"))
    speed, torque = np.meshgrid(engine.grid_speed_radps, engine.grid_torque_nm)
    rates = engine.fuel_rate_gps(speed, torque)
    assert np.allclose(rates, np.maximum(engine.fuel_rate_grid_gps, 0.0))
    assert engine.fuel_rate_grid_gps.min() < 0
    assert rates.min() == 0.0


@pytest.mark.parametrize(
    ("file_name", "last_second", "distance_miles"),
    [("uddscol.txt", 1369, 7.45), ("hwycol.txt", 765, 10.26)],
)
def test_drive_cycle_matches_published_length(file_name: str, last_second: int, distance_miles: float) -> None:
    cycle = EpaDriveCycleReader().read(DATA_PATHS.drive_cycle(file_name))
    miles = cycle.distance_m / METERS_PER_SECOND_PER_MPH / 3600.0
    assert cycle.duration_s == last_second
    assert miles == pytest.approx(distance_miles, abs=0.02)


@pytest.mark.parametrize("vehicle_id", VEHICLE_IDS)
def test_vehicle_has_a_complete_reference_configuration(vehicle_id: str) -> None:
    definition = CATALOG.get(vehicle_id)
    configuration = FINDER.find_reference(definition)
    assert configuration.has_city_and_highway_tests
    assert 1300 <= configuration.test_mass_kg <= 2200
    assert configuration.road_load_c_n_per_mps2 > 0
    assert all(15 < value < 80 for value in configuration.city_fuel_economy_mpg)
    assert all(25 < value < 90 for value in configuration.highway_fuel_economy_mpg)


@pytest.mark.parametrize("vehicle_id", VEHICLE_IDS)
def test_top_gear_engine_speed_reproduces_the_epa_nv_ratio(vehicle_id: str) -> None:
    configuration = FINDER.find_reference(CATALOG.get(vehicle_id))
    top_gear = configuration.definition.gear_count
    rpm_at_one_mph = configuration.engine_speed_rpm(METERS_PER_SECOND_PER_MPH, top_gear)
    assert rpm_at_one_mph == pytest.approx(configuration.nv_ratio)
    assert configuration.engine_speed_rpm(METERS_PER_SECOND_PER_MPH, 1) > rpm_at_one_mph


def test_repeated_epa_rows_of_one_test_are_counted_once() -> None:
    # The 2015 list repeats each BMW 535d test once per exhaust aftertreatment device.
    reference = FINDER.find_reference(CATALOG.get("bmw_535d_2015"))
    assert reference.city_fuel_economy_mpg == (33.4, 32.4)
    assert reference.highway_fuel_economy_mpg == (53.2, 53.8)


def test_unknown_vehicle_and_missing_file_are_reported() -> None:
    with pytest.raises(DataNotFoundError):
        CATALOG.get("no_such_vehicle")
    with pytest.raises(DataNotFoundError):
        DATA_PATHS.engine_map("no_such_package.zip")


def test_malformed_drive_cycle_is_rejected(tmp_path: Path) -> None:
    broken = tmp_path / "broken.txt"
    broken.write_text("X.TXT\tBroken cycle\nTest Time, secs Target Speed, mph\n0\t0\n1\tfast\n2\t3\n", encoding="ascii")
    with pytest.raises(DataValidationError):
        EpaDriveCycleReader().read(broken)
