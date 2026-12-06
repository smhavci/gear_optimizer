"""A shift schedule of the kind car makers program: keep engine speed and torque in reserve."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.engines.engine_model import EngineModel
from gear_optimizer.errors import DataValidationError, InfeasibleDriveError
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.powertrain.gear_fuel_table import GearFuelTable
from gear_optimizer.powertrain.gear_plan import GearPlan
from gear_optimizer.units import RPM_PER_RADIAN_PER_SECOND
from gear_optimizer.vehicles.vehicle_definition import VehicleDefinition


@dataclass(frozen=True)
class ReserveScheduleSettings:
    """The four thresholds of the schedule.

    Shift up when the next gear would keep the engine at or above
    `upshift_minimum_rpm` and at or below `upshift_load_share` of its
    full-throttle torque. Shift down when the current gear drops below
    `downshift_minimum_rpm` or needs more than `downshift_load_share`.
    """

    upshift_minimum_rpm: float
    downshift_minimum_rpm: float
    upshift_load_share: float
    downshift_load_share: float

    @classmethod
    def for_vehicle(cls, definition: VehicleDefinition) -> "ReserveScheduleSettings":
        fitted = definition.factory_like_schedule
        if fitted is None:
            raise DataValidationError(f"{definition.display_name}: no factory-like shift schedule is defined")
        return cls(
            upshift_minimum_rpm=fitted.upshift_minimum_rpm,
            downshift_minimum_rpm=fitted.downshift_minimum_rpm,
            upshift_load_share=fitted.upshift_load_share,
            downshift_load_share=fitted.downshift_load_share,
        )

    def __post_init__(self) -> None:
        if not 0.0 < self.downshift_minimum_rpm <= self.upshift_minimum_rpm:
            raise DataValidationError("Reserve schedule: need 0 < downshift rpm <= upshift rpm")
        if not 0.0 < self.upshift_load_share <= self.downshift_load_share <= 1.0:
            raise DataValidationError("Reserve schedule: need 0 < upshift load <= downshift load <= 1")


class ReserveShiftSchedule:
    """Rule-based gear selection that imitates a production transmission.

    It never looks at fuel. Like the optimizer it obeys the shift rules (time
    in gear, one gear at a time) and may leave a gear at once when that gear
    cannot be used. Its thresholds are fitted to the gears real cars used in
    the EPA's recordings, so it stands for "what the car does today".
    """

    def __init__(self, engine: EngineModel, rules: ShiftRules, settings: ReserveScheduleSettings) -> None:
        self._engine = engine
        self._rules = rules
        self._settings = settings

    def select(self, table: GearFuelTable) -> GearPlan:
        settings = self._settings
        speed_rpm = table.engine_speed_radps * RPM_PER_RADIAN_PER_SECOND
        full_torque = np.maximum(self._engine.full_throttle_torque.at(table.engine_speed_radps), 1e-9)
        load = table.engine_torque_nm / full_torque
        feasible = table.feasible
        holds = feasible & (speed_rpm >= settings.downshift_minimum_rpm) & (load <= settings.downshift_load_share)
        invites = feasible & (speed_rpm >= settings.upshift_minimum_rpm) & (load <= settings.upshift_load_share)
        top = table.gear_count - 1
        chosen = np.empty(table.interval_count, dtype=int)
        chosen[0] = self._entry_gear(feasible[0], holds[0])
        held = self._rules.minimum_dwell_s  # the time held before the drive is unknown: first change is free
        for interval in range(1, table.interval_count):
            current = chosen[interval - 1]
            usable = bool(feasible[interval, current])
            target = current
            if not usable:
                target = self._entry_gear(feasible[interval], holds[interval])
            elif self._rules.may_shift(held, usable):
                if current < top and invites[interval, current + 1]:
                    target = current + 1
                elif not holds[interval, current] and current > 0 and feasible[interval, current - 1]:
                    target = current - 1
            chosen[interval] = target
            held = held + 1 if target == current else 1
        return GearPlan(table=table, gear_numbers=chosen + 1)

    @staticmethod
    def _entry_gear(feasible: np.ndarray, holds: np.ndarray) -> int:
        """Gear taken when the previous one cannot be used: the highest that holds, else the lowest usable."""
        if holds.any():
            return int(np.flatnonzero(holds)[-1])
        if feasible.any():
            return int(np.flatnonzero(feasible)[0])
        raise InfeasibleDriveError("No gear can be used in one of the seconds of the drive")
