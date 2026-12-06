"""Prints modelled against EPA-measured fuel consumption for every test configuration.

Run from the repository root with:
    uv run python -m scripts.compare_with_epa [driveline_efficiency] [--rows] [--no-accessories]
        [--standard-accessories] [--no-inertia] [--no-converter] [--no-fuel-cut-limit]
Vehicles with measured or stand-in transmission data use those losses. Any
others use the given constant driveline efficiency (default 1.0, no losses).
The electrical load is the one the EPA measured on the vehicle where it did so,
else the EPA's standard 390 W; `--standard-accessories` uses 390 W for all.
`--rows` also prints every single measurement. `--no-accessories` leaves out
the electrical load, `--no-inertia` the engine's rotating mass
and `--no-converter` the torque converter slip, to show what each adds.
"""

import sys
from collections import defaultdict

import numpy as np

from gear_optimizer.cycles.epa_drive_cycle_reader import EpaDriveCycleReader
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.engines.alpha_engine_package_reader import AlphaEnginePackageReader
from gear_optimizer.errors import GearOptimizerError
from gear_optimizer.powertrain.accessory_load import AccessoryLoad
from gear_optimizer.powertrain.engine_inertia import EngineInertia
from gear_optimizer.powertrain.fuel_cut_limit import FuelCutLimit
from gear_optimizer.transmissions.driveline_catalog import DrivelineCatalog
from gear_optimizer.transmissions.driveline_loss_model import ConstantEfficiencyDriveline
from gear_optimizer.transmissions.torque_converter_catalog import TorqueConverterCatalog
from gear_optimizer.validation.epa_comparison import EpaComparison, EpaComparisonRow
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder

CITY_CYCLE_FILE = "uddscol.txt"
HIGHWAY_CYCLE_FILE = "hwycol.txt"


def main(arguments: list[str]) -> int:
    show_every_row = "--rows" in arguments
    without_accessories = "--no-accessories" in arguments
    without_inertia = "--no-inertia" in arguments
    without_converter = "--no-converter" in arguments
    numbers = [argument for argument in arguments if not argument.startswith("--")]
    try:
        driveline_efficiency = float(numbers[0]) if numbers else 1.0
    except ValueError:
        print(f"Driveline efficiency must be a number, got '{numbers[0]}'", file=sys.stderr)
        return 2
    try:
        data_paths = DataPaths.from_repository()
        cycle_reader = EpaDriveCycleReader()
        comparison = EpaComparison(
            city_cycle=cycle_reader.read(data_paths.drive_cycle(CITY_CYCLE_FILE)),
            highway_cycle=cycle_reader.read(data_paths.drive_cycle(HIGHWAY_CYCLE_FILE)),
        )
        drivelines = DrivelineCatalog(data_paths, ConstantEfficiencyDriveline(driveline_efficiency))
        converters = TorqueConverterCatalog(data_paths)
        catalog = VehicleCatalog.load(data_paths.vehicle_catalog)
        finder = VehicleConfigurationFinder(data_paths, EpaTestCarListReader())
        engine_reader = AlphaEnginePackageReader()
        standard_only = "--standard-accessories" in arguments
        engine_inertia = EngineInertia.none() if without_inertia else EngineInertia.epa_malibu_measurement()
        print(f"engine inertia = {engine_inertia.description}")
        rows: list[EpaComparisonRow] = []
        for definition in catalog.definitions:
            engine = engine_reader.read(data_paths.engine_map(definition.engine_map_file))
            driveline = drivelines.for_vehicle(definition)
            converter = None if without_converter else converters.for_vehicle(definition)
            print(f"{definition.display_name}: driveline = {driveline.description}")
            print(f"    converter = {converter.description if converter else 'not modelled'}")
            if without_accessories:
                accessories = AccessoryLoad.none()
            elif standard_only:
                accessories = AccessoryLoad.epa_present_vehicles()
            else:
                accessories = AccessoryLoad.for_vehicle(definition)
            print(f"    accessories = {accessories.description}")
            fuel_cut = FuelCutLimit.none() if "--no-fuel-cut-limit" in arguments else FuelCutLimit.for_vehicle(definition)
            print(f"    fuel cut = {fuel_cut.description}")
            for configuration in finder.find_all(definition):
                rows.extend(
                    comparison.compare(
                        configuration, engine, driveline, accessories, engine_inertia, converter, fuel_cut
                    )
                )
    except GearOptimizerError as error:
        print(f"Could not run the comparison: {error}", file=sys.stderr)
        return 1

    rows_to_print = rows if show_every_row else []
    print(f"\n{'vehicle / configuration':<74} {'phase':<26} {'EPA':>6} {'model':>6} {'error':>7}")
    for row in rows_to_print:
        name = f"{row.vehicle_name} | {row.configuration_label}"
        print(
            f"{name:<74} {row.phase:<26} {row.measured_l_per_100km:6.2f} "
            f"{row.modelled_l_per_100km:6.2f} {row.error_percent:+6.1f}%"
        )

    print("\nMean error by vehicle and phase (L/100 km; negative = model below measurement)")
    grouped: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        grouped[(row.vehicle_name, row.phase)].append(row.error_percent)
    for (vehicle_name, phase), errors in grouped.items():
        print(f"  {vehicle_name:<32} {phase:<26} {np.mean(errors):+6.1f}%  ({len(errors)} measurement(s))")
    by_phase: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        by_phase[row.phase].append(row.error_percent)
    print("\nAll vehicles")
    for phase, errors in by_phase.items():
        print(
            f"  {phase:<26} mean {np.mean(errors):+6.1f}%   spread (std) {np.std(errors):5.1f}%   "
            f"range {min(errors):+6.1f}% to {max(errors):+6.1f}%   ({len(errors)} measurements)"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
