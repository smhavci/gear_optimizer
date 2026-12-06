"""Reads an EPA "ALPHA map package" zip file into an EngineMap."""

import io
import math
import zipfile
from pathlib import Path

import numpy as np
from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from gear_optimizer.engines.engine_map import EngineMap
from gear_optimizer.errors import DataNotFoundError, DataValidationError

FUEL_MAP_MEMBER_SUFFIX = "Fuel Map Data.xlsx"
FUEL_MAP_SHEET = "Fuel Map"
HEADER_SEARCH_ROWS = 12
SPEED_COLUMN = 0
TORQUE_COLUMN = 1
FUEL_RATE_COLUMN = 2


class EpaEngineMapReader:
    """Parses the `Fuel Map Data.xlsx` workbook found inside an EPA package.

    All packages share one layout: column A engine speed (RPM), column B torque
    (Nm), column C fuel rate (g/sec). The header is one or two rows tall. When a
    package has two fuel-rate blocks (cylinder deactivation inactive/active),
    column C is the "inactive" block, which is the one read here.
    """

    def read(self, package_path: Path) -> EngineMap:
        workbook_bytes, member_name = self._extract_workbook(package_path)
        workbook = load_workbook(io.BytesIO(workbook_bytes), read_only=True, data_only=True)
        try:
            if FUEL_MAP_SHEET not in workbook.sheetnames:
                raise DataNotFoundError(f"{package_path.name}: sheet '{FUEL_MAP_SHEET}' not found in {member_name}")
            rows = [tuple(row) for row in workbook[FUEL_MAP_SHEET].iter_rows(values_only=True)]
        finally:
            workbook.close()
        first_data_row = self._validate_header(rows, package_path.name)
        speed, torque, fuel_rate = self._read_points(rows[first_data_row:], first_data_row, package_path.name)
        engine_name = member_name.split("- ", 1)[-1].removesuffix(" - " + FUEL_MAP_MEMBER_SUFFIX)
        return EngineMap(
            name=engine_name,
            speed_rpm=np.asarray(speed, dtype=float),
            torque_nm=np.asarray(torque, dtype=float),
            fuel_rate_gps=np.asarray(fuel_rate, dtype=float),
        )

    @staticmethod
    def _extract_workbook(package_path: Path) -> tuple[bytes, str]:
        try:
            with zipfile.ZipFile(package_path) as package:
                members = [name for name in package.namelist() if name.endswith(FUEL_MAP_MEMBER_SUFFIX)]
                if len(members) != 1:
                    raise DataNotFoundError(
                        f"{package_path.name}: expected exactly one '*{FUEL_MAP_MEMBER_SUFFIX}', found {len(members)}"
                    )
                return package.read(members[0]), members[0]
        except zipfile.BadZipFile as error:
            raise DataValidationError(f"{package_path.name}: not a valid zip package") from error

    @staticmethod
    def _validate_header(rows: list[tuple], file_name: str) -> int:
        """Find the header, check names and units, return the index of the first data row."""
        for index, row in enumerate(rows[:HEADER_SEARCH_ROWS]):
            if isinstance(row[SPEED_COLUMN], str) and row[SPEED_COLUMN].strip().startswith("Speed"):
                header_text = [
                    " ".join(
                        str(candidate[column])
                        for candidate in rows[index : index + 2]
                        if len(candidate) > column and isinstance(candidate[column], str)
                    )
                    for column in (SPEED_COLUMN, TORQUE_COLUMN, FUEL_RATE_COLUMN)
                ]
                expected = (("Speed", "RPM"), ("Torque", "Nm"), ("Fuel Rate", "g/sec"))
                for text, (label, unit) in zip(header_text, expected):
                    if label not in text or unit not in text:
                        raise DataValidationError(
                            f"{file_name}: expected column '{label}' in '{unit}', header says '{text}'"
                        )
                return index + 2
        raise DataNotFoundError(f"{file_name}: could not find the 'Speed / Torque / Fuel Rate' header row")

    @staticmethod
    def _read_points(
        data_rows: list[tuple], first_row_index: int, file_name: str
    ) -> tuple[list[float], list[float], list[float]]:
        speed: list[float] = []
        torque: list[float] = []
        fuel_rate: list[float] = []
        for offset, row in enumerate(data_rows):
            cells = row[: FUEL_RATE_COLUMN + 1]
            if all(cell is None for cell in cells):
                continue
            if not all(isinstance(cell, (int, float)) and math.isfinite(cell) for cell in cells):
                raise DataValidationError(
                    f"{file_name}: row {first_row_index + offset + 1} is not a complete numeric "
                    f"(speed, torque, fuel rate) point: {cells}"
                )
            speed.append(float(cells[SPEED_COLUMN]))
            torque.append(float(cells[TORQUE_COLUMN]))
            fuel_rate.append(float(cells[FUEL_RATE_COLUMN]))
        return speed, torque, fuel_rate
