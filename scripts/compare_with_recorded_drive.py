"""Prints the model against the tests the EPA recorded second by second.

Run from the repository root with:
    uv run python -m scripts.compare_with_recorded_drive [--no-converter]
The model follows the recorded speed and is given the gear the real car used in
every second, so the unknown factory shift schedule plays no part.
"""

import sys

from gear_optimizer.data_paths import DataPaths
from gear_optimizer.engines.alpha_engine_package_reader import AlphaEnginePackageReader
from gear_optimizer.errors import GearOptimizerError
from gear_optimizer.transmissions.driveline_catalog import DrivelineCatalog
from gear_optimizer.transmissions.driveline_loss_model import ConstantEfficiencyDriveline
from gear_optimizer.transmissions.torque_converter_catalog import TorqueConverterCatalog
from gear_optimizer.validation.recorded_drive_comparison import RecordedDriveComparison
from gear_optimizer.validation.recorded_drive_reader import RecordedDriveReader
from gear_optimizer.validation.recorded_test_catalog import RecordedTestCatalog
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder


def main(arguments: list[str]) -> int:
    without_converter = "--no-converter" in arguments
    try:
        data_paths = DataPaths.from_repository()
        vehicles = VehicleCatalog.load(data_paths.vehicle_catalog)
        tests = RecordedTestCatalog.load(data_paths.recorded_test_catalog)
        finder = VehicleConfigurationFinder(data_paths, EpaTestCarListReader())
        drivelines = DrivelineCatalog(data_paths, ConstantEfficiencyDriveline(1.0))
        converters = TorqueConverterCatalog(data_paths)
        rows = []
        for test in tests.definitions:
            definition = vehicles.get(test.vehicle_id)
            rows.extend(
                RecordedDriveComparison().compare(
                    test,
                    RecordedDriveReader().read(data_paths.vehicle_test(test.recording_file)),
                    finder.find_reference(definition),
                    AlphaEnginePackageReader().read(data_paths.engine_map(definition.engine_map_file)),
                    drivelines.for_vehicle(definition),
                    None if without_converter else converters.for_vehicle(definition),
                )
            )
    except GearOptimizerError as error:
        print(f"Could not run the comparison: {error}", file=sys.stderr)
        return 1
    print("L/100 km; error = model against the laboratory bag result (negative = model below measurement)")
    print(
        f"{'test':<30} {'phase':<26} {'bag':>5} {'inject.':>7} {'model, real gears':>18} "
        f"{'model, cheapest':>16} {'gear unusable':>14} {'alternator':>10}"
    )
    for row in rows:
        print(
            f"{row.test_id:<30} {row.phase:<26} {row.bag_l_per_100km:5.2f} {row.injector_l_per_100km:7.2f} "
            f"{row.model_recorded_gears_l_per_100km:9.2f} ({row.recorded_gears_error_percent:+5.1f}%) "
            f"{row.model_cheapest_gears_l_per_100km:7.2f} ({row.cheapest_gears_error_percent:+5.1f}%) "
            f"{row.seconds_recorded_gear_unusable:6d} of {row.seconds:<4d} {row.mean_alternator_power_w:8.0f} W"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
