"""Measured engine fuel map: fuel rate at (speed, torque) operating points."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.errors import DataValidationError

MINIMUM_POINT_COUNT = 50


@dataclass(frozen=True)
class EngineMap:
    """Scattered operating points of one engine, as published by the EPA.

    The three arrays have the same length; entry i is one measured or
    EPA-processed operating point.
    """

    name: str
    speed_rpm: np.ndarray
    torque_nm: np.ndarray
    fuel_rate_gps: np.ndarray

    def __post_init__(self) -> None:
        lengths = {self.speed_rpm.shape, self.torque_nm.shape, self.fuel_rate_gps.shape}
        if len(lengths) != 1 or self.speed_rpm.ndim != 1:
            raise DataValidationError(f"{self.name}: map columns must be 1-D and equally long")
        if self.point_count < MINIMUM_POINT_COUNT:
            raise DataValidationError(
                f"{self.name}: only {self.point_count} map points, expected at least {MINIMUM_POINT_COUNT}"
            )
        for label, values in (
            ("speed", self.speed_rpm),
            ("torque", self.torque_nm),
            ("fuel rate", self.fuel_rate_gps),
        ):
            if not np.all(np.isfinite(values)):
                raise DataValidationError(f"{self.name}: {label} column contains non-finite values")
        if np.any(self.speed_rpm <= 0.0):
            raise DataValidationError(f"{self.name}: engine speed must be positive")
        if np.any(self.fuel_rate_gps < 0.0):
            raise DataValidationError(f"{self.name}: fuel rate must not be negative")

    @property
    def point_count(self) -> int:
        return int(self.speed_rpm.shape[0])

    @property
    def speed_range_rpm(self) -> tuple[float, float]:
        return float(self.speed_rpm.min()), float(self.speed_rpm.max())

    @property
    def torque_range_nm(self) -> tuple[float, float]:
        return float(self.torque_nm.min()), float(self.torque_nm.max())
