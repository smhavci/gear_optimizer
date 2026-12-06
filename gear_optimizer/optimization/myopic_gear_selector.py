"""Gear selection that respects the shift rules but looks only at the current second."""

import numpy as np

from gear_optimizer.errors import InfeasibleDriveError
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.powertrain.gear_fuel_table import GearFuelTable
from gear_optimizer.powertrain.gear_plan import GearPlan


class MyopicGearSelector:
    """Each second: stay, or move to the gear that is cheapest right now.

    It changes gear only when the rules allow it and the change pays for its
    penalty within the current second. Unlike dynamic programming it cannot
    see what comes next, so it serves as the "no look-ahead" baseline under
    identical rules. Ties go to the higher gear.
    """

    def __init__(self, rules: ShiftRules) -> None:
        self._rules = rules

    def select(self, table: GearFuelTable) -> GearPlan:
        stage_cost = np.where(table.feasible, table.fuel_rate_gps * table.step_s[:, None], np.inf)
        chosen = np.empty(table.interval_count, dtype=int)
        chosen[0] = self._cheapest(stage_cost[0])
        held = self._rules.minimum_dwell_s  # the time held before the drive is unknown: first change is free
        for interval in range(1, table.interval_count):
            current = chosen[interval - 1]
            usable = bool(table.feasible[interval, current])
            best = self._cheapest(stage_cost[interval])
            worth_it = stage_cost[interval, best] + self._rules.shift_penalty_g < stage_cost[interval, current]
            if best != current and self._rules.may_shift(held, usable) and (worth_it or not usable):
                chosen[interval] = best
                held = 1
            elif usable:
                chosen[interval] = current
                held += 1
            else:
                raise InfeasibleDriveError("The current gear cannot be used and no other gear is available")
        return GearPlan(table=table, gear_numbers=chosen + 1)

    @staticmethod
    def _cheapest(costs: np.ndarray) -> int:
        if not np.isfinite(costs).any():
            raise InfeasibleDriveError("No gear can be used in one of the seconds of the drive")
        return int(costs.size - 1 - np.argmin(costs[::-1]))
