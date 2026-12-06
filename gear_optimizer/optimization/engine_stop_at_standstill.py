"""Fuel of a gear plan when the engine is switched off while the car stands."""

import numpy as np

from gear_optimizer.errors import DataValidationError
from gear_optimizer.powertrain.gear_plan import GearPlan

# Restarting a warm engine costs about as much fuel as idling for this long: Argonne National Laboratory,
# Gaines, Rask and Keller (2012), measured on one 2011 Ford Fusion 2.5 L at 21 C (see data/sources.md, 3l).
RESTART_COST_IDLE_S = 10.0


class EngineStopAtStandstill:
    """What a plan would burn if the engine did not idle through its stops.

    A stop is a run of seconds in which the car does not move. With the
    engine off the stop burns nothing, and the restart at its end costs the
    fuel of `restart_cost_idle_s` seconds of idling at that stop's own idle
    rate. Two decisions are offered: switch off at every stop (needs no
    knowledge of the stop; stops shorter than the restart cost then lose
    fuel), or only at stops that last longer than the restart cost (needs
    to know how long the stop will last).

    This is a supplementary estimate, kept apart from the gear and speed
    results: the restart cost is one measurement on one car, and cabin
    climate, battery charge and starter wear, which keep real systems from
    switching off at every stop, are left out. The stops at the very start
    and end of a drive are treated like any other.
    """

    def __init__(self, restart_cost_idle_s: float = RESTART_COST_IDLE_S) -> None:
        if not np.isfinite(restart_cost_idle_s) or restart_cost_idle_s < 0.0:
            raise DataValidationError("Restart cost must be a finite, non-negative number of idle seconds")
        self.restart_cost_idle_s = restart_cost_idle_s

    def fuel_g(self, plan: GearPlan, only_worthwhile_stops: bool) -> float:
        """Fuel of the whole plan with the engine off at every stop, or only at those worth it."""
        fuel, step_s = plan.fuel_g, plan.table.step_s
        standing = plan.table.distance_m == 0.0
        edges = np.diff(np.concatenate([[0], standing.astype(int), [0]]))
        total = float(fuel.sum())
        for first, end in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
            burned = float(fuel[first:end].sum())
            saved = burned - self.restart_cost_idle_s * burned / float(step_s[first:end].sum())
            if saved > 0.0 or not only_worthwhile_stops:
                total -= saved
        return total
