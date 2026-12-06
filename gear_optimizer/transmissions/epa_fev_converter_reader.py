"""Reads the torque converter characteristic from EPA packages measured by FEV."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from gear_optimizer.errors import DataNotFoundError
from gear_optimizer.transmissions.package_workbook import PackageWorkbook
from gear_optimizer.transmissions.torque_converter import TorqueConverter

HEADER_SPEED_RATIO = "Speed ratio"
HEADER_TURBINE_SPEED = "Tspd"
HEADER_TORQUE_RATIO = "Torque Ratio"
HEADER_K_FACTOR = "K Factor"


@dataclass(frozen=True)
class FevConverterLayout:
    """Where the converter table is and how its speed ratio is given.

    `turbine_reference_rpm` is set when the table lists the turbine speed for a
    fixed engine speed instead of the speed ratio itself.
    """

    description: str
    member_text: str
    sheet: str
    use_last_table: bool
    turbine_reference_rpm: float | None


# 6T40: every point of the table was measured (speed ratio 0 to 0.96, 93 degC).
GM_6T40_CONVERTER = FevConverterLayout(
    description="measured GM 6T40 torque converter (EPA test data package)",
    member_text="Torque Converter Test Results (FEV)",
    sheet="Torque_Converter_Matrix",
    use_last_table=False,
    turbine_reference_rpm=None,
)
# 845RE: the "Final Value" table. Speed ratios from 0.45 to 0.90 were measured;
# FEV extrapolated the lower ones, which could not be run on the test stand
# (EPA test report of the package, description of file 4h).
FCA_845RE_CONVERTER = FevConverterLayout(
    description="FCA 845RE (ZF 8HP45) torque converter, measured above speed ratio 0.45 and extrapolated below "
    "by FEV (EPA test data package)",
    member_text="Torque Converter Efficiency (FEV)",
    sheet="Torque Converter Matrix",
    use_last_table=True,
    turbine_reference_rpm=1000.0,
)


class EpaFevConverterReader:
    """Turns the converter table of a package into a `TorqueConverter`."""

    def __init__(self, layout: FevConverterLayout) -> None:
        self._layout = layout

    def read(self, package_path: Path) -> TorqueConverter:
        layout, where = self._layout, package_path.name
        rows = PackageWorkbook(package_path).rows(layout.member_text, layout.sheet)
        ratio_header = HEADER_SPEED_RATIO if layout.turbine_reference_rpm is None else HEADER_TURBINE_SPEED
        headers = []
        for row_index, row in enumerate(rows):
            names = [cell.strip() if isinstance(cell, str) else "" for cell in row]
            columns = [self._last_column(names, text) for text in (ratio_header, HEADER_TORQUE_RATIO, HEADER_K_FACTOR)]
            if all(column is not None for column in columns):
                headers.append((row_index, columns))
        if not headers:
            raise DataNotFoundError(f"{where}: torque converter table not found")
        row_index, (ratio_column, torque_ratio_column, k_column) = headers[-1 if layout.use_last_table else 0]
        points = []
        for row in rows[row_index + 1 :]:
            values = [row[column] if column < len(row) else None for column in (ratio_column, torque_ratio_column, k_column)]
            if not all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in values):
                break
            points.append([float(value) for value in values])
        if not points:
            raise DataNotFoundError(f"{where}: torque converter table holds no numeric rows")
        table = np.asarray(points)
        speed_ratio = table[:, 0] if layout.turbine_reference_rpm is None else table[:, 0] / layout.turbine_reference_rpm
        return TorqueConverter(layout.description, speed_ratio, table[:, 1], table[:, 2])

    @staticmethod
    def _last_column(names: list[str], text: str) -> int | None:
        matches = [index for index, name in enumerate(names) if name.startswith(text)]
        return matches[-1] if matches else None
