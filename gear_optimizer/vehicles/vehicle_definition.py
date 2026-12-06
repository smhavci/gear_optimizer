"""Our own description of one vehicle in the study and how to find it in EPA data."""

from dataclasses import dataclass


@dataclass(frozen=True)
class MeasuredElectricalLoad:
    """The electrical load the EPA measured on the vehicle, or on the stand-in vehicle named in `source`."""

    power_w: float
    alternator_efficiency: float
    extra_mechanical_power_w: float
    is_own: bool
    source: str


@dataclass(frozen=True)
class MeasuredFuelCut:
    """The road speed down to which the vehicle cuts fuel while slowing down."""

    minimum_speed_kmh: float
    is_own: bool
    source: str


@dataclass(frozen=True)
class FittedShiftSchedule:
    """Thresholds of the factory-like shift schedule, fitted to the gears a real car used."""

    upshift_minimum_rpm: float
    downshift_minimum_rpm: float
    upshift_load_share: float
    downshift_load_share: float
    is_own: bool
    source: str


@dataclass(frozen=True)
class VehicleDefinition:
    """One entry of `data/curated/vehicles.json`.

    It holds only what the EPA files do not provide (gear ratios and their
    source) plus the keys needed to pick the matching EPA test rows and engine
    map. Weight, road load, axle ratio, N/V and fuel economy come from the EPA
    rows themselves.
    """

    vehicle_id: str
    display_name: str
    model_year: int
    make: str
    model_names: tuple[str, ...]
    displacement_l: float
    rated_horsepower: tuple[float, ...]
    transmission_codes: tuple[str, ...]
    gear_ratios: tuple[float, ...]
    aspiration: str
    fuel: str
    test_fuel_description: str
    engine_map_file: str
    test_car_list_file: str
    gear_ratio_source: str
    gear_ratio_source_status: str
    transmission_test_kind: str
    transmission_test_file: str | None
    transmission_test_is_own: bool
    torque_converter_kind: str
    torque_converter_file: str
    torque_converter_is_own: bool
    torque_converter_stall_k_factor: float | None
    transmission_final_drive_ratio: float | None = None
    measured_electrical_load: MeasuredElectricalLoad | None = None
    fuel_cut: MeasuredFuelCut | None = None
    factory_like_schedule: FittedShiftSchedule | None = None

    @property
    def gear_count(self) -> int:
        return len(self.gear_ratios)
