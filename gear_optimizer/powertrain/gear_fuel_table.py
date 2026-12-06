"""Fuel cost of every gear in every second of a drive."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.errors import DataValidationError


@dataclass(frozen=True)
class GearFuelTable:
    """What each gear would cost in each one-second interval of a drive cycle.

    Interval k covers the time from `start_time_s[k]` to the next sample.
    Arrays with two dimensions are indexed [interval, gear index], where gear
    index 0 is first gear. An infeasible gear has an infinite fuel rate.
    This table is the input of every gear selection method.
    """

    start_time_s: np.ndarray
    step_s: np.ndarray
    distance_m: np.ndarray
    fuel_rate_gps: np.ndarray
    feasible: np.ndarray
    engine_speed_radps: np.ndarray
    engine_torque_nm: np.ndarray

    def __post_init__(self) -> None:
        interval_count = self.start_time_s.shape[0]
        for label, array in (("step", self.step_s), ("distance", self.distance_m)):
            if array.shape != (interval_count,):
                raise DataValidationError(f"Gear fuel table: {label} must have one value per interval")
        shape = self.fuel_rate_gps.shape
        if len(shape) != 2 or shape[0] != interval_count:
            raise DataValidationError("Gear fuel table: fuel rate must be indexed [interval, gear]")
        for label, array in (
            ("feasible", self.feasible),
            ("engine speed", self.engine_speed_radps),
            ("engine torque", self.engine_torque_nm),
        ):
            if array.shape != shape:
                raise DataValidationError(f"Gear fuel table: {label} must have the same shape as fuel rate")

    @property
    def interval_count(self) -> int:
        return int(self.fuel_rate_gps.shape[0])

    @property
    def gear_count(self) -> int:
        return int(self.fuel_rate_gps.shape[1])
