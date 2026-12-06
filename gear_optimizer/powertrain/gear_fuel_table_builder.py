"""Builds the per-second, per-gear fuel table of a vehicle on a drive cycle."""

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.engines.engine_model import EngineModel
from gear_optimizer.errors import DataValidationError, InfeasibleDriveError
from gear_optimizer.powertrain.gear_fuel_table import GearFuelTable
from gear_optimizer.units import RPM_PER_RADIAN_PER_SECOND
from gear_optimizer.vehicles.vehicle_configuration import VehicleConfiguration


class GearFuelTableBuilder:
    """Backward-facing longitudinal vehicle model.

    For every one-second interval the model works back from the speed the
    vehicle must follow to the engine operating point in each gear:

    1. Force at the wheels = EPA road load (A + B*v + C*v^2) + test mass * acceleration.
    2. Engine power = wheel power / driveline efficiency while driving, and
       wheel power * driveline efficiency while the wheels push the engine.
    3. Engine speed follows from the EPA N/V ratio and the gear ratios.
    4. Engine torque = engine power / engine speed, and the fuel rate is read
       from the measured engine map.

    Simplifying assumptions (all stated in the report):
    - The engine is fully warmed up.
    - In first gear the torque converter lets the engine stay at idle speed when
      the wheels would turn it slower; converter losses are not modelled.
    - Higher gears are only usable when they keep the engine at or above idle
      speed; no extra minimum-speed margin is imposed.
    - Braking torque beyond what the closed throttle provides is taken by the
      brakes.
    - The inertia of rotating parts and the power for accessories are not added.
    - `driveline_efficiency` is one constant for all gears.
    """

    def __init__(self, configuration: VehicleConfiguration, engine: EngineModel, driveline_efficiency: float) -> None:
        if not 0.0 < driveline_efficiency <= 1.0:
            raise DataValidationError(f"Driveline efficiency must be in (0, 1], got {driveline_efficiency}")
        self._configuration = configuration
        self._engine = engine
        self._driveline_efficiency = driveline_efficiency

    def build(self, cycle: DriveCycle) -> GearFuelTable:
        configuration, engine = self._configuration, self._engine
        step_s = np.diff(cycle.time_s)
        mean_speed = 0.5 * (cycle.speed_mps[1:] + cycle.speed_mps[:-1])
        acceleration = np.diff(cycle.speed_mps) / step_s
        wheel_force = (
            configuration.road_load_a_n
            + configuration.road_load_b_n_per_mps * mean_speed
            + configuration.road_load_c_n_per_mps2 * mean_speed**2
            + configuration.test_mass_kg * acceleration
        )
        wheel_power = wheel_force * mean_speed
        engine_power = np.where(
            wheel_power >= 0.0, wheel_power / self._driveline_efficiency, wheel_power * self._driveline_efficiency
        )
        idle_speed = engine.idle_speed_by_vehicle_speed.at(mean_speed)

        gear_count = configuration.definition.gear_count
        shape = (step_s.size, gear_count)
        engine_speed = np.empty(shape)
        engine_torque = np.empty(shape)
        feasible = np.empty(shape, dtype=bool)
        for gear_index in range(gear_count):
            wheel_driven_speed = (
                np.asarray(configuration.engine_speed_rpm(mean_speed, gear_index + 1)) / RPM_PER_RADIAN_PER_SECOND
            )
            if gear_index == 0:
                speed = np.maximum(wheel_driven_speed, idle_speed)
                usable = np.ones(step_s.size, dtype=bool)
            else:
                speed = wheel_driven_speed
                usable = wheel_driven_speed >= idle_speed
            safe_speed = np.where(usable, speed, idle_speed)
            torque = np.maximum(engine_power / safe_speed, engine.closed_throttle_torque.at(safe_speed))
            usable &= safe_speed <= engine.maximum_speed_radps
            usable &= torque <= engine.full_throttle_torque.at(safe_speed)
            engine_speed[:, gear_index] = safe_speed
            engine_torque[:, gear_index] = torque
            feasible[:, gear_index] = usable

        impossible = np.flatnonzero(~feasible.any(axis=1))
        if impossible.size:
            first = int(impossible[0])
            raise InfeasibleDriveError(
                f"{configuration.definition.display_name} cannot follow '{cycle.name}' in any gear during "
                f"{impossible.size} second(s); first at t={cycle.time_s[first]:.0f} s"
            )
        fuel_rate = np.where(feasible, engine.fuel_rate_gps(engine_speed, engine_torque), np.inf)
        return GearFuelTable(
            start_time_s=cycle.time_s[:-1].copy(),
            step_s=step_s,
            distance_m=mean_speed * step_s,
            fuel_rate_gps=fuel_rate,
            feasible=feasible,
            engine_speed_radps=engine_speed,
            engine_torque_nm=engine_torque,
        )
