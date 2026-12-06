"""Gear selection that looks at one second at a time."""

import numpy as np

from gear_optimizer.powertrain.gear_fuel_table import GearFuelTable
from gear_optimizer.powertrain.gear_plan import GearPlan


class CheapestGearSelector:
    """Picks, in every second, the feasible gear with the lowest fuel rate.

    It ignores how often it shifts, so its total fuel is the lowest any gear
    plan can reach on the same table; ties go to the higher gear.
    """

    def select(self, table: GearFuelTable) -> GearPlan:
        reversed_rates = table.fuel_rate_gps[:, ::-1]
        highest_cheapest = table.gear_count - 1 - np.argmin(reversed_rates, axis=1)
        return GearPlan(table=table, gear_numbers=highest_cheapest + 1)
