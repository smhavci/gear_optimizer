"""Chooses the speed along a drive while counting the gear changes each speed would need."""

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.optimization.speed_profile_optimizer import (
    UNDRIVABLE_REFERENCE_COST_G,
    SpeedProfileOptimizer,
    _Stretch,
)
from gear_optimizer.powertrain.gear_fuel_rate_map import GearFuelRateMap
from gear_optimizer.routes.acceleration_envelope import AccelerationEnvelope

# Each search step re-plans the whole drive, which is far heavier with gears; 12 halvings fix the time price to 0.03 %.
TIME_PRICE_SEARCH_STEPS = 12
_STAY = 0


class GearAwareSpeedProfileOptimizer(SpeedProfileOptimizer):
    """`SpeedProfileOptimizer` with the gear as part of the plan.

    The plain optimizer prices every move at the cheapest gear, as if the
    gearbox could be in any gear at any moment. Here the state also holds
    the gear and whether it was just changed, and a plan pays the shift
    penalty and obeys the shift rules, so speeds that would need frequent
    changes lose their apparent advantage.

    The rules are applied per move rather than per second: a move lasts
    about one second, so "hold a gear for N seconds" becomes "for N moves".
    As in the rules themselves, a change is free of the dwell and step
    limits when the current gear cannot do the next move, and the gear is
    free again after every stop. The result is still only a speed profile;
    its gears and fuel are worked out afterwards per second with the exact
    rules, like for any other drive.
    """

    def __init__(
        self,
        envelope: AccelerationEnvelope,
        rules: ShiftRules,
        speed_band: float = 0.10,
        reference_is_ceiling: bool = False,
        allowed_delay_share: float = 0.0,
        refinement_passes: int = 1,
    ) -> None:
        super().__init__(
            envelope, speed_band, reference_is_ceiling, allowed_delay_share, refinement_passes=refinement_passes
        )
        self._rules = rules
        self._time_price_search_steps = TIME_PRICE_SEARCH_STEPS
        self._starts_after_stop = np.zeros(0, dtype=bool)

    def _stage_costs(
        self,
        reference: DriveCycle,
        position: np.ndarray,
        planned: list[_Stretch],
        fuel_map: GearFuelRateMap,
        node_factors: np.ndarray | None = None,
        fallback: np.ndarray | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        fuel, duration = super()._stage_costs(reference, position, planned, fuel_map, node_factors, fallback)
        moves = [stretch.step_m.size for stretch in planned if stretch.step_m is not None]
        self._starts_after_stop = np.zeros(fuel.shape[0], dtype=bool)
        self._starts_after_stop[np.concatenate([[0], np.cumsum(moves)[:-1]])] = True
        return fuel, duration

    def _move_fuel(
        self,
        fuel_map: GearFuelRateMap,
        mean_speed: np.ndarray,
        acceleration: np.ndarray,
        grade: np.ndarray,
        seconds: np.ndarray,
        allowed: np.ndarray,
        fallback_before: np.ndarray,
        fallback_after: np.ndarray,
    ) -> np.ndarray:
        """Fuel (g) of the moves [stage, level before, level after, gear]; infinite where barred."""
        row_index = np.arange(mean_speed.shape[0])
        rate = fuel_map.rates_gps(mean_speed, acceleration, grade[:, None, None])
        cost = np.where(allowed[..., None], rate * seconds[..., None].astype(np.float32), np.inf).astype(np.float32)
        # The fallback (reference or previous-pass) moves are always allowed; where the grid is too cautious ask directly.
        own_speed = mean_speed[row_index, fallback_before, fallback_after]
        own_accel = acceleration[row_index, fallback_before, fallback_after]
        own = fuel_map.rates_gps(own_speed, own_accel, grade)
        unknown = ~np.isfinite(own).any(axis=1)
        if unknown.any():
            own[unknown] = fuel_map.exact_rates_gps(own_speed[unknown], own_accel[unknown], grade[unknown])
        own_cost = own * seconds[row_index, fallback_before, fallback_after, None]
        own_cost[~np.isfinite(own_cost).any(axis=1)] = UNDRIVABLE_REFERENCE_COST_G
        cost[row_index, fallback_before, fallback_after, :] = own_cost
        return cost

    def _plan(self, fuel_g: np.ndarray, duration_s: np.ndarray, time_price_gps: float) -> tuple[np.ndarray, float]:
        """Cheapest sequence of speed levels and gears for one time price; returns levels and total time."""
        stages, levels_count, _, gear_count = fuel_g.shape
        dwell = self._rules.minimum_dwell_s
        reach = self._rules.maximum_gear_step or gear_count - 1
        deltas = [delta for size in range(1, reach + 1) for delta in (size, -size)]
        forced = len(deltas) + 1
        penalty = self._rules.shift_penalty_g
        # State: speed level, gear, and for how many more moves the gear must be held.
        best = np.full((levels_count, gear_count, dwell), np.inf)
        best[:, :, 0] = 0.0
        came_level = np.empty((stages, levels_count, gear_count, dwell), dtype=np.int8)
        came_kind = np.zeros((stages, levels_count, gear_count, dwell), dtype=np.int8)
        stay_hold = np.zeros((stages, levels_count, gear_count), dtype=np.int8)
        least_hold = np.empty((stages, levels_count, gear_count), dtype=np.int8)
        forced_gear = np.empty((stages, levels_count, levels_count), dtype=np.int8)
        before_stop = np.zeros((stages, levels_count), dtype=np.int16)
        for stage in range(stages):
            if self._starts_after_stop[stage]:
                # After a stop the gear is free again.
                flat = best.reshape(levels_count, -1)
                before_stop[stage] = flat.argmin(axis=1)
                best = np.full_like(best, np.inf)
                best[:, :, 0] = flat.min(axis=1)[:, None]
            cost = fuel_g[stage] + time_price_gps * duration_s[stage][:, :, None]
            new = np.full_like(best, np.inf)
            # Keeping the gear: the hold runs down by one move.
            if dwell >= 2:
                stay_hold[stage] = best[:, :, 1] < best[:, :, 0]
                sources = [(0, np.minimum(best[:, :, 0], best[:, :, 1]))]
                sources += [(hold, best[:, :, hold + 1]) for hold in range(1, dwell - 1)]
            else:
                sources = [(0, best[:, :, 0])]
            for hold, source in sources:
                through = source[:, None, :] + cost
                came_level[stage, :, :, hold] = through.argmin(axis=0)
                new[:, :, hold] = through.min(axis=0)
            # Changing gear: allowed once the hold has run out, or at once when the gear cannot do the move.
            candidates = []
            for delta in deltas:
                source = np.full((levels_count, gear_count), np.inf)
                if delta > 0:
                    source[:, delta:] = best[:, :-delta, 0]
                else:
                    source[:, :delta] = best[:, -delta:, 0]
                candidates.append(source[:, None, :] + cost)
            least_hold[stage] = best.argmin(axis=2)
            stuck = np.where(np.isinf(cost), best.min(axis=2)[:, None, :], np.inf)
            forced_gear[stage] = stuck.argmin(axis=2)
            candidates.append(stuck.min(axis=2)[:, :, None] + cost)
            through = (np.stack(candidates) + penalty).reshape(-1, levels_count, gear_count)
            chosen = through.argmin(axis=0)
            shifted = np.take_along_axis(through, chosen[None], axis=0)[0]
            better = shifted < new[:, :, dwell - 1]
            new[:, :, dwell - 1] = np.where(better, shifted, new[:, :, dwell - 1])
            came_level[stage, :, :, dwell - 1] = np.where(
                better, chosen % levels_count, came_level[stage, :, :, dwell - 1]
            )
            came_kind[stage, :, :, dwell - 1] = np.where(better, chosen // levels_count + 1, _STAY)
            best = new
        if not np.isfinite(best.min()):
            raise DataValidationError("Speed plan found no drivable sequence of moves and gears")
        levels = np.empty(stages + 1, dtype=int)
        level, gear, hold = (int(value) for value in np.unravel_index(int(best.argmin()), best.shape))
        levels[stages] = level
        for stage in range(stages - 1, -1, -1):
            kind = int(came_kind[stage, level, gear, hold])
            previous = int(came_level[stage, level, gear, hold])
            if kind == _STAY:
                hold = hold + 1 if hold > 0 else int(stay_hold[stage, previous, gear])
            elif kind == forced:
                gear = int(forced_gear[stage, previous, level])
                hold = int(least_hold[stage, previous, gear])
            else:
                gear, hold = gear - deltas[kind - 1], 0
            level = previous
            if self._starts_after_stop[stage]:
                gear, hold = divmod(int(before_stop[stage, level]), dwell)
            levels[stage] = level
        total = float(duration_s[np.arange(stages), levels[:-1], levels[1:]].sum())
        return levels, total
