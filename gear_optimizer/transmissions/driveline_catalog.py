"""Chooses the driveline loss model of each study vehicle."""

from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import DataValidationError
from gear_optimizer.transmissions.driveline_loss_model import ConstantEfficiencyDriveline, DrivelineLossModel
from gear_optimizer.transmissions.epa_fev_test_reader import FCA_845RE_LAYOUT, GM_6T40_LAYOUT, EpaFevTestReader
from gear_optimizer.transmissions.epa_ub80e_test_reader import EpaUb80eTestReader
from gear_optimizer.vehicles.vehicle_definition import VehicleDefinition

KIND_TOYOTA_UB80E = "toyota_ub80e"
KIND_NONE = "none"
FEV_LAYOUTS = {"gm_6t40": GM_6T40_LAYOUT, "fca_845re": FCA_845RE_LAYOUT}


class DrivelineCatalog:
    """Driveline losses per vehicle, following the EPA's own practice.

    A vehicle whose transmission the EPA measured uses that measurement. A
    vehicle without one uses the measured transmission of the closest type
    (`transmission_test_is_own` is false for these). Vehicles marked "none" use
    the given fallback.
    """

    def __init__(self, data_paths: DataPaths, fallback: ConstantEfficiencyDriveline) -> None:
        self._data_paths = data_paths
        self._fallback = fallback
        self._loaded: dict[tuple[str, str, tuple[float, ...], float | None], DrivelineLossModel] = {}

    def for_vehicle(self, definition: VehicleDefinition) -> DrivelineLossModel:
        kind = definition.transmission_test_kind
        if kind == KIND_NONE:
            return self._fallback
        if definition.transmission_test_file is None:
            raise DataValidationError(f"{definition.vehicle_id}: transmission test file is missing")
        key = (kind, definition.transmission_test_file, definition.gear_ratios, definition.transmission_final_drive_ratio)
        if key not in self._loaded:
            self._loaded[key] = self._read(definition)
        return self._loaded[key]

    def _read(self, definition: VehicleDefinition) -> DrivelineLossModel:
        path = self._data_paths.transmission_test(str(definition.transmission_test_file))
        if definition.transmission_test_kind == KIND_TOYOTA_UB80E:
            if definition.transmission_final_drive_ratio is None:
                raise DataValidationError(f"{definition.vehicle_id}: UB80E data needs the final drive ratio")
            return EpaUb80eTestReader().read(path, definition.gear_ratios, definition.transmission_final_drive_ratio)
        if definition.transmission_test_kind in FEV_LAYOUTS:
            model = EpaFevTestReader(FEV_LAYOUTS[definition.transmission_test_kind]).read(path)
            if model.gear_count != definition.gear_count:
                raise DataValidationError(
                    f"{definition.vehicle_id}: transmission data has {model.gear_count} gears, "
                    f"vehicle has {definition.gear_count}"
                )
            return model
        raise DataValidationError(
            f"{definition.vehicle_id}: unknown transmission test kind '{definition.transmission_test_kind}'"
        )
