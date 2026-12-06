"""Prints modelled against EPA-measured fuel consumption for every test configuration.

Run from the repository root with:
    uv run python -m scripts.compare_with_epa [driveline_efficiency]
The driveline efficiency defaults to 1.0 (no transmission losses).
"""

import sys
from collections import defaultdict

import numpy as np

from gear_optimizer.cycles.epa_drive_cycle_reader import EpaDriveCycleReader
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.engines.alpha_engine_package_reader import AlphaEnginePackageReader
from gear_optimizer.errors import GearOptimizerError
from gear_optimizer.validation.epa_comparison import EpaComparison, EpaComparisonRow
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder

CITY_CYCLE_FILE = "uddscol.txt"
HIGHWAY_CYCLE_FILE = "hwycol.txt"


def main(arguments: list[str]) -> int:
    try:
        driveline_efficiency = float(arguments[0]) if arguments else 1.0
    except ValueError:
        print(f"Driveline efficiency must be a number, got '{arguments[0]}'", file=sys.stderr)
        return 2
    try:
        data_paths = DataPaths.from_repository()
        cycle_reader = EpaDriveCycleReader()
        comparison = EpaComparison(
            city_cycle=cycle_reader.read(data_paths.drive_cycle(CITY_CYCLE_FILE)),
            highway_cycle=cycle_reader.read(data_paths.drive_cycle(HIGHWAY_CYCLE_FILE)),
            driveline_efficiency=driveline_efficiency,
        )
        catalog = VehicleCatalog.load(data_paths.vehicle_catalog)
        finder = VehicleConfigurationFinder(data_paths, EpaTestCarListReader())
        engine_reader = AlphaEnginePackageReader()
        rows: list[EpaComparisonRow] = []
        for definition in catalog.definitions:
            engine = engine_reader.read(data_paths.engine_map(definition.engine_map_file))
            for configuration in finder.find_all(definition):
                rows.extend(comparison.compare(configuration, engine))
    except GearOptimizerError as error:
        print(f"Could not run the comparison: {error}", file=sys.stderr)
        return 1

    print(f"Driveline efficiency: {driveline_efficiency}")
    print(f"{'vehicle / configuration':<74} {'phase':<26} {'EPA':>6} {'model':>6} {'error':>7}")
    for row in rows:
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
