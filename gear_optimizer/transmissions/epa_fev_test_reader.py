"""Reads EPA transmission test data packages measured by FEV.

Two packages share this layout:
- "2013 GM 6T40 Transmission Mapping - Test Data Package": the six-speed
  front-wheel-drive transmission of the 2013 Chevrolet Malibu, measured with
  its differential.
- "2014 FCA HFE 845RE Transmission Mapping - Test Data Package": an eight-speed
  rear-wheel-drive transmission (ZF 8HP45 design), measured without a
  differential and without a usable torque converter stall point.
The tables at the warmest tested oil temperature are used, matching a
warmed-up vehicle.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from gear_optimizer.errors import DataNotFoundError, DataValidationError
from gear_optimizer.transmissions.measured_torque_loss_driveline import MeasuredTorqueLossDriveline
from gear_optimizer.transmissions.package_workbook import PackageWorkbook
from gear_optimizer.transmissions.torque_loss_fit import GearLossPoints, TorqueLossFit

EFFICIENCY_SHEET = "Test Results Overview"
GEAR_TITLES = ("1st Gear", "2nd Gear", "3rd Gear", "4th Gear", "5th Gear", "6th Gear", "7th Gear", "8th Gear")
TEMPERATURE_OFFSET_FROM_TITLE = 6
SPEED_RATIO_HEADER = "Speed ratio"
K_FACTOR_HEADER = "K Factor"


@dataclass(frozen=True)
class FevPackageLayout:
    """What differs between the FEV-measured packages."""

    description: str
    gear_count: int
    efficiency_member_suffix: str
    warm_oil_temperature_c: int
    converter_member_suffix: str | None
    converter_sheet: str | None
    separate_differential_efficiency: float


GM_6T40_LAYOUT = FevPackageLayout(
    description="measured GM 6T40 torque losses (EPA test data package)",
    gear_count=6,
    efficiency_member_suffix="Loaded Efficiency Results (FEV) - Test Data Set.xlsx",
    warm_oil_temperature_c=93,
    converter_member_suffix="Torque Converter Test Results (FEV) - Test Data Set.xlsx",
    converter_sheet="Torque_Converter_Matrix",
    separate_differential_efficiency=1.0,
)
# The 845RE was measured without a differential. The EPA accounts for it with a
# constant 1.5 % efficiency loss (SAE 2020-01-1286, section "Comparing the UB80E
# to Another Eight-Speed Transmission"); the same value is used here.
FCA_845RE_LAYOUT = FevPackageLayout(
    description="measured FCA 845RE (ZF 8HP45) torque losses plus 1.5 % differential loss (EPA test data package)",
    gear_count=8,
    efficiency_member_suffix="Loaded Efficiency (FEV) - Test Data Set.xlsx",
    warm_oil_temperature_c=100,
    converter_member_suffix=None,
    converter_sheet=None,
    separate_differential_efficiency=0.985,
)


class EpaFevTestReader:
    """Turns the per-gear efficiency tables into a torque loss model."""

    def __init__(self, layout: FevPackageLayout) -> None:
        self._layout = layout

    def read(self, package_path: Path) -> MeasuredTorqueLossDriveline:
        where = package_path.name
        layout = self._layout
        workbook = PackageWorkbook(package_path)
        rows = workbook.rows(layout.efficiency_member_suffix, EFFICIENCY_SHEET)
        points_by_gear = [
            self._gear_points(rows, title, layout.warm_oil_temperature_c, where)
            for title in GEAR_TITLES[: layout.gear_count]
        ]
        coefficients = TorqueLossFit().fit(points_by_gear, where)
        stall_k_factor = None
        if layout.converter_member_suffix is not None and layout.converter_sheet is not None:
            stall_k_factor = self._stall_k_factor(
                workbook.rows(layout.converter_member_suffix, layout.converter_sheet), where
            )
        return MeasuredTorqueLossDriveline(
            description=layout.description,
            fixed_loss_nm=coefficients.fixed_loss_nm,
            loss_per_torque=coefficients.loss_per_torque,
            loss_nm_per_rpm=coefficients.loss_nm_per_rpm,
            fit_rms_error_nm=coefficients.fit_rms_error_nm,
            stall_k_factor_rpm_per_sqrt_nm=stall_k_factor,
            separate_differential_efficiency=layout.separate_differential_efficiency,
        )

    @staticmethod
    def _gear_points(rows: list[tuple], gear_title: str, warm_temperature_c: int, where: str) -> GearLossPoints:
        """Find the warm-oil efficiency table of one gear and convert it to loss points.

        Layout: a title cell "<n> Gear" with the oil temperature six cells to
        its right; below it a row of input torques ("loads"), then one row per
        input speed with the efficiency in percent under each load.
        """
        for row_index, row in enumerate(rows):
            for column, cell in enumerate(row):
                is_title = isinstance(cell, str) and cell.strip() == gear_title
                temperature_column = column + TEMPERATURE_OFFSET_FROM_TITLE
                if not is_title or temperature_column >= len(row) or row[temperature_column] != warm_temperature_c:
                    continue
                speeds, torques, losses = [], [], []
                loads: tuple | None = None
                for table_row in rows[row_index + 1 :]:
                    speed_cell = table_row[column] if column < len(table_row) else None
                    first_value = table_row[column + 1] if column + 1 < len(table_row) else None
                    if loads is None:
                        if speed_cell is None and isinstance(first_value, (int, float)):
                            loads = table_row
                        continue
                    if not isinstance(speed_cell, (int, float)):
                        break
                    for value_column in range(column + 1, len(table_row)):
                        load = loads[value_column] if value_column < len(loads) else None
                        efficiency = table_row[value_column]
                        if load is None:
                            break
                        if isinstance(load, (int, float)) and isinstance(efficiency, (int, float)):
                            speeds.append(float(speed_cell))
                            torques.append(float(load))
                            losses.append(float(load) * (1.0 - float(efficiency) / 100.0))
                        elif isinstance(load, str) and "avg" in load:
                            break
                if not losses:
                    raise DataValidationError(f"{where}: efficiency table of '{gear_title}' is empty")
                return GearLossPoints(np.asarray(speeds), np.asarray(torques), np.asarray(losses))
        raise DataNotFoundError(f"{where}: {warm_temperature_c} degC efficiency table of '{gear_title}' not found")

    @staticmethod
    def _stall_k_factor(rows: list[tuple], where: str) -> float:
        """K factor (rpm per square root of Nm) of the torque converter at zero speed ratio."""
        for row_index, row in enumerate(rows):
            names = [cell.strip() if isinstance(cell, str) else None for cell in row]
            if SPEED_RATIO_HEADER not in names:
                continue
            k_columns = [index for index, name in enumerate(names) if name and name.startswith(K_FACTOR_HEADER)]
            ratio_column = names.index(SPEED_RATIO_HEADER)
            if not k_columns:
                break
            for data_row in rows[row_index + 1 :]:
                if data_row[ratio_column] == 0 and isinstance(data_row[k_columns[0]], (int, float)):
                    return float(data_row[k_columns[0]])
            break
        raise DataNotFoundError(f"{where}: stall K factor not found in the torque converter table")
