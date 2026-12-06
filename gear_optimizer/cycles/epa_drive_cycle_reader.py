"""Reads an EPA dynamometer drive schedule text file into a DriveCycle."""

from pathlib import Path

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError
from gear_optimizer.units import METERS_PER_SECOND_PER_MPH

EXPECTED_HEADER_PARTS = ("Test Time, secs", "Target Speed, mph")


class EpaDriveCycleReader:
    """Parses the two-column `*col.txt` files published by the EPA.

    Line 1 is "<file name><TAB><cycle title>", line 2 names the columns and
    their units, and every later line is "<second><TAB><speed in mph>".
    """

    def read(self, cycle_path: Path) -> DriveCycle:
        lines = cycle_path.read_text(encoding="ascii").splitlines()
        if len(lines) < 4:
            raise DataValidationError(f"{cycle_path.name}: file is too short to be a drive cycle")
        title_parts = lines[0].split("\t", 1)
        if len(title_parts) != 2 or not title_parts[1].strip():
            raise DataValidationError(f"{cycle_path.name}: first line does not hold a cycle title")
        if not all(part in lines[1] for part in EXPECTED_HEADER_PARTS):
            raise DataValidationError(
                f"{cycle_path.name}: expected columns {EXPECTED_HEADER_PARTS}, header says '{lines[1]}'"
            )
        times: list[float] = []
        speeds_mph: list[float] = []
        for line_number, line in enumerate(lines[2:], start=3):
            if not line.strip():
                continue
            fields = line.split("\t")
            if len(fields) != 2:
                raise DataValidationError(f"{cycle_path.name}: line {line_number} is not 'time<TAB>speed': '{line}'")
            try:
                times.append(float(fields[0]))
                speeds_mph.append(float(fields[1]))
            except ValueError as error:
                raise DataValidationError(f"{cycle_path.name}: line {line_number} is not numeric: '{line}'") from error
        return DriveCycle(
            name=title_parts[1].strip(),
            time_s=np.asarray(times, dtype=float),
            speed_mps=np.asarray(speeds_mph, dtype=float) * METERS_PER_SECOND_PER_MPH,
        )
