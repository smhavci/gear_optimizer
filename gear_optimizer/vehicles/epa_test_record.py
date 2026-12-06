"""One row of the EPA "test car list": a single laboratory fuel economy test."""

from dataclasses import dataclass


@dataclass(frozen=True)
class EpaTestRecord:
    """The fields of an EPA test row that this project uses, in EPA's own units.

    Fields that the EPA leaves empty on some rows are optional here; code that
    needs them must check for None and report the gap instead of guessing.
    """

    model_year: int
    make: str
    model: str
    displacement_l: float
    rated_horsepower: float
    transmission_code: str
    gear_count: int
    drive_code: str
    equivalent_test_weight_lb: float
    axle_ratio: float
    nv_ratio: float
    test_number: str
    test_category: str
    fuel_description: str
    fuel_economy_mpg: float | None
    bag_fuel_economy_mpg: tuple[float | None, float | None, float | None]
    target_coef_a_lbf: float | None
    target_coef_b_lbf_per_mph: float | None
    target_coef_c_lbf_per_mph2: float | None
