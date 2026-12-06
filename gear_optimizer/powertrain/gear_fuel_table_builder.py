"""Builds the per-second, per-gear fuel table of a vehicle on a drive cycle."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.engines.engine_model import EngineModel
from gear_optimizer.errors import InfeasibleDriveError
from gear_optimizer.powertrain.accessory_load import AccessoryLoad
from gear_optimizer.powertrain.engine_inertia import EngineInertia
from gear_optimizer.powertrain.fuel_cut_limit import FuelCutLimit
from gear_optimizer.powertrain.gear_fuel_table import GearFuelTable
from gear_optimizer.transmissions.driveline_loss_model import DrivelineLossModel
from gear_optimizer.transmissions.torque_converter import TorqueConverter
from gear_optimizer.units import RPM_PER_RADIAN_PER_SECOND
from gear_optimizer.vehicles.vehicle_configuration import VehicleConfiguration

STANDARD_GRAVITY_MPS2 = 9.80665
# Resolution of the search for the engine speed during a launch (about 50 rpm).
LAUNCH_SPEED_SEARCH_STEP_RADPS = 5.0
# Gears in which the torque converter is treated as open (slipping). In the
# EPA's recordings of the 2018 Camry the converter slips through most of first
# gear and much of second, and is locked for most of the time from third gear
# up (median turbine/engine speed ratio 0.99-1.00). The same rule is assumed
# for the other vehicles.
OPEN_CONVERTER_GEAR_COUNT = 2
# Lowest engine speed real transmissions keep in a locked gear. In the EPA's
# Camry recordings the engine runs below 1010 rpm for only 1 % of the driving
# time in third gear and above; the measured shift map of the Malibu's 6T40
# downshifts a coasting car at 1010-1180 rpm in gears three to five. The value
# is assumed for the other vehicles.
MINIMUM_LOCKED_GEAR_SPEED_RPM = 1000.0


@dataclass(frozen=True)
class _DriveDemand:
    """What the drive cycle asks of the vehicle in every one-second interval."""

    step_s: np.ndarray
    mid_time_s: np.ndarray
    mean_speed: np.ndarray
    acceleration: np.ndarray
    wheel_force: np.ndarray
    standing: np.ndarray
    idle_speed: np.ndarray
    accessory_power: np.ndarray
    # False when the intervals are unrelated moments, not consecutive seconds of one drive.
    sequential: bool


class GearFuelTableBuilder:
    """Backward-facing longitudinal vehicle model.

    For every one-second interval the model works back from the speed the
    vehicle must follow to the engine operating point in each gear:

    1. Force at the wheels = EPA road load (A + B*v + C*v^2) + test mass * acceleration
       + the weight component along the road when the drive has a slope.
    2. Engine speed follows from the EPA N/V ratio and the gear ratios, or, in
       the low gears with an open torque converter, from the converter's
       measured characteristic.
    3. Engine torque = wheel torque seen through the gear plus the driveline
       losses, the alternator load and the torque that speeds up the engine's
       own rotating mass. At standstill the engine carries the driveline's
       idle-in-drive torque.
    4. The fuel rate is read from the measured engine map.

    Simplifying assumptions (all stated in the report):
    - The engine is fully warmed up.
    - The converter is open in the first two gears and locked above them.
      While the wheels push the engine in an open-converter gear, the converter
      is treated as locked if that keeps the engine at or above idle speed;
      otherwise the engine idles on its own.
    - Locked gears are only usable when they keep the engine at or above
      1000 rpm, the lowest speed seen in the EPA's benchmark vehicles (without
      a converter model: at or above idle speed).
    - Braking torque beyond what the closed throttle provides is taken by the
      brakes.
    - Below the vehicle's fuel-cut speed (when one is given) a moving car burns
      at least its standstill idle fuel, as the EPA's recordings show.
    - The inertia of the wheels and of the transmission's rotating parts is not
      added.

    Accessory load, engine inertia, torque converter and fuel-cut limit are optional; when one
    is not given its effect is left out. Without a converter, first gear lets
    the engine stay at idle speed when the wheels would turn it slower and rev
    higher when it lacks torque, with no slip loss.
    """

    def __init__(
        self,
        configuration: VehicleConfiguration,
        engine: EngineModel,
        driveline: DrivelineLossModel,
        accessories: AccessoryLoad | None = None,
        engine_inertia: EngineInertia | None = None,
        converter: TorqueConverter | None = None,
        fuel_cut: FuelCutLimit | None = None,
    ) -> None:
        self._fuel_cut = fuel_cut if fuel_cut is not None else FuelCutLimit.none()
        self._configuration = configuration
        self._engine = engine
        self._driveline = driveline
        self._accessories = accessories if accessories is not None else AccessoryLoad.none()
        self._engine_inertia = engine_inertia if engine_inertia is not None else EngineInertia.none()
        self._converter = converter
        # The minimum speed of locked gears belongs to the converter model: without one, first gear
        # is the only way to drive slowly and the old rule (at or above idle speed) is kept.
        self._minimum_locked_speed_radps = (
            MINIMUM_LOCKED_GEAR_SPEED_RPM / RPM_PER_RADIAN_PER_SECOND if converter is not None else 0.0
        )

    def build(self, cycle: DriveCycle) -> GearFuelTable:
        configuration, engine = self._configuration, self._engine
        step_s = np.diff(cycle.time_s)
        mean_speed = 0.5 * (cycle.speed_mps[1:] + cycle.speed_mps[:-1])
        acceleration = np.diff(cycle.speed_mps) / step_s
        mean_grade = None if cycle.grade is None else 0.5 * (cycle.grade[1:] + cycle.grade[:-1])
        demand = self._demand(step_s, cycle.time_s[:-1] + 0.5 * step_s, mean_speed, acceleration, mean_grade, True)
        engine_speed, engine_torque, feasible = self._operating_points(demand)
        impossible = np.flatnonzero(~feasible.any(axis=1))
        if impossible.size:
            first = int(impossible[0])
            raise InfeasibleDriveError(
                f"{configuration.definition.display_name} cannot follow '{cycle.name}' in any gear during "
                f"{impossible.size} second(s); first at t={cycle.time_s[first]:.0f} s"
            )
        return GearFuelTable(
            start_time_s=cycle.time_s[:-1].copy(),
            step_s=demand.step_s,
            distance_m=demand.mean_speed * demand.step_s,
            fuel_rate_gps=self._fuel_rate(demand, engine_speed, engine_torque, feasible),
            feasible=feasible,
            engine_speed_radps=engine_speed,
            engine_torque_nm=engine_torque,
        )

    def cheapest_fuel_rate_gps(
        self, mean_speed_mps: np.ndarray, acceleration_mps2: np.ndarray, grade: np.ndarray
    ) -> np.ndarray:
        """Fuel rate in the cheapest usable gear for unrelated driving states (infinite where no gear can do it).

        Each entry is one moment of driving: a speed, an acceleration and a
        slope. The entries are not a sequence, so the small torque that speeds
        up the engine while the converter slips is left out. Used to plan a
        speed profile; the plan's fuel is then computed with `build`.
        """
        return self.gear_fuel_rates_gps(mean_speed_mps, acceleration_mps2, grade).min(axis=1)

    def gear_fuel_rates_gps(
        self, mean_speed_mps: np.ndarray, acceleration_mps2: np.ndarray, grade: np.ndarray
    ) -> np.ndarray:
        """Fuel rate [state, gear] for unrelated driving states; infinite in gears that cannot be used."""
        size = mean_speed_mps.size
        demand = self._demand(
            np.ones(size), np.arange(size, dtype=float), mean_speed_mps, acceleration_mps2, grade, False
        )
        engine_speed, engine_torque, feasible = self._operating_points(demand)
        return self._fuel_rate(demand, engine_speed, engine_torque, feasible)

    def _demand(
        self,
        step_s: np.ndarray,
        mid_time_s: np.ndarray,
        mean_speed: np.ndarray,
        acceleration: np.ndarray,
        mean_grade: np.ndarray | None,
        sequential: bool,
    ) -> "_DriveDemand":
        configuration = self._configuration
        if mean_grade is None:
            slope_force = np.zeros(step_s.size)
        else:
            # Weight component along the road: m * g * sin(slope angle).
            slope_force = (
                configuration.test_mass_kg * STANDARD_GRAVITY_MPS2 * mean_grade / np.sqrt(1.0 + mean_grade**2)
            )
        return _DriveDemand(
            step_s=step_s,
            mid_time_s=mid_time_s,
            mean_speed=mean_speed,
            acceleration=acceleration,
            wheel_force=(
                configuration.road_load_a_n
                + configuration.road_load_b_n_per_mps * mean_speed
                + configuration.road_load_c_n_per_mps2 * mean_speed**2
                + configuration.test_mass_kg * acceleration
                + slope_force
            ),
            standing=mean_speed == 0.0,
            idle_speed=self._engine.idle_speed_by_vehicle_speed.at(mean_speed),
            accessory_power=self._accessories.engine_power_w(step_s.size),
            sequential=sequential,
        )

    def _operating_points(self, demand: "_DriveDemand") -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Engine speed, engine torque and usability of every gear in every interval."""
        configuration, engine = self._configuration, self._engine
        step_s = demand.step_s
        gear_count = configuration.definition.gear_count
        shape = (step_s.size, gear_count)
        engine_speed = np.empty(shape)
        engine_torque = np.empty(shape)
        feasible = np.empty(shape, dtype=bool)
        for gear_index in range(gear_count):
            if self._converter is not None and gear_index < OPEN_CONVERTER_GEAR_COUNT:
                speed, demanded, usable = self._open_converter_gear(gear_index, demand, self._converter)
            else:
                speed, demanded, usable = self._locked_gear(gear_index, demand)
            torque = np.maximum(demanded, engine.closed_throttle_torque.at(speed))
            usable &= speed <= engine.maximum_speed_radps
            usable &= torque <= engine.full_throttle_torque.at(speed)
            engine_speed[:, gear_index] = speed
            engine_torque[:, gear_index] = torque
            feasible[:, gear_index] = usable
        return engine_speed, engine_torque, feasible

    def _speed_per_road_speed(self, gear_index: int) -> float:
        """Engine (or turbine) rad/s per m/s of road speed in a gear, without slip."""
        return float(self._configuration.engine_speed_rpm(1.0, gear_index + 1)) / RPM_PER_RADIAN_PER_SECOND

    def _locked_gear(self, gear_index: int, demand: _DriveDemand) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Engine speed, demanded torque and usability with the engine tied to the wheels."""
        speed_per_road_speed = self._speed_per_road_speed(gear_index)
        wheel_driven_speed = speed_per_road_speed * demand.mean_speed
        first_gear_without_converter = gear_index == 0 and self._converter is None
        if first_gear_without_converter:
            speed = np.maximum(wheel_driven_speed, demand.idle_speed)
            usable = np.ones(demand.step_s.size, dtype=bool)
        else:
            usable = wheel_driven_speed >= np.maximum(demand.idle_speed, self._minimum_locked_speed_radps)
            speed = np.where(wheel_driven_speed >= demand.idle_speed, wheel_driven_speed, demand.idle_speed)
        wheel_power = demand.wheel_force * demand.mean_speed
        demanded = self._driveline.engine_torque_nm(gear_index, wheel_power / speed, speed)
        demanded = np.where(demand.standing, self._driveline.standstill_torque_nm(speed), demanded)
        # The engine's own rotating mass speeds up with the vehicle while the wheels drive its speed.
        inertia_torque = np.where(
            wheel_driven_speed >= demand.idle_speed,
            self._engine_inertia.inertia_kgm2 * speed_per_road_speed * demand.acceleration,
            0.0,
        )
        demanded = demanded + demand.accessory_power / speed + inertia_torque
        if first_gear_without_converter:
            self._raise_launch_speed(wheel_power, demand, inertia_torque, speed, demanded)
        return speed, demanded, usable

    def _open_converter_gear(
        self, gear_index: int, demand: _DriveDemand, converter: TorqueConverter
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Engine speed, demanded torque and usability with a slipping torque converter."""
        speed_per_road_speed = self._speed_per_road_speed(gear_index)
        turbine_speed = speed_per_road_speed * demand.mean_speed
        turbine_torque = self._driveline.engine_torque_nm(
            gear_index, demand.wheel_force / speed_per_road_speed, turbine_speed
        )
        # Default: the wheels push the engine. Locked if that keeps the engine above idle, else it idles freely.
        above_idle = turbine_speed >= demand.idle_speed
        speed = np.where(above_idle, turbine_speed, demand.idle_speed)
        converter_torque = np.where(above_idle, turbine_torque, 0.0)
        driving = (turbine_torque > 0.0) & ~demand.standing
        if driving.any():
            speed[driving], converter_torque[driving] = converter.engine_point(
                turbine_speed[driving], turbine_torque[driving], demand.idle_speed[driving]
            )
        if gear_index == 0:
            converter_torque = np.where(
                demand.standing, self._driveline.standstill_torque_nm(demand.idle_speed), converter_torque
            )
            usable = np.ones(demand.step_s.size, dtype=bool)
        else:
            usable = ~demand.standing
        if demand.sequential and speed.size > 1:
            engine_acceleration = np.gradient(speed, demand.mid_time_s)
        else:
            engine_acceleration = np.zeros(speed.shape)
        demanded = (
            converter_torque
            + demand.accessory_power / speed
            + self._engine_inertia.inertia_kgm2 * engine_acceleration
        )
        return speed, demanded, usable

    def _raise_launch_speed(
        self,
        wheel_power: np.ndarray,
        demand: _DriveDemand,
        inertia_torque: np.ndarray,
        speed: np.ndarray,
        demanded: np.ndarray,
    ) -> None:
        """Let the engine rev up in first gear when it cannot give the torque at its current speed.

        Used only when no torque converter characteristic is given. Where first
        gear needs more torque than the engine has, the engine speed is raised,
        in small steps, to the lowest speed at which it can deliver the
        required power. `speed` and `demanded` are updated in place.
        """
        engine = self._engine
        short = np.flatnonzero(~demand.standing & (demanded > engine.full_throttle_torque.at(speed)))
        for interval in short:
            candidates = np.arange(speed[interval], engine.maximum_speed_radps, LAUNCH_SPEED_SEARCH_STEP_RADPS)
            if candidates.size == 0:
                continue
            needed = (
                self._driveline.engine_torque_nm(0, wheel_power[interval] / candidates, candidates)
                + demand.accessory_power[interval] / candidates
                + inertia_torque[interval]
            )
            enough = np.flatnonzero(needed <= engine.full_throttle_torque.at(candidates))
            if enough.size:
                speed[interval] = candidates[enough[0]]
                demanded[interval] = needed[enough[0]]

    def _fuel_rate(
        self, demand: _DriveDemand, engine_speed: np.ndarray, engine_torque: np.ndarray, feasible: np.ndarray
    ) -> np.ndarray:
        """Fuel rate [interval, gear] from the engine map; infinite in gears that cannot be used."""
        fuel_rate = self._engine.fuel_rate_gps(engine_speed, engine_torque)
        # Below the fuel-cut speed a moving car burns at least what it burns standing still.
        idle_torque = self._driveline.standstill_torque_nm(demand.idle_speed) + demand.accessory_power / demand.idle_speed
        idle_fuel_rate = self._engine.fuel_rate_gps(demand.idle_speed, idle_torque)
        no_cut = self._fuel_cut.applies(demand.mean_speed)
        fuel_rate = np.where(no_cut[:, None], np.maximum(fuel_rate, idle_fuel_rate[:, None]), fuel_rate)
        return np.where(feasible, fuel_rate, np.inf)
