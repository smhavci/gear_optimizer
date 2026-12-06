"""Prints every EPA test configuration found for each study vehicle.

Run from the repository root with: uv run python -m scripts.list_vehicle_configurations
The line marked with '*' is the reference configuration used in the experiments.
"""

import sys

from gear_optimizer.data_paths import DataPaths
from gear_optimizer.engines.alpha_engine_package_reader import AlphaEnginePackageReader
from gear_optimizer.errors import GearOptimizerError
from gear_optimizer.units import RPM_PER_RADIAN_PER_SECOND
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder


def main() -> int:
    try:
        data_paths = DataPaths.from_repository()
        catalog = VehicleCatalog.load(data_paths.vehicle_catalog)
        finder = VehicleConfigurationFinder(data_paths, EpaTestCarListReader())
        engine_reader = AlphaEnginePackageReader()
        for definition in catalog.definitions:
            engine_map = engine_reader.read(data_paths.engine_map(definition.engine_map_file))
            print(f"\n{definition.display_name}  [{definition.gear_count} gears, {definition.gear_ratio_source_status}]")
            print(
                f"  engine: {engine_map.name} | peak torque {engine_map.full_throttle_torque.y.max():.0f} Nm | "
                f"up to {engine_map.maximum_speed_radps * RPM_PER_RADIAN_PER_SECOND:.0f} rpm | "
                f"idle {engine_map.idle_speed_by_vehicle_speed.y.min() * RPM_PER_RADIAN_PER_SECOND:.0f} rpm | "
                f"fuel: {engine_map.fuel_description}, {engine_map.fuel_density_kg_per_l} kg/L"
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
