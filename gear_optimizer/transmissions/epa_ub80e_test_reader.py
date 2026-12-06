"""Reads the EPA test data package of the 2018 Toyota UB80E transmission.

Source: "2018 Toyota UB80E Transmission - Test Data Package", US EPA NVFEL,
described in SAE Technical Paper 2020-01-1286. The transmission was measured
with its differential, at 85-90 degC oil temperature and with the torque
converter locked.
"""

import io
import zipfile
from pathlib import Path

import numpy as np
from openpyxl import load_workbook

from gear_optimizer.errors import DataNotFoundError, DataValidationError
from gear_optimizer.transmissions.measured_torque_loss_driveline import MeasuredTorqueLossDriveline

EFFICIENCY_MEMBER_SUFFIX = "Efficiency Test Data.xlsx"
EFFICIENCY_SHEET = "Efficiency Modes"
IDLE_MEMBER_SUFFIX = "Idle Speed Test Data.xlsx"
IDLE_SHEET = "IdleTest"
COLUMN_INPUT_TORQUE = "HBM PX Input Torque"
COLUMN_OUTPUT_TORQUE = "HBM PX Output Torque"
COLUMN_OUTPUT_SPEED = "HBM PX Output Speed"
COLUMN_GEAR = "UB80E Command Gear"
HEADER_MARKER = "Engine Speed"
MINIMUM_POINTS_PER_GEAR = 10
STANDSTILL_OUTPUT_SPEED_RPM = 1.0


class EpaUb80eTestReader:
    """Turns the measured efficiency points into a per-gear torque loss model."""

    def read(
        self, package_path: Path, gear_ratios: tuple[float, ...], final_drive_ratio: float
    ) -> MeasuredTorqueLossDriveline:
        """`gear_ratios` and `final_drive_ratio` convert output-shaft torque to the input shaft.

        The loss of a point is input torque minus output torque divided by the
        total ratio. The ratio is used instead of the logged shaft speeds
        because those are rounded to whole rpm.
        """
        where = package_path.name
        points = self._table(package_path, EFFICIENCY_MEMBER_SUFFIX, EFFICIENCY_SHEET)
        gear = self._column(points, COLUMN_GEAR, where)
        input_torque = self._column(points, COLUMN_INPUT_TORQUE, where)
        output_torque = self._column(points, COLUMN_OUTPUT_TORQUE, where)
        fixed, proportional, rms = [], [], []
        for gear_number, ratio in enumerate(gear_ratios, start=1):
            selected = (gear == gear_number) & (input_torque > 0.0)
            if np.count_nonzero(selected) < MINIMUM_POINTS_PER_GEAR:
                raise DataValidationError(f"{where}: too few measured points for gear {gear_number}")
            torque_in = input_torque[selected]
            loss = torque_in - output_torque[selected] / (ratio * final_drive_ratio)
            slope, intercept = np.polyfit(torque_in, loss, 1)
            fixed.append(float(intercept))
            proportional.append(float(slope))
            rms.append(float(np.sqrt(np.mean((intercept + slope * torque_in - loss) ** 2))))
        return MeasuredTorqueLossDriveline(
            description="measured Toyota UB80E torque losses (EPA test data package)",
            fixed_loss_nm=np.asarray(fixed),
            proportional_loss=np.asarray(proportional),
            fit_rms_error_nm=np.asarray(rms),
            idle_in_drive_torque_nm=self._idle_in_drive_torque(package_path),
        )

    def _idle_in_drive_torque(self, package_path: Path) -> float:
        """Engine torque needed to idle at standstill with a gear engaged."""
        where = package_path.name
        rows = self._table(package_path, IDLE_MEMBER_SUFFIX, IDLE_SHEET)
        in_gear = (self._column(rows, COLUMN_GEAR, where) > 0) & (
            self._column(rows, COLUMN_OUTPUT_SPEED, where) <= STANDSTILL_OUTPUT_SPEED_RPM
        )
        if not np.any(in_gear):
            raise DataNotFoundError(f"{where}: no idle measurement with a gear engaged")
        return float(np.mean(self._column(rows, COLUMN_INPUT_TORQUE, where)[in_gear]))

    @staticmethod
    def _column(table: dict[str, np.ndarray], name: str, where: str) -> np.ndarray:
        if name not in table:
            raise DataNotFoundError(f"{where}: column '{name}' not found")
        return table[name]

    @staticmethod
    def _table(package_path: Path, member_suffix: str, sheet_name: str) -> dict[str, np.ndarray]:
        """Read one sheet into {column name: values}; rows with a non-numeric cell are rejected."""
        where = package_path.name
        try:
            with zipfile.ZipFile(package_path) as package:
                members = [name for name in package.namelist() if name.endswith(member_suffix)]
                if len(members) != 1:
                    raise DataNotFoundError(f"{where}: expected one '*{member_suffix}', found {len(members)}")
                content = package.read(members[0])
        except zipfile.BadZipFile as error:
            raise DataValidationError(f"{where}: not a valid zip package") from error
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            if sheet_name not in workbook.sheetnames:
                raise DataNotFoundError(f"{where}: sheet '{sheet_name}' not found")
            rows = [tuple(row) for row in workbook[sheet_name].iter_rows(values_only=True)]
        finally:
            workbook.close()
        for index, row in enumerate(rows):
            names = [" ".join(cell.split()) if isinstance(cell, str) else None for cell in row]
            if HEADER_MARKER not in names:
                continue
            columns = [position for position, name in enumerate(names) if name]
            data = [
                data_row
                for data_row in rows[index + 2 :]
                if any(data_row[position] is not None for position in columns if position < len(data_row))
            ]
            table: dict[str, np.ndarray] = {}
            for position in columns:
                values = [data_row[position] if position < len(data_row) else None for data_row in data]
                if not all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in values):
                    raise DataValidationError(f"{where}: column '{names[position]}' holds a non-numeric cell")
                table[str(names[position])] = np.asarray(values, dtype=float)
            return table
        raise DataNotFoundError(f"{where}: header row not found in sheet '{sheet_name}'")
