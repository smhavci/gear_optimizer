"""Chooses the torque converter characteristic of each study vehicle."""

from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import DataValidationError
from gear_optimizer.transmissions.epa_fev_converter_reader import (
    FCA_845RE_CONVERTER,
    GM_6T40_CONVERTER,
    EpaFevConverterReader,
)
from gear_optimizer.transmissions.torque_converter import TorqueConverter
from gear_optimizer.vehicles.vehicle_definition import VehicleDefinition

LAYOUTS = {"gm_6t40": GM_6T40_CONVERTER, "fca_845re": FCA_845RE_CONVERTER}


class TorqueConverterCatalog:
    """Torque converter per vehicle, from the EPA's measured converters.

    The Malibu uses its own converter. The other vehicles use the measured
    converter named in the vehicle catalog as a stand-in. Where the EPA
    measured a vehicle's own stall K factor (the Camry), the stand-in curves
    are scaled to that value.
    """

    def __init__(self, data_paths: DataPaths) -> None:
        self._data_paths = data_paths
        self._loaded: dict[tuple[str, str], TorqueConverter] = {}

    def for_vehicle(self, definition: VehicleDefinition) -> TorqueConverter:
        key = (definition.torque_converter_kind, definition.torque_converter_file)
        if key not in self._loaded:
            if definition.torque_converter_kind not in LAYOUTS:
                raise DataValidationError(
                    f"{definition.vehicle_id}: unknown torque converter kind '{definition.torque_converter_kind}'"
                )
            reader = EpaFevConverterReader(LAYOUTS[definition.torque_converter_kind])
            self._loaded[key] = reader.read(self._data_paths.transmission_test(definition.torque_converter_file))
        converter = self._loaded[key]
        if definition.torque_converter_stall_k_factor is None:
            return converter
        return converter.scaled_to_stall_k_factor(
            definition.torque_converter_stall_k_factor,
            f"{converter.description}, scaled to the vehicle's own measured stall K factor "
            f"{definition.torque_converter_stall_k_factor:g}",
        )
