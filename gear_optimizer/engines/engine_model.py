"""An engine as described by an EPA ALPHA map package."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.engines.lookup_curve import LookupCurve
from gear_optimizer.errors import DataValidationError

PLAUSIBLE_FUEL_DENSITY_KG_PER_L = (0.70, 0.90)


@dataclass(frozen=True)
class EngineModel:
    """Fuel map on a regular (torque, speed) grid plus the engine's operating limits.

    `fuel_rate_grid_gps[i, j]` is the fuel rate at `grid_torque_nm[i]` and
    `grid_speed_radps[j]`. The grid published by the EPA already extends to
    zero speed and to negative (motoring) torque.
    `cylinder_deactivation_grid_points` counts the grid points whose fuel rate
    comes from the EPA's cylinder-deactivation map (0 for engines without it).
    """

    name: str
    displacement_l: float
    grid_speed_radps: np.ndarray
    grid_torque_nm: np.ndarray
    fuel_rate_grid_gps: np.ndarray
    full_throttle_torque: LookupCurve
    closed_throttle_torque: LookupCurve
    idle_speed_by_vehicle_speed: LookupCurve
    fuel_description: str
    fuel_density_kg_per_l: float
    cylinder_deactivation_grid_points: int = 0

    def __post_init__(self) -> None:
        for label, axis in (("speed", self.grid_speed_radps), ("torque", self.grid_torque_nm)):
            if axis.ndim != 1 or axis.size < 2 or np.any(np.diff(axis) <= 0.0):
                raise DataValidationError(f"{self.name}: fuel map {label} axis must be strictly increasing")
        expected_shape = (self.grid_torque_nm.size, self.grid_speed_radps.size)
        if self.fuel_rate_grid_gps.shape != expected_shape:
            raise DataValidationError(
                f"{self.name}: fuel map has shape {self.fuel_rate_grid_gps.shape}, expected {expected_shape}"
            )
        if not np.all(np.isfinite(self.fuel_rate_grid_gps)):
            raise DataValidationError(f"{self.name}: fuel map contains non-finite values")
        low, high = PLAUSIBLE_FUEL_DENSITY_KG_PER_L
        if not low <= self.fuel_density_kg_per_l <= high:
            raise DataValidationError(
                f"{self.name}: fuel density {self.fuel_density_kg_per_l} kg/L is outside {low}-{high}"
            )
        if self.displacement_l <= 0.0:
            raise DataValidationError(f"{self.name}: displacement must be positive")

    @property
    def maximum_speed_radps(self) -> float:
        return float(self.grid_speed_radps[-1])

    def fuel_rate_gps(self, speed_radps: np.ndarray, torque_nm: np.ndarray) -> np.ndarray:
        """Fuel rate by bilinear interpolation of the map, never below zero.

        Points outside the grid take the value at the nearest grid edge. The
        map's extrapolated region can dip slightly below zero at strongly
        negative torque; a real engine cuts fuel there, so the rate is zero.
        """
        speed = np.clip(speed_radps, self.grid_speed_radps[0], self.grid_speed_radps[-1])
        torque = np.clip(torque_nm, self.grid_torque_nm[0], self.grid_torque_nm[-1])
        column = np.clip(np.searchsorted(self.grid_speed_radps, speed, side="right") - 1, 0, self.grid_speed_radps.size - 2)
        row = np.clip(np.searchsorted(self.grid_torque_nm, torque, side="right") - 1, 0, self.grid_torque_nm.size - 2)
        speed_share = (speed - self.grid_speed_radps[column]) / (
            self.grid_speed_radps[column + 1] - self.grid_speed_radps[column]
        )
        torque_share = (torque - self.grid_torque_nm[row]) / (self.grid_torque_nm[row + 1] - self.grid_torque_nm[row])
        grid = self.fuel_rate_grid_gps
        lower = grid[row, column] * (1.0 - speed_share) + grid[row, column + 1] * speed_share
        upper = grid[row + 1, column] * (1.0 - speed_share) + grid[row + 1, column + 1] * speed_share
        return np.maximum(lower * (1.0 - torque_share) + upper * torque_share, 0.0)
