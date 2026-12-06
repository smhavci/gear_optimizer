"""Compares modelled fuel consumption with the EPA's laboratory measurements."""

from dataclasses import dataclass

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.engines.engine_model import EngineModel
from gear_optimizer.powertrain.accessory_load import AccessoryLoad
from gear_optimizer.powertrain.fuel_cut_limit import FuelCutLimit
from gear_optimizer.powertrain.engine_inertia import EngineInertia
from gear_optimizer.powertrain.cheapest_gear_selector import CheapestGearSelector
from gear_optimizer.powertrain.gear_fuel_table_builder import GearFuelTableBuilder
from gear_optimizer.transmissions.driveline_loss_model import DrivelineLossModel
from gear_optimizer.transmissions.torque_converter import TorqueConverter
from gear_optimizer.units import liters_per_100km_from_mpg
from gear_optimizer.vehicles.vehicle_configuration import VehicleConfiguration

# The EPA city test (FTP) drives the UDDS cycle and collects the exhaust in
# separate "bags": bag 1 is seconds 0-505 after a cold start, bag 2 the rest of
# the cycle, and bag 3 repeats seconds 0-505 with a warm engine. The model
# assumes a warm engine, so it is compared with bags 2 and 3 only.
CITY_FIRST_PHASE_END_S = 505.0
PHASE_CITY_WARM_START = "city, warm start (bag 3)"
PHASE_CITY_STABILIZED = "city, stabilized (bag 2)"
PHASE_HIGHWAY = "highway"


@dataclass(frozen=True)
class EpaComparisonRow:
    """One measured value next to the model's value for the same drive."""

    vehicle_name: str
    configuration_label: str
    test_number: str
    phase: str
    measured_l_per_100km: float
    modelled_l_per_100km: float

    @property
    def error_percent(self) -> float:
        """Positive when the model predicts more fuel than was measured."""
        return 100.0 * (self.modelled_l_per_100km - self.measured_l_per_100km) / self.measured_l_per_100km


class EpaComparison:
    """Runs the fuel model on the EPA cycles for one vehicle configuration.

    The factory shift schedule of the tested cars is not public, so the model
    uses the cheapest feasible gear in every second. The modelled value is
    therefore the lowest fuel use the model allows, not a replay of the test.
    """

    def __init__(self, city_cycle: DriveCycle, highway_cycle: DriveCycle) -> None:
        self._city_cycle = city_cycle
        self._highway_cycle = highway_cycle
        self._selector = CheapestGearSelector()

    def compare(
        self,
        configuration: VehicleConfiguration,
        engine: EngineModel,
        driveline: DrivelineLossModel,
        accessories: AccessoryLoad,
        engine_inertia: EngineInertia,
        converter: TorqueConverter | None,
        fuel_cut: FuelCutLimit | None = None,
    ) -> list[EpaComparisonRow]:
        builder = GearFuelTableBuilder(
            configuration, engine, driveline, accessories, engine_inertia, converter, fuel_cut
        )
        city_plan = self._selector.select(builder.build(self._city_cycle))
        highway_plan = self._selector.select(builder.build(self._highway_cycle))
        density = engine.fuel_density_kg_per_l
        city_end = float(self._city_cycle.time_s[-1])
        modelled = {
            PHASE_CITY_WARM_START: city_plan.liters_per_100km(density, 0.0, CITY_FIRST_PHASE_END_S),
            PHASE_CITY_STABILIZED: city_plan.liters_per_100km(density, CITY_FIRST_PHASE_END_S, city_end),
            PHASE_HIGHWAY: highway_plan.liters_per_100km(density, 0.0, float(self._highway_cycle.time_s[-1])),
        }
        label = (
            f"{configuration.epa_model_name}, {configuration.test_mass_kg:.0f} kg, "
            f"axle {configuration.axle_ratio}, N/V {configuration.nv_ratio}"
        )
        measured: list[tuple[str, str, float | None]] = []
        for test in configuration.city_tests:
            measured.append((test.test_number, PHASE_CITY_STABILIZED, test.bag_fuel_economy_mpg[1]))
            measured.append((test.test_number, PHASE_CITY_WARM_START, test.bag_fuel_economy_mpg[2]))
        for test in configuration.highway_tests:
            measured.append((test.test_number, PHASE_HIGHWAY, test.fuel_economy_mpg))
        return [
            EpaComparisonRow(
                vehicle_name=configuration.definition.display_name,
                configuration_label=label,
                test_number=test_number,
                phase=phase,
                measured_l_per_100km=liters_per_100km_from_mpg(miles_per_gallon),
                modelled_l_per_100km=modelled[phase],
            )
            for test_number, phase, miles_per_gallon in measured
            if miles_per_gallon is not None
        ]
