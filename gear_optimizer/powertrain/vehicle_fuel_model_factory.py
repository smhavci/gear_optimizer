"""Puts together the complete fuel model of a study vehicle from the data files."""

from gear_optimizer.data_paths import DataPaths
from gear_optimizer.engines.alpha_engine_package_reader import AlphaEnginePackageReader
from gear_optimizer.engines.engine_model import EngineModel
from gear_optimizer.powertrain.accessory_load import AccessoryLoad
from gear_optimizer.powertrain.engine_inertia import EngineInertia
from gear_optimizer.powertrain.fuel_cut_limit import FuelCutLimit
from gear_optimizer.powertrain.gear_fuel_table_builder import GearFuelTableBuilder
from gear_optimizer.transmissions.driveline_catalog import DrivelineCatalog
from gear_optimizer.transmissions.driveline_loss_model import ConstantEfficiencyDriveline
from gear_optimizer.transmissions.torque_converter_catalog import TorqueConverterCatalog
from gear_optimizer.vehicles.vehicle_configuration import VehicleConfiguration


class VehicleFuelModelFactory:
    """Builds the validated model of step 2 (all losses switched on) for a vehicle configuration."""

    def __init__(self, data_paths: DataPaths) -> None:
        self._data_paths = data_paths
        self._engine_reader = AlphaEnginePackageReader()
        self._drivelines = DrivelineCatalog(data_paths, ConstantEfficiencyDriveline(1.0))
        self._converters = TorqueConverterCatalog(data_paths)

    def engine(self, configuration: VehicleConfiguration) -> EngineModel:
        return self._engine_reader.read(self._data_paths.engine_map(configuration.definition.engine_map_file))

    def table_builder(self, configuration: VehicleConfiguration, engine: EngineModel) -> GearFuelTableBuilder:
        definition = configuration.definition
        return GearFuelTableBuilder(
            configuration,
            engine,
            self._drivelines.for_vehicle(definition),
            AccessoryLoad.for_vehicle(definition),
            EngineInertia.epa_malibu_measurement(),
            self._converters.for_vehicle(definition),
            FuelCutLimit.for_vehicle(definition),
        )
