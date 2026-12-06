"""Reads a recorded test extracted by `scripts/extract_reference_drive.py`."""

import csv
from pathlib import Path

import numpy as np

from gear_optimizer.errors import DataNotFoundError, DataValidationError
from gear_optimizer.units import KMH_PER_METER_PER_SECOND
from gear_optimizer.validation.recorded_drive import SAMPLES_PER_SECOND, RecordedDrive

COLUMN_TIME = "Elapsed Time [sec]"
COLUMN_SPEED = "Dyno Roll Speed [km/hr]"
COLUMN_ENGINE_SPEED = "Engine Speed [rpm]"
COLUMN_GEAR = "Command Trans Gear [---]"
COLUMN_DIRECT_FUEL = "GDI Inj Fuel Flow [g/s]"
COLUMN_PORT_FUEL = "PFI Inj Fuel Flow [g/s]"
COLUMN_ALTERNATOR = "Alt Power [W]"
ROLLER_NOISE_LIMIT_KMH = 1.0


class RecordedDriveReader:
    """Maps the named columns of the CSV file to a `RecordedDrive`.

    The unit is part of every column name, so a file with other units is
    rejected instead of being misread. Fuel flow is the sum of the direct and
    port injector flows, the engine controller's own estimate.
    """

    def read(self, recording_path: Path) -> RecordedDrive:
        where = recording_path.name
        try:
            with recording_path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.reader(handle))
        except OSError as error:
            raise DataNotFoundError(f"{where}: could not be read ({error})") from error
        if len(rows) < 2:
            raise DataValidationError(f"{where}: no data rows")
        header = rows[0]
        try:
            data = np.asarray(rows[1:], dtype=float)
        except ValueError as error:
            raise DataValidationError(f"{where}: holds a non-numeric value ({error})") from error
        if data.ndim != 2 or data.shape[1] != len(header) or not np.all(np.isfinite(data)):
            raise DataValidationError(f"{where}: rows are incomplete or not finite")

        def column(name: str) -> np.ndarray:
            if name not in header:
                raise DataNotFoundError(f"{where}: column '{name}' not found")
            return data[:, header.index(name)]

        # Recordings may begin shortly before the cycle starts (engine start); the cycle starts at time zero.
        data = data[column(COLUMN_TIME) > -0.5 / SAMPLES_PER_SECOND]
        if data.shape[0] < 2:
            raise DataValidationError(f"{where}: no samples from time zero onwards")
        time_s = column(COLUMN_TIME)
        if abs(time_s[0]) > 1e-6 or not np.allclose(
            np.diff(time_s), 1.0 / SAMPLES_PER_SECOND, atol=1e-6
        ):
            raise DataValidationError(f"{where}: time must start at 0 and advance in 0.1-second steps")
        speed_kmh = column(COLUMN_SPEED)
        if np.any(speed_kmh < -ROLLER_NOISE_LIMIT_KMH):
            raise DataValidationError(f"{where}: roller speed is negative beyond measurement noise")
        fuel_flow = column(COLUMN_DIRECT_FUEL) + column(COLUMN_PORT_FUEL)
        if np.any(fuel_flow < 0.0):
            raise DataValidationError(f"{where}: fuel flow must not be negative")
        return RecordedDrive(
            name=recording_path.stem,
            speed_mps=np.maximum(speed_kmh, 0.0) / KMH_PER_METER_PER_SECOND,
            engine_speed_rpm=column(COLUMN_ENGINE_SPEED),
            commanded_gear=column(COLUMN_GEAR),
            fuel_flow_gps=fuel_flow,
            alternator_power_w=column(COLUMN_ALTERNATOR),
        )
