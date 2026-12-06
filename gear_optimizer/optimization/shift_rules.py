"""The limits every gear selection method has to respect when it changes gear."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.errors import DataValidationError
from gear_optimizer.powertrain.gear_fuel_table import GearFuelTable
from gear_optimizer.powertrain.gear_plan import GearPlan


@dataclass(frozen=True)
class ShiftRules:
    """How often a transmission may change gear.

    `minimum_dwell_s`: whole seconds a gear must be held before the next
    change. A change is always allowed, whatever the time held, when the
    current gear cannot be used in the next second (for example when the car
    stops); real transmissions do the same.
    `shift_penalty_g`: grams of fuel charged for every change when plans are
    compared. It is a weight that discourages needless shifting, not burned
    fuel, and is never added to the reported consumption.
    """

    minimum_dwell_s: int = 1
    shift_penalty_g: float = 0.0

    def __post_init__(self) -> None:
        if isinstance(self.minimum_dwell_s, bool) or not isinstance(self.minimum_dwell_s, int):
            raise DataValidationError("Shift rules: minimum dwell must be a whole number of seconds")
        if self.minimum_dwell_s < 1:
            raise DataValidationError("Shift rules: minimum dwell must be at least 1 s")
        if not np.isfinite(self.shift_penalty_g) or self.shift_penalty_g < 0.0:
            raise DataValidationError("Shift rules: shift penalty must be finite and not negative")

    def may_shift(self, seconds_in_gear: int, current_gear_usable_next: bool) -> bool:
        return seconds_in_gear >= self.minimum_dwell_s or not current_gear_usable_next

    def violations(self, plan: GearPlan) -> int:
        """Number of gear changes in a plan that the rules do not allow."""
        table: GearFuelTable = plan.table
        gears = plan.gear_numbers
        held = 1
        dwell_known = False  # the time held before the drive started is unknown, so the first change is free
        count = 0
        for interval in range(1, gears.size):
            if gears[interval] == gears[interval - 1]:
                held += 1
                continue
            usable = bool(table.feasible[interval, gears[interval - 1] - 1])
            if dwell_known and not self.may_shift(held, usable):
                count += 1
            held = 1
            dwell_known = True
        return count

    def penalized_cost_g(self, plan: GearPlan) -> float:
        """Fuel of the plan plus the penalty for each of its gear changes."""
        return float(plan.fuel_g.sum()) + self.shift_penalty_g * plan.shift_count
