"""Checks the fuel model against a test the EPA recorded second by second."""

import dataclasses
from dataclasses import dataclass

import numpy as np

from gear_optimizer.engines.engine_model import EngineModel
from gear_optimizer.errors import DataValidationError
from gear_optimizer.powertrain.accessory_load import EPA_PRESENT_ALTERNATOR_EFFICIENCY, AccessoryLoad
from gear_optimizer.powertrain.engine_inertia import EngineInertia
from gear_optimizer.powertrain.fuel_cut_limit import FuelCutLimit
from gear_optimizer.powertrain.gear_fuel_table_builder import GearFuelTableBuilder
from gear_optimizer.transmissions.driveline_loss_model import DrivelineLossModel
from gear_optimizer.transmissions.torque_converter import TorqueConverter
from gear_optimizer.units import liters_per_100km_from_mpg
from gear_optimizer.validation.recorded_drive import RecordedDrive
from gear_optimizer.validation.recorded_test_definition import RecordedTestDefinition
from gear_optimizer.vehicles.vehicle_configuration import VehicleConfiguration

GRAMS_PER_KILOGRAM = 1000.0
METERS_PER_100KM = 100_000.0


@dataclass(frozen=True)
class RecordedComparisonRow:
    """Measured and modelled fuel consumption of one phase, in L/100 km."""

    test_id: str
    phase: str
    bag_l_per_100km: float
    injector_l_per_100km: float
    model_recorded_gears_l_per_100km: float
    model_cheapest_gears_l_per_100km: float
    seconds: int
    seconds_recorded_gear_unusable: int
    mean_alternator_power_w: float

    @property
    def recorded_gears_error_percent(self) -> float:
        return 100.0 * (self.model_recorded_gears_l_per_100km - self.bag_l_per_100km) / self.bag_l_per_100km

    @property
    def cheapest_gears_error_percent(self) -> float:
        return 100.0 * (self.model_cheapest_gears_l_per_100km - self.bag_l_per_100km) / self.bag_l_per_100km


class RecordedDriveComparison:
    """Runs the model on the driven speed with the gears the real car used.

    Unlike the comparison with the certification list, this removes the
    unknown shift schedule: the model is given the recorded gear of every
    second. In seconds where the model cannot use that gear (the recording
    shows neutral, or the model's limits forbid the gear) the cheapest usable
    gear is taken instead and the second is counted.

    The electrical load is the alternator output recorded in every second,
    divided by the EPA's alternator efficiency of 65 % (SAE 2017-01-0899); the
    alternator's own efficiency was not measured.

    Two measurements are reported: the laboratory's bag result and the engine
    controller's own injector fuel-flow estimate summed over the recording.
    """

    def compare(
        self,
        definition: RecordedTestDefinition,
        drive: RecordedDrive,
        list_configuration: VehicleConfiguration,
        engine: EngineModel,
        driveline: DrivelineLossModel,
        converter: TorqueConverter | None,
    ) -> list[RecordedComparisonRow]:
        configuration = dataclasses.replace(
            list_configuration,
            epa_model_name=f"EPA benchmark vehicle ({definition.test_id})",
            equivalent_test_weight_lb=definition.equivalent_test_weight_lb,
            target_coef_a_lbf=definition.target_coef_a_lbf,
            target_coef_b_lbf_per_mph=definition.target_coef_b_lbf_per_mph,
            target_coef_c_lbf_per_mph2=definition.target_coef_c_lbf_per_mph2,
            city_tests=(),
            highway_tests=(),
        )
        alternator_w = drive.per_second_mean(drive.alternator_power_w)
        accessories = AccessoryLoad(
            f"recorded alternator power of {definition.test_id}",
            np.maximum(alternator_w, 0.0),
            EPA_PRESENT_ALTERNATOR_EFFICIENCY,
        )
        table = GearFuelTableBuilder(
            configuration,
            engine,
            driveline,
            accessories,
            EngineInertia.epa_malibu_measurement(),
            converter,
            FuelCutLimit.for_vehicle(configuration.definition),
        ).build(drive.to_drive_cycle())
        seconds = table.interval_count
        gear = drive.gear_per_second()
        gear_index = np.clip(gear, 1, table.gear_count) - 1
        usable = (gear >= 1) & (gear <= table.gear_count) & table.feasible[np.arange(seconds), gear_index]
        cheapest_gps = np.min(table.fuel_rate_gps, axis=1)
        recorded_gears_gps = np.where(usable, table.fuel_rate_gps[np.arange(seconds), gear_index], cheapest_gps)
        measured_gps = drive.per_second_mean(drive.fuel_flow_gps)
        recorded_distance_m = drive.per_second_mean(drive.speed_mps)
        density = engine.fuel_density_kg_per_l

        def consumption(fuel_g: float, distance_m: float) -> float:
            return fuel_g / GRAMS_PER_KILOGRAM / density / distance_m * METERS_PER_100KM

        rows = []
        for phase in definition.phases:
            if phase.end_s > seconds:
                raise DataValidationError(
                    f"{definition.test_id}: phase '{phase.name}' ends at {phase.end_s} s, recording has {seconds} s"
                )
            part = slice(phase.start_s, phase.end_s)
            model_distance_m = float(table.distance_m[part].sum())
            rows.append(
                RecordedComparisonRow(
                    test_id=definition.test_id,
                    phase=phase.name,
                    bag_l_per_100km=liters_per_100km_from_mpg(phase.bag_fuel_economy_mpg),
                    injector_l_per_100km=consumption(
                        float(measured_gps[part].sum()), float(recorded_distance_m[part].sum())
                    ),
                    model_recorded_gears_l_per_100km=consumption(
                        float((recorded_gears_gps[part] * table.step_s[part]).sum()), model_distance_m
                    ),
                    model_cheapest_gears_l_per_100km=consumption(
                        float((cheapest_gps[part] * table.step_s[part]).sum()), model_distance_m
                    ),
                    seconds=int(usable[part].size),
                    seconds_recorded_gear_unusable=int((~usable[part]).sum()),
                    mean_alternator_power_w=float(alternator_w[part].mean()),
                )
            )
        return rows
