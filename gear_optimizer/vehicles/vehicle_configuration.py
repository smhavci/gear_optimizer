"""One tested configuration of a study vehicle, as recorded by the EPA."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.errors import DataValidationError
from gear_optimizer.units import KILOGRAMS_PER_POUND, METERS_PER_SECOND_PER_MPH, NEWTONS_PER_POUND_FORCE
from gear_optimizer.vehicles.epa_test_record import EpaTestRecord
from gear_optimizer.vehicles.vehicle_definition import VehicleDefinition


@dataclass(frozen=True)
class VehicleConfiguration:
    """A vehicle definition joined with one EPA test configuration.

    The EPA often tests the same model in several configurations (different
    test weight, road load or drive type). Each one is kept separately together
    with every city (FTP) and highway (HWY) fuel economy result measured for it.
    """

    definition: VehicleDefinition
    epa_model_name: str
    drive_code: str
    equivalent_test_weight_lb: float
    axle_ratio: float
    nv_ratio: float
    target_coef_a_lbf: float
    target_coef_b_lbf_per_mph: float
    target_coef_c_lbf_per_mph2: float
    city_tests: tuple[EpaTestRecord, ...]
    highway_tests: tuple[EpaTestRecord, ...]

    @property
    def has_city_and_highway_tests(self) -> bool:
        return bool(self.city_tests) and bool(self.highway_tests)

    @property
    def city_fuel_economy_mpg(self) -> tuple[float, ...]:
        return tuple(float(test.fuel_economy_mpg) for test in self.city_tests if test.fuel_economy_mpg is not None)

    @property
    def highway_fuel_economy_mpg(self) -> tuple[float, ...]:
        return tuple(float(test.fuel_economy_mpg) for test in self.highway_tests if test.fuel_economy_mpg is not None)

    @property
    def test_mass_kg(self) -> float:
        return self.equivalent_test_weight_lb * KILOGRAMS_PER_POUND

    @property
    def road_load_a_n(self) -> float:
        """Constant term of the road-load force, in newtons."""
        return self.target_coef_a_lbf * NEWTONS_PER_POUND_FORCE

    @property
    def road_load_b_n_per_mps(self) -> float:
        """Speed-proportional term of the road-load force, in N per (m/s)."""
        return self.target_coef_b_lbf_per_mph * NEWTONS_PER_POUND_FORCE / METERS_PER_SECOND_PER_MPH

    @property
    def road_load_c_n_per_mps2(self) -> float:
        """Speed-squared term of the road-load force, in N per (m/s)^2."""
        return self.target_coef_c_lbf_per_mph2 * NEWTONS_PER_POUND_FORCE / METERS_PER_SECOND_PER_MPH**2

    def engine_speed_rpm(self, speed_mps: float | np.ndarray, gear_number: int) -> float | np.ndarray:
        """Engine speed at a road speed in a gear (1 = first gear), with no slip.

        Derived from the EPA N/V ratio, which is the measured engine rpm per mph
        in top gear, scaled by the ratio between the chosen gear and top gear.
        Accepts a single speed or an array of speeds.
        """
        ratios = self.definition.gear_ratios
        if not 1 <= gear_number <= len(ratios):
            raise DataValidationError(
                f"{self.definition.vehicle_id}: gear {gear_number} does not exist (1 to {len(ratios)})"
            )
        speed_mph = speed_mps / METERS_PER_SECOND_PER_MPH
        return self.nv_ratio * speed_mph * ratios[gear_number - 1] / ratios[-1]
