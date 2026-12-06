"""Reads an EPA "test car list" file (csv or xlsx) into EpaTestRecord objects."""

import csv
from pathlib import Path

from openpyxl import load_workbook

from gear_optimizer.errors import DataNotFoundError, DataValidationError
from gear_optimizer.vehicles.epa_test_record import EpaTestRecord

COLUMN_MODEL_YEAR = "Model Year"
COLUMN_MAKE = "Represented Test Veh Make"
COLUMN_MODEL = "Represented Test Veh Model"
COLUMN_DISPLACEMENT = "Test Veh Displacement (L)"
COLUMN_HORSEPOWER = "Rated Horsepower"
COLUMN_TRANSMISSION = "Tested Transmission Type Code"
COLUMN_GEARS = "# of Gears"
COLUMN_DRIVE = "Drive System Code"
COLUMN_TEST_WEIGHT = "Equivalent Test Weight (lbs.)"
COLUMN_AXLE_RATIO = "Axle Ratio"
COLUMN_NV_RATIO = "N/V Ratio"
COLUMN_TEST_NUMBER = "Test Number"
COLUMN_TEST_CATEGORY = "Test Category"
COLUMN_FUEL = "Test Fuel Type Description"
COLUMN_FUEL_ECONOMY = "RND_ADJ_FE"
COLUMN_FUEL_ECONOMY_UNIT = "FE_UNIT"
COLUMNS_BAG_FUEL_ECONOMY = ("FE Bag 1", "FE Bag 2", "FE Bag 3")
COLUMN_COEF_A = "Target Coef A (lbf)"
COLUMN_COEF_B = "Target Coef B (lbf/mph)"
COLUMN_COEF_C = "Target Coef C (lbf/mph**2)"

REQUIRED_COLUMNS = (
    COLUMN_MODEL_YEAR, COLUMN_MAKE, COLUMN_MODEL, COLUMN_DISPLACEMENT, COLUMN_HORSEPOWER,
    COLUMN_TRANSMISSION, COLUMN_GEARS, COLUMN_DRIVE, COLUMN_TEST_WEIGHT, COLUMN_AXLE_RATIO,
    COLUMN_NV_RATIO, COLUMN_TEST_NUMBER, COLUMN_TEST_CATEGORY, COLUMN_FUEL, COLUMN_FUEL_ECONOMY,
    COLUMN_FUEL_ECONOMY_UNIT, COLUMN_COEF_A, COLUMN_COEF_B, COLUMN_COEF_C,
    *COLUMNS_BAG_FUEL_ECONOMY,
)
MILES_PER_GALLON_UNIT = "MPG"


class EpaTestCarListReader:
    """Parses EPA test car list files, keeping only the rows of one make.

    Filtering by make at read time keeps strict validation away from the
    thousands of unrelated rows in each file.
    """

    def read_make(self, list_path: Path, make: str) -> list[EpaTestRecord]:
        rows = self._read_rows(list_path)
        if not rows:
            raise DataValidationError(f"{list_path.name}: file is empty")
        header = [str(name).strip() if name is not None else "" for name in rows[0]]
        missing = [name for name in REQUIRED_COLUMNS if name not in header]
        if missing:
            raise DataNotFoundError(f"{list_path.name}: missing columns {missing}")
        position = {name: header.index(name) for name in REQUIRED_COLUMNS}
        wanted_make = make.strip().casefold()
        records: list[EpaTestRecord] = []
        for row_number, row in enumerate(rows[1:], start=2):
            if len(row) <= position[COLUMN_MAKE]:
                continue
            if self._text(row[position[COLUMN_MAKE]]).casefold() != wanted_make:
                continue
            records.append(self._to_record(row, position, f"{list_path.name} row {row_number}"))
        if not records:
            raise DataNotFoundError(f"{list_path.name}: no rows for make '{make}'")
        return records

    @staticmethod
    def _read_rows(list_path: Path) -> list[tuple]:
        suffix = list_path.suffix.lower()
        if suffix == ".csv":
            with list_path.open(newline="", encoding="latin-1") as handle:
                return [tuple(row) for row in csv.reader(handle)]
        if suffix == ".xlsx":
            workbook = load_workbook(list_path, read_only=True, data_only=True)
            try:
                return [tuple(row) for row in workbook.worksheets[0].iter_rows(values_only=True)]
            finally:
                workbook.close()
        raise DataValidationError(f"{list_path.name}: unsupported file type '{suffix}'")

    def _to_record(self, row: tuple, position: dict[str, int], where: str) -> EpaTestRecord:
        def cell(column: str) -> object:
            index = position[column]
            return row[index] if index < len(row) else None

        fuel_economy = self._optional_number(cell(COLUMN_FUEL_ECONOMY), COLUMN_FUEL_ECONOMY, where)
        unit = self._text(cell(COLUMN_FUEL_ECONOMY_UNIT))
        if fuel_economy is not None and unit != MILES_PER_GALLON_UNIT:
            # Other units (e.g. MPGe for electric tests) are not comparable; treat as not available.
            fuel_economy = None
        return EpaTestRecord(
            model_year=int(self._number(cell(COLUMN_MODEL_YEAR), COLUMN_MODEL_YEAR, where)),
            make=self._text(cell(COLUMN_MAKE)),
            model=self._text(cell(COLUMN_MODEL)),
            displacement_l=self._number(cell(COLUMN_DISPLACEMENT), COLUMN_DISPLACEMENT, where),
            rated_horsepower=self._number(cell(COLUMN_HORSEPOWER), COLUMN_HORSEPOWER, where),
            transmission_code=self._text(cell(COLUMN_TRANSMISSION)),
            gear_count=int(self._number(cell(COLUMN_GEARS), COLUMN_GEARS, where)),
            drive_code=self._text(cell(COLUMN_DRIVE)),
            equivalent_test_weight_lb=self._number(cell(COLUMN_TEST_WEIGHT), COLUMN_TEST_WEIGHT, where),
            axle_ratio=self._number(cell(COLUMN_AXLE_RATIO), COLUMN_AXLE_RATIO, where),
            nv_ratio=self._number(cell(COLUMN_NV_RATIO), COLUMN_NV_RATIO, where),
            test_number=self._required_text(cell(COLUMN_TEST_NUMBER), COLUMN_TEST_NUMBER, where),
            test_category=self._text(cell(COLUMN_TEST_CATEGORY)),
            fuel_description=self._text(cell(COLUMN_FUEL)),
            fuel_economy_mpg=fuel_economy,
            bag_fuel_economy_mpg=(
                self._optional_number(cell(COLUMNS_BAG_FUEL_ECONOMY[0]), COLUMNS_BAG_FUEL_ECONOMY[0], where),
                self._optional_number(cell(COLUMNS_BAG_FUEL_ECONOMY[1]), COLUMNS_BAG_FUEL_ECONOMY[1], where),
                self._optional_number(cell(COLUMNS_BAG_FUEL_ECONOMY[2]), COLUMNS_BAG_FUEL_ECONOMY[2], where),
            ),
            target_coef_a_lbf=self._optional_number(cell(COLUMN_COEF_A), COLUMN_COEF_A, where),
            target_coef_b_lbf_per_mph=self._optional_number(cell(COLUMN_COEF_B), COLUMN_COEF_B, where),
            target_coef_c_lbf_per_mph2=self._optional_number(cell(COLUMN_COEF_C), COLUMN_COEF_C, where),
        )

    @staticmethod
    def _text(value: object) -> str:
        return "" if value is None else str(value).strip()

    @classmethod
    def _required_text(cls, value: object, column: str, where: str) -> str:
        text = cls._text(value)
        if not text:
            raise DataValidationError(f"{where}: column '{column}' is empty")
        return text

    @classmethod
    def _optional_number(cls, value: object, column: str, where: str) -> float | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return cls._number(value, column, where)

    @staticmethod
    def _number(value: object, column: str, where: str) -> float:
        if isinstance(value, bool):
            raise DataValidationError(f"{where}: column '{column}' holds a boolean, expected a number")
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str) and value.strip():
            try:
                return float(value)
            except ValueError as error:
                raise DataValidationError(f"{where}: column '{column}' is not a number: '{value}'") from error
        raise DataValidationError(f"{where}: column '{column}' is empty")
