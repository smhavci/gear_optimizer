"""Reads the EPA test data package of the 2018 Toyota UB80E transmission.

Source: "2018 Toyota UB80E Transmission - Test Data Package", US EPA NVFEL,
described in SAE Technical Paper 2020-01-1286. The transmission was measured
with its differential, at 85-90 degC oil temperature and with the torque
converter locked.
"""

from pathlib import Path

import numpy as np

from gear_optimizer.errors import DataNotFoundError, DataValidationError
from gear_optimizer.transmissions.measured_torque_loss_driveline import MeasuredTorqueLossDriveline
from gear_optimizer.transmissions.package_workbook import PackageWorkbook
from gear_optimizer.transmissions.torque_loss_fit import GearLossPoints, TorqueLossFit

EFFICIENCY_MEMBER_SUFFIX = "Efficiency Test Data.xlsx"
EFFICIENCY_SHEET = "Efficiency Modes"
IDLE_MEMBER_SUFFIX = "Idle Speed Test Data.xlsx"
IDLE_SHEET = "IdleTest"
COLUMN_ENGINE_SPEED = "Engine Speed"
COLUMN_INPUT_TORQUE = "HBM PX Input Torque"
COLUMN_OUTPUT_TORQUE = "HBM PX Output Torque"
COLUMN_OUTPUT_SPEED = "HBM PX Output Speed"
COLUMN_GEAR = "UB80E Command Gear"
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
        workbook = PackageWorkbook(package_path)
        points = self._table(workbook.rows(EFFICIENCY_MEMBER_SUFFIX, EFFICIENCY_SHEET), where)
        gear = self._column(points, COLUMN_GEAR, where)
        input_torque = self._column(points, COLUMN_INPUT_TORQUE, where)
        output_torque = self._column(points, COLUMN_OUTPUT_TORQUE, where)
        engine_speed = self._column(points, COLUMN_ENGINE_SPEED, where)
        points_by_gear = []
        for gear_number, ratio in enumerate(gear_ratios, start=1):
            selected = (gear == gear_number) & (input_torque > 0.0)
            points_by_gear.append(
                GearLossPoints(
                    input_speed_rpm=engine_speed[selected],
                    input_torque_nm=input_torque[selected],
                    loss_nm=input_torque[selected] - output_torque[selected] / (ratio * final_drive_ratio),
                )
            )
        coefficients = TorqueLossFit().fit(points_by_gear, where)
        idle = self._table(workbook.rows(IDLE_MEMBER_SUFFIX, IDLE_SHEET), where)
        in_gear = (self._column(idle, COLUMN_GEAR, where) > 0) & (
            self._column(idle, COLUMN_OUTPUT_SPEED, where) <= STANDSTILL_OUTPUT_SPEED_RPM
        )
        if not np.any(in_gear):
            raise DataNotFoundError(f"{where}: no idle measurement with a gear engaged")
        return MeasuredTorqueLossDriveline(
            description="measured Toyota UB80E torque losses (EPA test data package)",
            fixed_loss_nm=coefficients.fixed_loss_nm,
            loss_per_torque=coefficients.loss_per_torque,
            loss_nm_per_rpm=coefficients.loss_nm_per_rpm,
            fit_rms_error_nm=coefficients.fit_rms_error_nm,
            measured_standstill_torque_nm=float(np.mean(self._column(idle, COLUMN_INPUT_TORQUE, where)[in_gear])),
        )

    @staticmethod
    def _column(table: dict[str, np.ndarray], name: str, where: str) -> np.ndarray:
        if name not in table:
            raise DataNotFoundError(f"{where}: column '{name}' not found")
        return table[name]

    @staticmethod
    def _table(rows: list[tuple], where: str) -> dict[str, np.ndarray]:
        """Turn sheet rows into {column name: values}; a non-numeric data cell is rejected."""
        for index, row in enumerate(rows):
            names = [" ".join(cell.split()) if isinstance(cell, str) else None for cell in row]
            if COLUMN_ENGINE_SPEED not in names:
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
        raise DataNotFoundError(f"{where}: header row with '{COLUMN_ENGINE_SPEED}' not found")
