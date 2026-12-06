"""Lookup of a vehicle's fuel rate in its cheapest gear, by speed, acceleration and slope."""

import numpy as np

from gear_optimizer.errors import DataValidationError
from gear_optimizer.powertrain.gear_fuel_table_builder import GearFuelTableBuilder

SPEED_STEP_MPS = 0.5
ACCELERATION_STEP_MPS2 = 0.05
GRADE_STEP = 0.0025


class CheapestFuelRateMap:
    """Fuel rate (g/s) in the cheapest usable gear on a regular grid of driving states.

    Planning a speed profile asks for the fuel of millions of candidate
    moves; the vehicle model is evaluated once on this grid and read with
    straight-line interpolation between grid points. A state counts as
    drivable only when all eight grid points around it are, so the map errs
    on the side of calling a hard move impossible. The map is a planning
    aid: reported fuel always comes from the full model.
    """

    def __init__(
        self,
        builder: GearFuelTableBuilder,
        maximum_speed_mps: float,
        acceleration_range_mps2: tuple[float, float],
        grade_range: tuple[float, float],
        finer_by: int = 1,
    ) -> None:
        if maximum_speed_mps <= 0.0 or acceleration_range_mps2[0] >= acceleration_range_mps2[1]:
            raise DataValidationError("Fuel rate map needs a positive top speed and an increasing acceleration range")
        if finer_by < 1:
            raise DataValidationError("Fuel rate map: the grid can only be made finer by a whole factor of 1 or more")
        self._builder = builder
        # `finer_by` divides all three grid steps; it exists to check that results do not depend on the grid.
        self._axes = (
            self._axis(0.0, maximum_speed_mps, SPEED_STEP_MPS / finer_by),
            self._axis(*acceleration_range_mps2, ACCELERATION_STEP_MPS2 / finer_by),
            self._axis(grade_range[0], max(grade_range[1], grade_range[0] + GRADE_STEP), GRADE_STEP / finer_by),
        )
        speed, acceleration, grade = np.meshgrid(*self._axes, indexing="ij")
        rate = builder.cheapest_fuel_rate_gps(speed.ravel(), acceleration.ravel(), grade.ravel()).reshape(speed.shape)
        self._drivable = np.isfinite(rate)
        self._rate = np.where(self._drivable, rate, 0.0)

    @staticmethod
    def _axis(low: float, high: float, step: float) -> np.ndarray:
        count = int(np.ceil((high - low) / step - 1e-9)) + 1
        return low + step * np.arange(max(count, 2))

    def rate_gps(self, mean_speed_mps: np.ndarray, acceleration_mps2: np.ndarray, grade: np.ndarray) -> np.ndarray:
        """Interpolated fuel rate; infinite outside the grid or next to a state no gear can drive."""
        shape = np.broadcast_shapes(np.shape(mean_speed_mps), np.shape(acceleration_mps2), np.shape(grade))
        result = np.zeros(shape)
        drivable = np.ones(shape, dtype=bool)
        lower, share = [], []
        for axis, values in zip(self._axes, (mean_speed_mps, acceleration_mps2, grade)):
            position = (np.broadcast_to(values, shape) - axis[0]) / (axis[1] - axis[0])
            drivable &= (position >= 0.0) & (position <= axis.size - 1)
            index = np.clip(np.floor(position).astype(int), 0, axis.size - 2)
            lower.append(index)
            share.append(np.clip(position - index, 0.0, 1.0))
        for corner in range(8):
            offsets = [(corner >> bit) & 1 for bit in range(3)]
            where = tuple(lower[bit] + offsets[bit] for bit in range(3))
            weight = np.ones(shape)
            for bit in range(3):
                weight = weight * (share[bit] if offsets[bit] else 1.0 - share[bit])
            result += weight * self._rate[where]
            drivable &= self._drivable[where]
        return np.where(drivable, result, np.inf)

    def exact_rate_gps(self, mean_speed_mps: np.ndarray, acceleration_mps2: np.ndarray, grade: np.ndarray) -> np.ndarray:
        """The vehicle model itself, without the grid; for the few states where the grid is too cautious."""
        return self._builder.cheapest_fuel_rate_gps(
            np.asarray(mean_speed_mps, dtype=float), np.asarray(acceleration_mps2, dtype=float), np.asarray(grade, dtype=float)
        )
