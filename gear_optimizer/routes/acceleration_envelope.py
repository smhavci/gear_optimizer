"""How briskly a normal driver speeds up and slows down, taken from the EPA drive cycles."""

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError
from gear_optimizer.units import KMH_PER_METER_PER_SECOND

SPEED_BIN_KMH = 10.0


class AccelerationEnvelope:
    """Largest acceleration seen in the reference cycles at each speed, and their largest braking.

    The cycles are binned by speed in 10 km/h steps; the strongest one-second
    acceleration in a bin is the limit at the bin's centre, with straight
    lines in between. Above the fastest bin the last value is kept.
    """

    def __init__(self, cycles: list[DriveCycle]) -> None:
        if not cycles:
            raise DataValidationError("Acceleration envelope needs at least one reference cycle")
        speed = np.concatenate([0.5 * (cycle.speed_mps[1:] + cycle.speed_mps[:-1]) for cycle in cycles])
        change = np.concatenate([np.diff(cycle.speed_mps) / np.diff(cycle.time_s) for cycle in cycles])
        bin_width = SPEED_BIN_KMH / KMH_PER_METER_PER_SECOND
        bin_index = np.floor(speed / bin_width).astype(int)
        centres, limits = [], []
        for index in range(int(bin_index.max()) + 1):
            inside = (bin_index == index) & (change > 0.0)
            if inside.any():
                centres.append((index + 0.5) * bin_width)
                limits.append(float(change[inside].max()))
        if not centres or change.min() >= 0.0:
            raise DataValidationError("Reference cycles hold no acceleration or no braking")
        self._centres_mps = np.asarray(centres)
        self._limits_mps2 = np.asarray(limits)
        self.maximum_braking_mps2 = float(-change.min())

    def maximum_acceleration_mps2(self, speed_mps: np.ndarray | float) -> np.ndarray:
        return np.interp(speed_mps, self._centres_mps, self._limits_mps2)
