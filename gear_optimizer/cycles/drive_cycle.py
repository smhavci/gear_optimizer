"""A drive cycle: the speed a vehicle must follow, second by second."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.errors import DataValidationError


@dataclass(frozen=True)
class DriveCycle:
    """Target speed sampled at a fixed one-second step, starting at time zero."""

    name: str
    time_s: np.ndarray
    speed_mps: np.ndarray

    def __post_init__(self) -> None:
        if self.time_s.ndim != 1 or self.time_s.shape != self.speed_mps.shape or self.time_s.size < 2:
            raise DataValidationError(f"{self.name}: time and speed must be equally long 1-D arrays")
        if not np.all(np.isfinite(self.speed_mps)) or np.any(self.speed_mps < 0.0):
            raise DataValidationError(f"{self.name}: speeds must be finite and not negative")
        if self.time_s[0] != 0.0 or not np.allclose(np.diff(self.time_s), 1.0):
            raise DataValidationError(f"{self.name}: time must start at 0 and advance in 1-second steps")

    @property
    def duration_s(self) -> float:
        return float(self.time_s[-1] - self.time_s[0])

    @property
    def distance_m(self) -> float:
        """Distance travelled, integrating speed with the trapezoidal rule."""
        step_s = np.diff(self.time_s)
        return float(np.sum(0.5 * (self.speed_mps[1:] + self.speed_mps[:-1]) * step_s))
