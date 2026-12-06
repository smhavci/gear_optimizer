"""Chooses the driveline loss model of each study vehicle."""

from gear_optimizer.data_paths import DataPaths
from gear_optimizer.transmissions.driveline_loss_model import ConstantEfficiencyDriveline, DrivelineLossModel
from gear_optimizer.transmissions.epa_ub80e_test_reader import EpaUb80eTestReader
from gear_optimizer.vehicles.vehicle_definition import VehicleDefinition


class DrivelineCatalog:
    """Measured losses where the EPA tested the vehicle's transmission, a stated fallback elsewhere."""

    def __init__(self, data_paths: DataPaths, fallback: ConstantEfficiencyDriveline) -> None:
        self._data_paths = data_paths
        self._fallback = fallback
        self._reader = EpaUb80eTestReader()
        self._loaded: dict[str, DrivelineLossModel] = {}

    def for_vehicle(self, definition: VehicleDefinition) -> DrivelineLossModel:
        if definition.transmission_test_file is None or definition.transmission_final_drive_ratio is None:
            return self._fallback
        if definition.vehicle_id not in self._loaded:
            self._loaded[definition.vehicle_id] = self._reader.read(
                self._data_paths.transmission_test(definition.transmission_test_file),
                definition.gear_ratios,
                definition.transmission_final_drive_ratio,
            )
        return self._loaded[definition.vehicle_id]
