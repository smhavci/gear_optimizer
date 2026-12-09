"""Chooses the speed along a drive that burns the least fuel without arriving later."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError
from gear_optimizer.optimization.planned_drive_sampler import PlannedDriveSampler
from gear_optimizer.powertrain.cheapest_fuel_rate_map import CheapestFuelRateMap
from gear_optimizer.routes.acceleration_envelope import AccelerationEnvelope

SPEED_LEVELS = 21
CEILING_SPEED_LEVELS = 31
TIME_PRICE_SEARCH_STEPS = 30
# Coarse-to-fine corridor refinement: narrows the speed grid around the previous pass's
# optimal path, achieving ~11x finer effective speed resolution at <2x the DP cost.
DEFAULT_REFINEMENT_PASSES = 2
REFINEMENT_LEVELS = (21, 15)
CORRIDOR_HALF_WIDTH_STEPS = 2.5
# Cost of a move the vehicle model calls impossible on the reference drive itself (see `_stage_costs`).
UNDRIVABLE_REFERENCE_COST_G = 1.0e6


@dataclass(frozen=True)
class _Stretch:
    """One piece of the reference drive between two samples at rest.

    A piece that moves holds the reference speed at each of its samples and
    the distance between them; a second of standing holds neither.
    """

    first_sample: int
    last_sample: int
    node_reference_speed: np.ndarray | None
    step_m: np.ndarray | None


class SpeedProfileOptimizer:
    """Dynamic programming over distance for the speed profile of a known drive.

    The reference drive is cut at its stops. The places the reference passes
    at each of its seconds are the decision points; at each the car may run
    at one of 21 speeds between (1 - band) and (1 + band) times the reference
    speed at that place, so it never strays far from the traffic or the
    road's limits and still stops where the reference stops. The middle
    speed at every point is the reference drive itself. A move between two
    points costs the fuel of the cheapest gear plus a price on its duration;
    the price is raised until the whole drive takes no longer than the
    reference. Moves that accelerate or brake harder than the envelope are
    excluded, except the reference's own. Standing time is copied unchanged.

    With `reference_is_ceiling` the reference speed is a limit that may not
    be exceeded (a drive that already runs at the road's limits): the 31
    speeds then lie between (1 - band) and 1 times the reference, and the
    plan may take `allowed_delay_share` longer than the reference, since it
    cannot be both never faster and as quick.

    With `refinement_passes > 0`, the optimizer runs a coarse-to-fine
    multi-resolution corridor DP: each pass builds a local speed corridor
    around the previous pass's optimal trajectory (explicitly preserving the
    previous solution as a feasible candidate) and re-solves with warm-started
    Lagrangian time-price search.

    The result is a new one-second drive sampled while preserving the
    acceleration envelope and (under a ceiling) the speed limit. Its fuel and
    gears are then worked out with the full vehicle model like for any other
    drive.
    """

    def __init__(
        self,
        envelope: AccelerationEnvelope,
        speed_band: float = 0.10,
        reference_is_ceiling: bool = False,
        allowed_delay_share: float = 0.0,
        speed_levels: int | None = None,
        refinement_passes: int = DEFAULT_REFINEMENT_PASSES,
    ) -> None:
        if not 0.0 < speed_band < 1.0 or (not reference_is_ceiling and speed_band >= 0.5):
            raise DataValidationError("Speed band must be a share between 0 and 0.5 (below 1 under a ceiling)")
        if speed_levels is None:
            speed_levels = CEILING_SPEED_LEVELS if reference_is_ceiling else SPEED_LEVELS
        # Odd, so that the reference speed itself is one of the levels of a band; int8 bookkeeping caps the count.
        if not 3 <= speed_levels <= 127 or speed_levels % 2 == 0:
            raise DataValidationError("The number of speed levels must be odd and between 3 and 127")
        if not 0.0 <= allowed_delay_share <= 1.0:
            raise DataValidationError("Allowed delay must be a share of the travel time between 0 and 1")
        if refinement_passes < 0:
            raise DataValidationError("Refinement passes must be non-negative")
        self._envelope = envelope
        self._reference_is_ceiling = reference_is_ceiling
        if reference_is_ceiling:
            # The reference already runs at the road's limits: the plan may only be slower, down to (1 - band).
            self._factors = np.linspace(1.0 - speed_band, 1.0, speed_levels)
            self._reference_level = speed_levels - 1
        else:
            self._factors = np.linspace(1.0 - speed_band, 1.0 + speed_band, speed_levels)
            self._reference_level = speed_levels // 2
        self.speed_band = speed_band
        self._time_price_search_steps = TIME_PRICE_SEARCH_STEPS
        self.allowed_delay_share = allowed_delay_share
        self._refinement_passes = refinement_passes

    def optimize(self, reference: DriveCycle, fuel_map: CheapestFuelRateMap) -> DriveCycle:
        speed = reference.speed_mps
        if speed[0] != 0.0 or speed[-1] != 0.0:
            raise DataValidationError(f"{reference.name}: the drive must start and end at rest")
        position = np.concatenate([[0.0], np.cumsum(0.5 * (speed[1:] + speed[:-1]))])
        stretches = self._stretches(speed, position)
        planned = [stretch for stretch in stretches if stretch.node_reference_speed is not None]
        if not planned:
            return reference
        stages = sum(stretch.step_m.size for stretch in planned if stretch.step_m is not None)
        node_factors = np.broadcast_to(self._factors[None, :], (stages + 1, self._factors.size)).copy()
        fallback = np.full(stages + 1, self._reference_level, dtype=int)
        fuel_g, duration_s = self._stage_costs(reference, position, planned, fuel_map, node_factors, fallback)
        target_s = float(sum(stretch.last_sample - stretch.first_sample for stretch in planned))
        # A hair of slack: the reference's own durations add up to its travel time only to rounding.
        target_s *= 1.0 + self.allowed_delay_share + 1e-9
        choice, time_price = self._within_time(fuel_g, duration_s, target_s)
        chosen_factors = node_factors[np.arange(stages + 1), choice]
        chosen_duration = duration_s[np.arange(stages), choice[:-1], choice[1:]]
        chosen_fuel = self._path_fuel(fuel_g, choice)

        # Skip refinement when the reference ceiling leaves zero time slack (unique feasible path).
        passes = 0 if (self._reference_is_ceiling and self.allowed_delay_share == 0.0) else self._refinement_passes
        current_step = float(self._factors[1] - self._factors[0])
        for pass_index in range(passes):
            levels_count = REFINEMENT_LEVELS[min(pass_index, len(REFINEMENT_LEVELS) - 1)]
            half_width = CORRIDOR_HALF_WIDTH_STEPS * current_step
            fine_factors, fine_fallback = self._corridor_grid(chosen_factors, half_width, levels_count)
            fine_fuel, fine_duration = self._stage_costs(
                reference, position, planned, fuel_map, fine_factors, fine_fallback
            )
            fine_choice, fine_price = self._within_time(fine_fuel, fine_duration, target_s, initial_price=time_price)
            candidate_fuel = self._path_fuel(fine_fuel, fine_choice)
            if candidate_fuel <= chosen_fuel + 1e-6:
                chosen_factors = fine_factors[np.arange(stages + 1), fine_choice]
                chosen_duration = fine_duration[np.arange(stages), fine_choice[:-1], fine_choice[1:]]
                chosen_fuel = candidate_fuel
                time_price = fine_price
            current_step = min(2.0 * half_width, float(self._factors[-1] - self._factors[0])) / (levels_count - 1)

        return self._to_drive(reference, stretches, chosen_factors, chosen_duration)

    def _corridor_grid(
        self, center: np.ndarray, half_width: float, levels_count: int
    ) -> tuple[np.ndarray, np.ndarray]:
        """Build a local [nodes, levels_count] factor corridor around `center`, preserving `center` exactly."""
        f_min, f_max = float(self._factors[0]), float(self._factors[-1])
        span = min(2.0 * half_width, f_max - f_min)
        low = np.clip(center - 0.5 * span, f_min, f_max - span)
        offsets = np.linspace(0.0, 1.0, levels_count)[None, :]
        grid = low[:, None] + span * offsets
        nearest = np.argmin(np.abs(grid - center[:, None]), axis=1)
        grid[np.arange(center.size), nearest] = center
        return grid, nearest

    @staticmethod
    def _path_fuel(fuel_g: np.ndarray, choice: np.ndarray) -> float:
        stage_fuel = fuel_g[np.arange(fuel_g.shape[0]), choice[:-1], choice[1:]]
        if stage_fuel.ndim == 2:
            return float(np.min(stage_fuel, axis=1).sum())
        return float(stage_fuel.sum())

    def _stretches(self, speed: np.ndarray, position: np.ndarray) -> list[_Stretch]:
        stops = np.flatnonzero(speed == 0.0)
        stretches = []
        for first, last in zip(stops[:-1], stops[1:]):
            if last == first + 1:
                stretches.append(_Stretch(int(first), int(last), None, None))
                continue
            stretches.append(
                _Stretch(int(first), int(last), speed[first : last + 1].copy(), np.diff(position[first : last + 1]))
            )
        return stretches

    def _stage_costs(
        self,
        reference: DriveCycle,
        position: np.ndarray,
        planned: list[_Stretch],
        fuel_map: CheapestFuelRateMap,
        node_factors: np.ndarray | None = None,
        fallback: np.ndarray | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Fuel (g) and duration (s) of every move [stage, speed level before, speed level after]."""
        before = np.concatenate([stretch.node_reference_speed[:-1] for stretch in planned])
        after = np.concatenate([stretch.node_reference_speed[1:] for stretch in planned])
        step = np.concatenate([stretch.step_m for stretch in planned])
        start = np.concatenate([position[stretch.first_sample : stretch.last_sample] for stretch in planned])
        grade = PlannedDriveSampler.grade_at(reference, start + 0.5 * step)
        if grade is None:
            grade = np.zeros(step.size)
        if node_factors is None:
            node_factors = np.broadcast_to(self._factors[None, :], (before.size + 1, self._factors.size))
        if fallback is None:
            fallback = np.full(before.size + 1, self._reference_level, dtype=int)
        levels_count = node_factors.shape[1]
        fuel = None
        duration = np.empty((before.size, levels_count, levels_count))
        for low in range(0, before.size, 2000):
            high = min(low + 2000, before.size)
            rows = slice(low, high)
            speed_before = before[rows, None, None] * node_factors[low:high, :, None]
            speed_after = after[rows, None, None] * node_factors[low + 1 : high + 1, None, :]
            mean_speed = 0.5 * (speed_before + speed_after)
            acceleration = (speed_after**2 - speed_before**2) / (2.0 * step[rows, None, None])
            seconds = step[rows, None, None] / mean_speed
            allowed = (acceleration <= self._envelope.maximum_acceleration_mps2(mean_speed)) & (
                acceleration >= -self._envelope.maximum_braking_mps2
            )
            cost = self._move_fuel(
                fuel_map,
                mean_speed,
                acceleration,
                grade[rows],
                seconds,
                allowed,
                fallback[low:high],
                fallback[low + 1 : high + 1],
            )
            if fuel is None:
                fuel = np.empty((before.size, *cost.shape[1:]), dtype=cost.dtype)
            fuel[rows] = cost
            duration[rows] = seconds
        if fuel is None:
            raise DataValidationError(f"{reference.name}: nothing to plan")
        return fuel, duration

    def _move_fuel(
        self,
        fuel_map: CheapestFuelRateMap,
        mean_speed: np.ndarray,
        acceleration: np.ndarray,
        grade: np.ndarray,
        seconds: np.ndarray,
        allowed: np.ndarray,
        fallback_before: np.ndarray,
        fallback_after: np.ndarray,
    ) -> np.ndarray:
        """Fuel (g) of the moves [stage, level before, level after] of some stages; infinite where barred."""
        row_index = np.arange(mean_speed.shape[0])
        rate = fuel_map.rate_gps(mean_speed, acceleration, grade[:, None, None])
        cost = np.where(allowed, rate * seconds, np.inf)
        # The fallback (reference or previous-pass) moves are always allowed; where the grid is too cautious ask directly.
        own_speed = mean_speed[row_index, fallback_before, fallback_after]
        own_accel = acceleration[row_index, fallback_before, fallback_after]
        own = fuel_map.rate_gps(own_speed, own_accel, grade)
        unknown = ~np.isfinite(own)
        if unknown.any():
            own[unknown] = fuel_map.exact_rate_gps(own_speed[unknown], own_accel[unknown], grade[unknown])
        own_cost = own * seconds[row_index, fallback_before, fallback_after]
        cost[row_index, fallback_before, fallback_after] = np.where(
            np.isfinite(own_cost), own_cost, UNDRIVABLE_REFERENCE_COST_G
        )
        return cost

    def _within_time(
        self,
        fuel_g: np.ndarray,
        duration_s: np.ndarray,
        target_s: float,
        initial_price: float | None = None,
    ) -> tuple[np.ndarray, float]:
        """Speed level at every boundary and Lagrange time price for the lowest price that does not arrive late."""
        if initial_price is None or initial_price <= 0.0:
            choice, total = self._plan(fuel_g, duration_s, 0.0)
            if total <= target_s:
                return choice, 0.0
            low, high = 0.0, 0.1
            best = None
            for _ in range(40):
                choice, total = self._plan(fuel_g, duration_s, high)
                if total <= target_s:
                    best = choice
                    break
                low, high = high, 2.0 * high
            if best is None:
                raise DataValidationError("Speed plan cannot keep the reference travel time inside the speed band")
            search_steps = self._time_price_search_steps
        else:
            # Warm-start bracket around the previous pass's Lagrange multiplier.
            low = 0.5 * initial_price
            high = 2.0 * initial_price
            best = None
            for _ in range(25):
                choice, total = self._plan(fuel_g, duration_s, low)
                if total > target_s:
                    break
                best, high = choice, low
                low = 0.0 if low < 1e-9 else 0.5 * low
                if low == 0.0:
                    c0, t0 = self._plan(fuel_g, duration_s, 0.0)
                    if t0 <= target_s:
                        return c0, 0.0
                    break
            if best is None:
                for _ in range(30):
                    choice, total = self._plan(fuel_g, duration_s, high)
                    if total <= target_s:
                        best = choice
                        break
                    low, high = high, 2.0 * high
            if best is None:
                raise DataValidationError("Speed plan cannot keep the reference travel time inside the speed band")
            search_steps = max(12, self._time_price_search_steps - 6)
        for _ in range(search_steps):
            price = 0.5 * (low + high)
            choice, total = self._plan(fuel_g, duration_s, price)
            if total <= target_s:
                best, high = choice, price
            else:
                low = price
        return best, high

    @staticmethod
    def _plan(fuel_g: np.ndarray, duration_s: np.ndarray, time_price_gps: float) -> tuple[np.ndarray, float]:
        """Cheapest sequence of speed levels for one time price; returns levels at stage ends and total time."""
        stages, levels_count = fuel_g.shape[0], fuel_g.shape[1]
        cost = fuel_g + time_price_gps * duration_s
        best_so_far = np.zeros(levels_count)
        came_from = np.empty((stages, levels_count), dtype=np.int8)
        for stage in range(stages):
            through = best_so_far[:, None] + cost[stage]
            came_from[stage] = np.argmin(through, axis=0)
            best_so_far = through[came_from[stage], np.arange(levels_count)]
        if not np.isfinite(best_so_far.min()):
            raise DataValidationError("Speed plan found no drivable sequence of moves")
        levels = np.empty(stages + 1, dtype=int)
        levels[stages] = int(np.argmin(best_so_far))
        for stage in range(stages - 1, -1, -1):
            levels[stage] = came_from[stage, levels[stage + 1]]
        total = float(duration_s[np.arange(stages), levels[:-1], levels[1:]].sum())
        return levels, total

    def _to_drive(
        self,
        reference: DriveCycle,
        stretches: list[_Stretch],
        chosen_factors: np.ndarray,
        chosen_duration_s: np.ndarray,
    ) -> DriveCycle:
        """Join copied and re-planned pieces on one clock and sample the speed every second."""
        times, speeds = [0.0], [0.0]
        stage = 0
        for stretch in stretches:
            if stretch.node_reference_speed is None:
                for sample in range(stretch.first_sample + 1, stretch.last_sample + 1):
                    times.append(times[-1] + 1.0)
                    speeds.append(float(reference.speed_mps[sample]))
                continue
            for node in range(1, stretch.node_reference_speed.size):
                times.append(times[-1] + float(chosen_duration_s[stage]))
                speeds.append(float(stretch.node_reference_speed[node] * chosen_factors[stage + 1]))
                stage += 1
        return PlannedDriveSampler().sample(
            f"{reference.name}, planned speed",
            np.asarray(times),
            np.asarray(speeds),
            reference,
            envelope=self._envelope,
            speed_ceiling_reference=reference if self._reference_is_ceiling else None,
        )
