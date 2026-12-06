"""Reads an EPA dynamometer drive schedule text file into a DriveCycle."""

from pathlib import Path

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError
from gear_optimizer.units import METERS_PER_SECOND_PER_MPH

EXPECTED_HEADER_PARTS = ("Test Time, secs", "Target Speed, mph")
NEW_LAYOUT_HEADER = "Time (sec), Speed (mph)"


class EpaDriveCycleReader:
    """Parses the two-column drive schedule text files published by the EPA.

    Older `*col.txt` layout: line 1 is "<file name><TAB><cycle title>", line 2
    names the columns and their units. Layout of the files published in 2025:
    line 1 is the title, line 3 is "Time (sec), Speed (mph)". In both, every
    later line is "<second><TAB><speed in mph>".
    """

    def read(self, cycle_path: Path) -> DriveCycle:
        lines = cycle_path.read_text(encoding="ascii").splitlines()
        if len(lines) < 4:
            raise DataValidationError(f"{cycle_path.name}: file is too short to be a drive cycle")
        if lines[2].strip() == NEW_LAYOUT_HEADER:
            title, first_data_line = lines[0].strip(), 3
        else:
            title_parts = lines[0].split("\t", 1)
            title, first_data_line = (title_parts[1].strip() if len(title_parts) == 2 else ""), 2
            if not all(part in lines[1] for part in EXPECTED_HEADER_PARTS):
                raise DataValidationError(
                    f"{cycle_path.name}: expected columns {EXPECTED_HEADER_PARTS}, header says '{lines[1]}'"
                )
        if not title:
            raise DataValidationError(f"{cycle_path.name}: first line does not hold a cycle title")
        times: list[float] = []
        speeds_mph: list[float] = []
        for line_number, line in enumerate(lines[first_data_line:], start=first_data_line + 1):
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
            name=title,
            time_s=np.asarray(times, dtype=float),
            speed_mps=np.asarray(speeds_mph, dtype=float) * METERS_PER_SECOND_PER_MPH,
        )
