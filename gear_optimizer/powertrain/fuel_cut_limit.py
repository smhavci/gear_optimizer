"""The road speed below which an engine no longer cuts its fuel while the car slows down."""

import numpy as np

from gear_optimizer.errors import DataValidationError
from gear_optimizer.units import KMH_PER_METER_PER_SECOND
from gear_optimizer.vehicles.vehicle_definition import VehicleDefinition


class FuelCutLimit:
    """Keeps the modelled fuel rate at or above idle fuel at low road speed.

    While a car slows down in gear the engine controller shuts the fuel off.
    The EPA's recordings show that this ends at a fixed road speed: about
    18 km/h in the 2018 Camry and the 2018 Mazda6 and about 30 km/h in the
    2013 Malibu. Below it the engine burns at least what it burns when the car
    stands still (1.0 to 1.5 times that in the recordings). The model therefore
    never lets a moving car below this speed use less fuel than its idle rate.
    """

    def __init__(self, description: str, minimum_speed_kmh: float) -> None:
        if not np.isfinite(minimum_speed_kmh) or minimum_speed_kmh < 0.0:
            raise DataValidationError(f"{description}: fuel-cut speed must be finite and not negative")
        self.description = description
        self.minimum_speed_mps = minimum_speed_kmh / KMH_PER_METER_PER_SECOND

    @classmethod
    def none(cls) -> "FuelCutLimit":
        return cls("fuel cut allowed at every speed", 0.0)

    @classmethod
    def for_vehicle(cls, definition: VehicleDefinition) -> "FuelCutLimit":
        measured = definition.fuel_cut
        if measured is None:
            return cls.none()
        origin = "measured on this vehicle" if measured.is_own else "stand-in from another vehicle"
        return cls(f"no fuel cut below {measured.minimum_speed_kmh:g} km/h ({origin})", measured.minimum_speed_kmh)

    def applies(self, mean_speed_mps: np.ndarray) -> np.ndarray:
        """True in the intervals where the car moves too slowly for the fuel to be cut."""
        return (mean_speed_mps > 0.0) & (mean_speed_mps < self.minimum_speed_mps)
