"""Lookup of a vehicle's fuel rate in each gear, by speed, acceleration and slope."""

import numpy as np

from gear_optimizer.errors import DataValidationError
from gear_optimizer.powertrain.cheapest_fuel_rate_map import ACCELERATION_STEP_MPS2, GRADE_STEP, SPEED_STEP_MPS
from gear_optimizer.powertrain.gear_fuel_table_builder import GearFuelTableBuilder


class GearFuelRateMap:
    """Fuel rate (g/s) of every gear on the same regular grid as `CheapestFuelRateMap`.

    Used to plan speed and gear together. A gear counts as usable in a
    state only when it is usable at all eight grid points around it, so the
    map errs on the side of calling a gear unusable. Like the other map it
    is a planning aid: reported fuel always comes from the full model.
    """

    def __init__(
        self,
        builder: GearFuelTableBuilder,
        maximum_speed_mps: float,
        acceleration_range_mps2: tuple[float, float],
        grade_range: tuple[float, float],
    ) -> None:
        if maximum_speed_mps <= 0.0 or acceleration_range_mps2[0] >= acceleration_range_mps2[1]:
            raise DataValidationError("Fuel rate map needs a positive top speed and an increasing acceleration range")
        self._builder = builder
        self._axes = (
            self._axis(0.0, maximum_speed_mps, SPEED_STEP_MPS),
            self._axis(*acceleration_range_mps2, ACCELERATION_STEP_MPS2),
            self._axis(grade_range[0], max(grade_range[1], grade_range[0] + GRADE_STEP), GRADE_STEP),
        )
        speed, acceleration, grade = np.meshgrid(*self._axes, indexing="ij")
        rate = builder.gear_fuel_rates_gps(speed.ravel(), acceleration.ravel(), grade.ravel())
        rate = rate.reshape(*speed.shape, rate.shape[1])
        self._usable = np.isfinite(rate)
        self._rate = np.where(self._usable, rate, 0.0).astype(np.float32)
        self.gear_count = rate.shape[-1]

    @staticmethod
    def _axis(low: float, high: float, step: float) -> np.ndarray:
        count = int(np.ceil((high - low) / step - 1e-9)) + 1
        return low + step * np.arange(max(count, 2))

    def rates_gps(self, mean_speed_mps: np.ndarray, acceleration_mps2: np.ndarray, grade: np.ndarray) -> np.ndarray:
        """Interpolated fuel rate with the gear on a new last axis; infinite where a gear is not surely usable."""
        shape = np.broadcast_shapes(np.shape(mean_speed_mps), np.shape(acceleration_mps2), np.shape(grade))
        result = np.zeros((*shape, self.gear_count), dtype=np.float32)
        usable = np.ones((*shape, self.gear_count), dtype=bool)
        lower, share = [], []
        for axis, values in zip(self._axes, (mean_speed_mps, acceleration_mps2, grade)):
            position = (np.broadcast_to(values, shape) - axis[0]) / (axis[1] - axis[0])
            usable &= ((position >= 0.0) & (position <= axis.size - 1))[..., None]
            index = np.clip(np.floor(position).astype(int), 0, axis.size - 2)
            lower.append(index)
            share.append(np.clip(position - index, 0.0, 1.0).astype(np.float32))
        for corner in range(8):
            offsets = [(corner >> bit) & 1 for bit in range(3)]
            where = tuple(lower[bit] + offsets[bit] for bit in range(3))
            weight = np.ones(shape, dtype=np.float32)
            for bit in range(3):
                weight = weight * (share[bit] if offsets[bit] else 1.0 - share[bit])
            result += weight[..., None] * self._rate[where]
            usable &= self._usable[where]
        return np.where(usable, result, np.inf)

    def exact_rates_gps(self, mean_speed_mps: np.ndarray, acceleration_mps2: np.ndarray, grade: np.ndarray) -> np.ndarray:
        """The vehicle model itself [state, gear], without the grid."""
        return self._builder.gear_fuel_rates_gps(
            np.asarray(mean_speed_mps, dtype=float), np.asarray(acceleration_mps2, dtype=float), np.asarray(grade, dtype=float)
        )
