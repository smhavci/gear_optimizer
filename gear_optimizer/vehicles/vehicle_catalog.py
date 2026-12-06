"""Loads and validates `data/curated/vehicles.json`."""

import json
from pathlib import Path

from gear_optimizer.errors import DataNotFoundError, DataValidationError
from gear_optimizer.vehicles.vehicle_definition import (
    FittedShiftSchedule,
    MeasuredElectricalLoad,
    MeasuredFuelCut,
    VehicleDefinition,
)

ASPIRATIONS = ("naturally_aspirated", "turbocharged")
FUELS = ("gasoline", "diesel")
TRANSMISSION_TEST_KINDS = ("toyota_ub80e", "gm_6t40", "fca_845re", "none")
TORQUE_CONVERTER_KINDS = ("gm_6t40", "fca_845re")
SOURCE_STATUSES = ("manufacturer_document", "epa_publication", "secondary_sources")


class VehicleCatalog:
    """The fixed set of vehicles studied in this project."""

    def __init__(self, definitions: tuple[VehicleDefinition, ...]) -> None:
        identifiers = [definition.vehicle_id for definition in definitions]
        duplicates = sorted({name for name in identifiers if identifiers.count(name) > 1})
        if duplicates:
            raise DataValidationError(f"Vehicle catalog has duplicate ids: {duplicates}")
        self._definitions = definitions

    @classmethod
    def load(cls, catalog_path: Path) -> "VehicleCatalog":
        try:
            content = json.loads(catalog_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise DataValidationError(f"{catalog_path.name}: not valid JSON ({error})") from error
        entries = content.get("vehicles") if isinstance(content, dict) else None
        if not isinstance(entries, list) or not entries:
            raise DataValidationError(f"{catalog_path.name}: expected a non-empty 'vehicles' list")
        return cls(tuple(cls._to_definition(entry, catalog_path.name) for entry in entries))

    @property
    def definitions(self) -> tuple[VehicleDefinition, ...]:
        return self._definitions

    def get(self, vehicle_id: str) -> VehicleDefinition:
        for definition in self._definitions:
            if definition.vehicle_id == vehicle_id:
                return definition
        raise DataNotFoundError(f"Unknown vehicle id '{vehicle_id}'")

    @classmethod
    def _to_definition(cls, entry: object, file_name: str) -> VehicleDefinition:
        if not isinstance(entry, dict):
            raise DataValidationError(f"{file_name}: every vehicle must be a JSON object")
        where = f"{file_name}: vehicle '{entry.get('vehicle_id', '?')}'"
        gear_ratios = cls._number_list(entry, "gear_ratios", where)
        if len(gear_ratios) < 2 or any(ratio <= 0.0 for ratio in gear_ratios):
            raise DataValidationError(f"{where}: 'gear_ratios' needs at least two positive values")
        if list(gear_ratios) != sorted(gear_ratios, reverse=True):
            raise DataValidationError(f"{where}: 'gear_ratios' must run from first gear down to top gear")
        is_own = cls._flag(entry, "transmission_test_is_own", where)
        return VehicleDefinition(
            transmission_test_kind=cls._choice(entry, "transmission_test_kind", TRANSMISSION_TEST_KINDS, where),
            transmission_test_file=(
                cls._text(entry, "transmission_test_file", where) if "transmission_test_file" in entry else None
            ),
            transmission_test_is_own=is_own,
            torque_converter_kind=cls._choice(entry, "torque_converter_kind", TORQUE_CONVERTER_KINDS, where),
            torque_converter_file=cls._text(entry, "torque_converter_file", where),
            torque_converter_is_own=cls._flag(entry, "torque_converter_is_own", where),
            torque_converter_stall_k_factor=(
                cls._number(entry, "torque_converter_stall_k_factor", where)
                if "torque_converter_stall_k_factor" in entry
                else None
            ),
            transmission_final_drive_ratio=(
                cls._number(entry, "transmission_final_drive_ratio", where)
                if "transmission_final_drive_ratio" in entry
                else None
            ),
            measured_electrical_load=cls._electrical_load(entry, where),
            fuel_cut=cls._fuel_cut(entry, where),
            factory_like_schedule=cls._shift_schedule(entry, where),
            vehicle_id=cls._text(entry, "vehicle_id", where),
            display_name=cls._text(entry, "display_name", where),
            model_year=cls._integer(entry, "model_year", where),
            make=cls._text(entry, "make", where),
            model_names=cls._text_list(entry, "model_names", where),
            displacement_l=cls._number(entry, "displacement_l", where),
            rated_horsepower=cls._number_list(entry, "rated_horsepower", where),
            transmission_codes=cls._text_list(entry, "transmission_codes", where),
            gear_ratios=gear_ratios,
            aspiration=cls._choice(entry, "aspiration", ASPIRATIONS, where),
            fuel=cls._choice(entry, "fuel", FUELS, where),
            test_fuel_description=cls._text(entry, "test_fuel_description", where),
            engine_map_file=cls._text(entry, "engine_map_file", where),
            test_car_list_file=cls._text(entry, "test_car_list_file", where),
            gear_ratio_source=cls._text(entry, "gear_ratio_source", where),
            gear_ratio_source_status=cls._choice(entry, "gear_ratio_source_status", SOURCE_STATUSES, where),
        )

    @classmethod
    def _electrical_load(cls, entry: dict, where: str) -> MeasuredElectricalLoad | None:
        if "measured_electrical_load" not in entry:
            return None
        load = entry["measured_electrical_load"]
        if not isinstance(load, dict):
            raise DataValidationError(f"{where}: 'measured_electrical_load' must be a JSON object")
        inner = f"{where} measured_electrical_load"
        power = cls._number(load, "power_w", inner)
        efficiency = cls._number(load, "alternator_efficiency", inner)
        extra = cls._number(load, "extra_mechanical_power_w", inner)
        if power < 0.0 or extra < 0.0 or not 0.0 < efficiency <= 1.0:
            raise DataValidationError(f"{inner}: powers must not be negative and efficiency must be in (0, 1]")
        return MeasuredElectricalLoad(
            power_w=power,
            alternator_efficiency=efficiency,
            extra_mechanical_power_w=extra,
            is_own=cls._flag(load, "is_own", inner),
            source=cls._text(load, "source", inner),
        )

    @classmethod
    def _fuel_cut(cls, entry: dict, where: str) -> MeasuredFuelCut:
        cut = entry.get("fuel_cut")
        if not isinstance(cut, dict):
            raise DataValidationError(f"{where}: 'fuel_cut' must be a JSON object")
        inner = f"{where} fuel_cut"
        speed = cls._number(cut, "minimum_speed_kmh", inner)
        if speed < 0.0:
            raise DataValidationError(f"{inner}: 'minimum_speed_kmh' must not be negative")
        return MeasuredFuelCut(
            minimum_speed_kmh=speed,
            is_own=cls._flag(cut, "is_own", inner),
            source=cls._text(cut, "source", inner),
        )

    @classmethod
    def _shift_schedule(cls, entry: dict, where: str) -> FittedShiftSchedule:
        schedule = entry.get("factory_like_schedule")
        if not isinstance(schedule, dict):
            raise DataValidationError(f"{where}: 'factory_like_schedule' must be a JSON object")
        inner = f"{where} factory_like_schedule"
        return FittedShiftSchedule(
            upshift_minimum_rpm=cls._number(schedule, "upshift_minimum_rpm", inner),
            downshift_minimum_rpm=cls._number(schedule, "downshift_minimum_rpm", inner),
            upshift_load_share=cls._number(schedule, "upshift_load_share", inner),
            downshift_load_share=cls._number(schedule, "downshift_load_share", inner),
            is_own=cls._flag(schedule, "is_own", inner),
            source=cls._text(schedule, "source", inner),
        )

    @staticmethod
    def _text(entry: dict, key: str, where: str) -> str:
        value = entry.get(key)
        if not isinstance(value, str) or not value.strip():
            raise DataValidationError(f"{where}: '{key}' must be a non-empty text")
        return value.strip()

    @classmethod
    def _choice(cls, entry: dict, key: str, allowed: tuple[str, ...], where: str) -> str:
        value = cls._text(entry, key, where)
        if value not in allowed:
            raise DataValidationError(f"{where}: '{key}' must be one of {allowed}, got '{value}'")
        return value

    @staticmethod
    def _flag(entry: dict, key: str, where: str) -> bool:
        value = entry.get(key)
        if not isinstance(value, bool):
            raise DataValidationError(f"{where}: '{key}' must be true or false")
        return value

    @staticmethod
    def _number(entry: dict, key: str, where: str) -> float:
        value = entry.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise DataValidationError(f"{where}: '{key}' must be a number")
        return float(value)

    @staticmethod
    def _integer(entry: dict, key: str, where: str) -> int:
        value = entry.get(key)
        if isinstance(value, bool) or not isinstance(value, int):
            raise DataValidationError(f"{where}: '{key}' must be a whole number")
        return value

    @classmethod
    def _text_list(cls, entry: dict, key: str, where: str) -> tuple[str, ...]:
        value = entry.get(key)
        if not isinstance(value, list) or not value or not all(isinstance(item, str) and item.strip() for item in value):
            raise DataValidationError(f"{where}: '{key}' must be a non-empty list of texts")
        return tuple(item.strip() for item in value)

    @classmethod
    def _number_list(cls, entry: dict, key: str, where: str) -> tuple[float, ...]:
        value = entry.get(key)
        if (
            not isinstance(value, list)
            or not value
            or not all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in value)
        ):
            raise DataValidationError(f"{where}: '{key}' must be a non-empty list of numbers")
        return tuple(float(item) for item in value)
