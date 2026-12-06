"""Checks the comparison with the EPA's second-by-second recordings."""

import numpy as np
import pytest

from gear_optimizer.data_paths import DataPaths
from gear_optimizer.engines.alpha_engine_package_reader import AlphaEnginePackageReader
from gear_optimizer.errors import DataNotFoundError, DataValidationError
from gear_optimizer.transmissions.driveline_catalog import DrivelineCatalog
from gear_optimizer.transmissions.driveline_loss_model import ConstantEfficiencyDriveline
from gear_optimizer.transmissions.torque_converter_catalog import TorqueConverterCatalog
from gear_optimizer.validation.recorded_drive_comparison import RecordedDriveComparison
from gear_optimizer.validation.recorded_drive_reader import RecordedDriveReader
from gear_optimizer.validation.recorded_test_catalog import RecordedTestCatalog
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder

DATA_PATHS = DataPaths.from_repository()
TESTS = RecordedTestCatalog.load(DATA_PATHS.recorded_test_catalog)
HIGHWAY_TEST = next(test for test in TESTS.definitions if test.test_id == "camry_highway_20180091010")


def test_recording_matches_the_highway_cycle() -> None:
    drive = RecordedDriveReader().read(DATA_PATHS.vehicle_test(HIGHWAY_TEST.recording_file))
    cycle = drive.to_drive_cycle()
    assert drive.whole_seconds == 765
    # The EPA highway cycle is 10.26 miles (16.51 km) long.
    assert cycle.distance_m == pytest.approx(16_510.0, rel=0.01)
    gears = drive.gear_per_second()
    assert gears.min() >= 0 and gears.max() == 8
    assert np.mean(gears == 8) > 0.5


def test_injector_estimate_agrees_with_the_bag_result_and_model_is_close() -> None:
    definition = VehicleCatalog.load(DATA_PATHS.vehicle_catalog).get(HIGHWAY_TEST.vehicle_id)
    rows = RecordedDriveComparison().compare(
        HIGHWAY_TEST,
        RecordedDriveReader().read(DATA_PATHS.vehicle_test(HIGHWAY_TEST.recording_file)),
        VehicleConfigurationFinder(DATA_PATHS, EpaTestCarListReader()).find_reference(definition),
        AlphaEnginePackageReader().read(DATA_PATHS.engine_map(definition.engine_map_file)),
        DrivelineCatalog(DATA_PATHS, ConstantEfficiencyDriveline(1.0)).for_vehicle(definition),
        TorqueConverterCatalog(DATA_PATHS).for_vehicle(definition),
    )
    assert len(rows) == 1
    row = rows[0]
    assert row.injector_l_per_100km == pytest.approx(row.bag_l_per_100km, rel=0.03)
    assert row.model_cheapest_gears_l_per_100km <= row.model_recorded_gears_l_per_100km
    assert abs(row.recorded_gears_error_percent) < 10.0
    assert row.seconds_recorded_gear_unusable < 10


def test_recording_with_wrong_columns_is_rejected(tmp_path) -> None:
    wrong = tmp_path / "wrong.csv"
    wrong.write_text("Elapsed Time [sec],Dyno Roll Speed [mph]\n0,0\n0.1,0\n", encoding="utf-8")
    with pytest.raises(DataNotFoundError):
        RecordedDriveReader().read(wrong)


def test_recording_with_text_values_is_rejected(tmp_path) -> None:
    wrong = tmp_path / "wrong.csv"
    wrong.write_text("Elapsed Time [sec]\n0\nabc\n", encoding="utf-8")
    with pytest.raises(DataValidationError):
        RecordedDriveReader().read(wrong)
