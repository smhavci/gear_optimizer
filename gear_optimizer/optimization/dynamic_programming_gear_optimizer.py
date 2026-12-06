"""Finds the gear plan with the least fuel over a whole drive by dynamic programming."""

import numpy as np

from gear_optimizer.errors import InfeasibleDriveError
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.powertrain.gear_fuel_table import GearFuelTable
from gear_optimizer.powertrain.gear_plan import GearPlan


class DynamicProgrammingGearOptimizer:
    """Globally optimal gear selection under the shift rules.

    Stages are the one-second intervals of the drive. The state is the pair
    (gear, seconds already held in it, counted up to the minimum dwell). The
    cost of a stage is the fuel the gear burns in that second, plus the shift
    penalty when the gear differs from the previous one. A forward pass keeps,
    for every state, the cheapest way to reach it (Bellman's principle); a
    backward pass reads the best plan off the stored decisions.

    Because the whole drive is known in advance, the result is the best any
    method can achieve under the same rules: no other plan that respects the
    rules has a lower penalized cost. The time held before the drive starts is
    unknown, so the first gear change is not bound by the minimum dwell.
    """

    def __init__(self, rules: ShiftRules) -> None:
        self._rules = rules

    def optimize(self, table: GearFuelTable) -> GearPlan:
        dwell_limit = self._rules.minimum_dwell_s
        penalty = self._rules.shift_penalty_g
        intervals, gears = table.interval_count, table.gear_count
        step_limit = self._rules.maximum_gear_step if self._rules.maximum_gear_step is not None else gears
        stage_cost = np.where(table.feasible, table.fuel_rate_gps * table.step_s[:, None], np.inf)

        # cost[g, d]: cheapest cost of being in gear g having held it d+1 seconds (capped at the dwell limit).
        cost = np.full((gears, dwell_limit), np.inf)
        cost[:, dwell_limit - 1] = stage_cost[0]
        previous_gear = np.zeros((intervals, gears, dwell_limit), dtype=np.int16)
        previous_dwell = np.zeros((intervals, gears, dwell_limit), dtype=np.int16)
        gear_index = np.arange(gears)
        for interval in range(1, intervals):
            new_cost = np.full((gears, dwell_limit), np.inf)
            # Staying in the gear: the dwell counter moves up by one, stopping at the limit.
            for dwell in range(dwell_limit):
                target = min(dwell + 1, dwell_limit - 1)
                better = cost[:, dwell] < new_cost[:, target]
                new_cost[better, target] = cost[better, dwell]
                previous_gear[interval, better, target] = gear_index[better]
                previous_dwell[interval, better, target] = dwell
            # Changing gear: allowed from a gear held long enough, or from one that cannot be used any more;
            # only to gears within the step limit, unless the gear left cannot be used any more.
            allowed = np.zeros((gears, dwell_limit), dtype=bool)
            allowed[:, dwell_limit - 1] = True
            allowed[~table.feasible[interval], :] = True
            leaving = np.where(allowed, cost, np.inf)
            best_dwell = np.argmin(leaving, axis=1)
            best_leaving = leaving[gear_index, best_dwell]
            unusable_next = ~table.feasible[interval]
            for gear in range(gears):
                reachable = (gear_index != gear) & (
                    unusable_next | (np.abs(gear_index - gear) <= step_limit)
                )
                others = gear_index[reachable]
                source = others[np.argmin(best_leaving[others])] if others.size else gear
                arrival = best_leaving[source] + penalty
                if others.size and arrival < new_cost[gear, 0]:
                    new_cost[gear, 0] = arrival
                    previous_gear[interval, gear, 0] = source
                    previous_dwell[interval, gear, 0] = best_dwell[source]
            cost = new_cost + stage_cost[interval][:, None]

        if not np.isfinite(cost).any():
            raise InfeasibleDriveError("No gear plan can follow this drive under the shift rules")
        gear, dwell = np.unravel_index(int(np.argmin(cost)), cost.shape)
        chosen = np.empty(intervals, dtype=int)
        for interval in range(intervals - 1, -1, -1):
            chosen[interval] = gear
            if interval > 0:
                gear, dwell = (
                    int(previous_gear[interval, gear, dwell]),
                    int(previous_dwell[interval, gear, dwell]),
                )
        return GearPlan(table=table, gear_numbers=chosen + 1)
