"""A one-dimensional table with linear interpolation."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.errors import DataValidationError


@dataclass(frozen=True)
class LookupCurve:
    """Values `y` given at increasing positions `x`; held constant outside the range."""

    name: str
    x: np.ndarray
    y: np.ndarray

    def __post_init__(self) -> None:
        if self.x.ndim != 1 or self.x.shape != self.y.shape or self.x.size < 1:
            raise DataValidationError(f"{self.name}: x and y must be equally long 1-D arrays")
        if not (np.all(np.isfinite(self.x)) and np.all(np.isfinite(self.y))):
            raise DataValidationError(f"{self.name}: curve contains non-finite values")
        if np.any(np.diff(self.x) <= 0.0):
            raise DataValidationError(f"{self.name}: x values must be strictly increasing")

    def at(self, x: np.ndarray) -> np.ndarray:
        return np.interp(x, self.x, self.y)
