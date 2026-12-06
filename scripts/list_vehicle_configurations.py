"""Prints every EPA test configuration found for each study vehicle.

Run from the repository root with: uv run python -m scripts.list_vehicle_configurations
The line marked with '*' is the reference configuration used in the experiments.
"""

import sys

from gear_optimizer.data_paths import DataPaths
from gear_optimizer.engines.epa_engine_map_reader import EpaEngineMapReader
from gear_optimizer.errors import GearOptimizerError
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder


def main() -> int:
    try:
        data_paths = DataPaths.from_repository()
        catalog = VehicleCatalog.load(data_paths.vehicle_catalog)
        finder = VehicleConfigurationFinder(data_paths, EpaTestCarListReader())
        engine_reader = EpaEngineMapReader()
        for definition in catalog.definitions:
            engine_map = engine_reader.read(data_paths.engine_map(definition.engine_map_file))
            low_rpm, high_rpm = engine_map.speed_range_rpm
            low_nm, high_nm = engine_map.torque_range_nm
            print(f"\n{definition.display_name}  [{definition.gear_count} gears, {definition.gear_ratio_source_status}]")
            print(
                f"  engine map: {engine_map.name} | {engine_map.point_count} points | "
                f"{low_rpm:.0f}-{high_rpm:.0f} rpm | {low_nm:.1f}-{high_nm:.1f} Nm"
            )
            reference = finder.find_reference(definition)
            for configuration in finder.find_all(definition):
                marker = "*" if configuration == reference else " "
                print(
                    f"  {marker} {configuration.epa_model_name:<16} drive={configuration.drive_code} "
                    f"ETW={configuration.equivalent_test_weight_lb:.0f} lb axle={configuration.axle_ratio} "
                    f"N/V={configuration.nv_ratio} A={configuration.target_coef_a_lbf} "
                    f"B={configuration.target_coef_b_lbf_per_mph} C={configuration.target_coef_c_lbf_per_mph2} "
                    f"city={list(configuration.city_fuel_economy_mpg)} "
                    f"highway={list(configuration.highway_fuel_economy_mpg)}"
                )
    except GearOptimizerError as error:
        print(f"Could not list the vehicle data: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
