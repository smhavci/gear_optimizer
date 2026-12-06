"""The engine power taken by the alternator to feed the vehicle's electrical consumers."""

import numpy as np

from gear_optimizer.errors import DataValidationError
from gear_optimizer.vehicles.vehicle_definition import VehicleDefinition

# US EPA, "Fleet-Level Modeling of Real World Factors Influencing Greenhouse Gas
# Emission Simulation in ALPHA", SAE 2017-01-0899 (SAE Int. J. Fuels Lubr. 10(1),
# 2017), section "Electrical System & Accessory Loading", p. 225: "For present
# vintage electrical systems, the load is 390W, representing the measurements
# captured in vehicle benchmarking shown in Table 3. This scenario also uses an
# alternator efficiency of 65%."
EPA_PRESENT_ELECTRICAL_LOAD_W = 390.0
EPA_PRESENT_ALTERNATOR_EFFICIENCY = 0.65


class AccessoryLoad:
    """An electrical load carried by the engine through the alternator.

    The electrical power is either one constant value or one value per
    one-second interval of the drive. The engine supplies it divided by the
    alternator efficiency, at whatever speed the engine is turning.
    """

    def __init__(
        self,
        description: str,
        electrical_power_w: float | np.ndarray,
        alternator_efficiency: float,
        extra_mechanical_power_w: float = 0.0,
    ) -> None:
        power = np.asarray(electrical_power_w, dtype=float)
        if power.ndim > 1 or not np.all(np.isfinite(power)) or np.any(power < 0.0):
            raise DataValidationError(f"{description}: electrical power must be finite and not negative")
        if not 0.0 < alternator_efficiency <= 1.0:
            raise DataValidationError(f"{description}: alternator efficiency must be in (0, 1]")
        if not np.isfinite(extra_mechanical_power_w) or extra_mechanical_power_w < 0.0:
            raise DataValidationError(f"{description}: extra mechanical power must be finite and not negative")
        self.description = description
        self._mechanical_power_w = power / alternator_efficiency + extra_mechanical_power_w

    @classmethod
    def for_vehicle(cls, definition: VehicleDefinition) -> "AccessoryLoad":
        """The measured load named for the vehicle (its own or a stand-in), else the EPA's standard load."""
        measured = definition.measured_electrical_load
        if measured is None:
            return cls.epa_present_vehicles()
        origin = "measured on this vehicle" if measured.is_own else "stand-in from another vehicle"
        return cls(
            f"{origin}: {measured.power_w:g} W electrical load, alternator efficiency "
            f"{measured.alternator_efficiency:g}, {measured.extra_mechanical_power_w:g} W extra mechanical load",
            measured.power_w,
            measured.alternator_efficiency,
            measured.extra_mechanical_power_w,
        )

    @classmethod
    def none(cls) -> "AccessoryLoad":
        return cls("no accessory load", 0.0, 1.0)

    @classmethod
    def epa_present_vehicles(cls) -> "AccessoryLoad":
        return cls(
            f"constant {EPA_PRESENT_ELECTRICAL_LOAD_W:g} W electrical load, alternator efficiency "
            f"{EPA_PRESENT_ALTERNATOR_EFFICIENCY:g} (EPA, SAE 2017-01-0899)",
            EPA_PRESENT_ELECTRICAL_LOAD_W,
            EPA_PRESENT_ALTERNATOR_EFFICIENCY,
        )

    def engine_power_w(self, interval_count: int) -> np.ndarray:
        """Engine power taken by the accessories in every interval of a drive."""
        power = self._mechanical_power_w
        if power.ndim == 1 and power.size != interval_count:
            raise DataValidationError(
                f"{self.description}: {power.size} load values given for {interval_count} intervals"
            )
        return np.broadcast_to(power, (interval_count,)).copy()
