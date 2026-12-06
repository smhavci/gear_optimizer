"""Loads and validates `data/curated/recorded_tests.json`."""

import json
from pathlib import Path

from gear_optimizer.errors import DataValidationError
from gear_optimizer.validation.recorded_test_definition import RecordedTestDefinition, RecordedTestPhase


class RecordedTestCatalog:
    """The recorded EPA benchmark tests used to check the model."""

    def __init__(self, definitions: tuple[RecordedTestDefinition, ...]) -> None:
        self._definitions = definitions

    @classmethod
    def load(cls, catalog_path: Path) -> "RecordedTestCatalog":
        try:
            content = json.loads(catalog_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise DataValidationError(f"{catalog_path.name}: not valid JSON ({error})") from error
        entries = content.get("recorded_tests") if isinstance(content, dict) else None
        if not isinstance(entries, list) or not entries:
            raise DataValidationError(f"{catalog_path.name}: expected a non-empty 'recorded_tests' list")
        return cls(tuple(cls._to_definition(entry, catalog_path.name) for entry in entries))

    @property
    def definitions(self) -> tuple[RecordedTestDefinition, ...]:
        return self._definitions

    @classmethod
    def _to_definition(cls, entry: object, file_name: str) -> RecordedTestDefinition:
        if not isinstance(entry, dict):
            raise DataValidationError(f"{file_name}: every recorded test must be a JSON object")
        where = f"{file_name}: test '{entry.get('test_id', '?')}'"
        phase_entries = entry.get("phases")
        if not isinstance(phase_entries, list) or not phase_entries:
            raise DataValidationError(f"{where}: 'phases' must be a non-empty list")
        phases = tuple(cls._to_phase(phase, where) for phase in phase_entries)
        weight = cls._number(entry, "equivalent_test_weight_lb", where)
        if weight <= 0.0:
            raise DataValidationError(f"{where}: 'equivalent_test_weight_lb' must be positive")
        return RecordedTestDefinition(
            test_id=cls._text(entry, "test_id", where),
            vehicle_id=cls._text(entry, "vehicle_id", where),
            recording_file=cls._text(entry, "recording_file", where),
            equivalent_test_weight_lb=weight,
            target_coef_a_lbf=cls._number(entry, "target_coef_a_lbf", where),
            target_coef_b_lbf_per_mph=cls._number(entry, "target_coef_b_lbf_per_mph", where),
            target_coef_c_lbf_per_mph2=cls._number(entry, "target_coef_c_lbf_per_mph2", where),
            phases=phases,
            source=cls._text(entry, "source", where),
        )

    @classmethod
    def _to_phase(cls, entry: object, where: str) -> RecordedTestPhase:
        if not isinstance(entry, dict):
            raise DataValidationError(f"{where}: every phase must be a JSON object")
        start_s, end_s = cls._number(entry, "start_s", where), cls._number(entry, "end_s", where)
        fuel_economy = cls._number(entry, "bag_fuel_economy_mpg", where)
        if not (start_s.is_integer() and end_s.is_integer() and 0 <= start_s < end_s):
            raise DataValidationError(f"{where}: phase times must be whole seconds with start before end")
        if fuel_economy <= 0.0:
            raise DataValidationError(f"{where}: 'bag_fuel_economy_mpg' must be positive")
        return RecordedTestPhase(
            name=cls._text(entry, "name", where),
            start_s=int(start_s),
            end_s=int(end_s),
            bag_fuel_economy_mpg=fuel_economy,
        )

    @staticmethod
    def _text(entry: dict, key: str, where: str) -> str:
        value = entry.get(key)
        if not isinstance(value, str) or not value.strip():
            raise DataValidationError(f"{where}: '{key}' must be a non-empty text")
        return value.strip()

    @staticmethod
    def _number(entry: dict, key: str, where: str) -> float:
        value = entry.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise DataValidationError(f"{where}: '{key}' must be a number")
        return float(value)
