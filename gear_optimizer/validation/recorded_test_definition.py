"""Description of one test the EPA recorded on its own benchmark vehicle."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RecordedTestPhase:
    """A part of the recording whose fuel was collected in one sample bag."""

    name: str
    start_s: int
    end_s: int
    bag_fuel_economy_mpg: float


@dataclass(frozen=True)
class RecordedTestDefinition:
    """Which recording, of which vehicle, at which test weight and road load."""

    test_id: str
    vehicle_id: str
    recording_file: str
    equivalent_test_weight_lb: float
    target_coef_a_lbf: float
    target_coef_b_lbf_per_mph: float
    target_coef_c_lbf_per_mph2: float
    phases: tuple[RecordedTestPhase, ...]
    source: str
