"""A chosen gear for every second of a drive, with the fuel it costs."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.errors import DataValidationError, InfeasibleDriveError
from gear_optimizer.powertrain.gear_fuel_table import GearFuelTable


@dataclass(frozen=True)
class GearPlan:
    """Gear numbers (1 = first gear) per interval and the resulting fuel use."""

    table: GearFuelTable
    gear_numbers: np.ndarray

    def __post_init__(self) -> None:
        if self.gear_numbers.shape != (self.table.interval_count,):
            raise DataValidationError("Gear plan needs exactly one gear per interval")
        if np.any(self.gear_numbers < 1) or np.any(self.gear_numbers > self.table.gear_count):
            raise DataValidationError("Gear plan contains a gear the vehicle does not have")
        if not np.all(self.table.feasible[self._rows, self.gear_numbers - 1]):
            raise InfeasibleDriveError("Gear plan uses a gear in a second where that gear is not feasible")

    @property
    def _rows(self) -> np.ndarray:
        return np.arange(self.table.interval_count)

    @property
    def fuel_g(self) -> np.ndarray:
        """Fuel burned in each interval, in grams."""
        return self.table.fuel_rate_gps[self._rows, self.gear_numbers - 1] * self.table.step_s

    @property
    def shift_count(self) -> int:
        return int(np.count_nonzero(np.diff(self.gear_numbers)))

    def fuel_and_distance(self, from_time_s: float, to_time_s: float) -> tuple[float, float]:
        """Grams of fuel and metres travelled in the intervals starting in [from, to)."""
        selected = (self.table.start_time_s >= from_time_s) & (self.table.start_time_s < to_time_s)
        if not np.any(selected):
            raise DataValidationError(f"No part of the drive lies between {from_time_s} s and {to_time_s} s")
        return float(self.fuel_g[selected].sum()), float(self.table.distance_m[selected].sum())

    def liters_per_100km(self, fuel_density_kg_per_l: float, from_time_s: float, to_time_s: float) -> float:
        fuel_g, distance_m = self.fuel_and_distance(from_time_s, to_time_s)
        if distance_m <= 0.0:
            raise DataValidationError("Fuel consumption per distance is undefined for a stationary section")
        liters = fuel_g / 1000.0 / fuel_density_kg_per_l
        return liters / (distance_m / 1000.0) * 100.0
