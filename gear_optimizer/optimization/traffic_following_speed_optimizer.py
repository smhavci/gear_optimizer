"""Chooses the speed of a car that follows a known vehicle through traffic with the least fuel."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError
from gear_optimizer.optimization.planned_drive_sampler import PlannedDriveSampler
from gear_optimizer.powertrain.cheapest_fuel_rate_map import CheapestFuelRateMap

SPEED_STEP_MPS = 0.5
LAG_STEP_S = 0.25
# Decision points closer together than this are merged; also how far ahead of the leader rounding may put the car.
MINIMUM_STEP_M = 2.0
IMPOSSIBLE = 1.0e9


@dataclass(frozen=True)
class _Points:
    """Places along the road where the follower's speed is decided.

    `leader_time_s` is when the leader leaves each place (for a place it only
    passes: when it passes); `leader_stand_s` is how long it stood there.
    """

    position_m: np.ndarray
    leader_time_s: np.ndarray
    leader_stand_s: np.ndarray


class TrafficFollowingSpeedOptimizer:
    """Dynamic programming for a car behind a leader whose whole drive is known.

    The given drive is taken as the vehicle in front. The follower may never
    be ahead of it and must pass every place no later than `maximum_lag_s`
    seconds after the leader left it; it therefore arrives at most that much
    later. Inside this window its speed is free: it can let the gap grow
    while the leader sprints and brakes, and roll up to a queue instead of
    stopping in it. It accelerates and brakes no harder than the leader ever
    does and goes no faster than the leader's top speed.

    Decisions are made at the places the leader passed each second (merged
    when closer than 2 m). The state is the follower's speed, in 0.5 m/s
    steps, and its delay behind the leader; a move costs the fuel of the
    cheapest gear. The cost-to-go is worked out backwards on a 0.25 s grid of
    delays and read between grid points, and the drive is then rolled out
    forwards with the exact delay. The result is a one-second drive whose
    fuel is computed with the full vehicle model.
    """

    def __init__(
        self, maximum_lag_s: float, speed_step_mps: float = SPEED_STEP_MPS, lag_step_s: float = LAG_STEP_S
    ) -> None:
        if not 0.0 < maximum_lag_s <= 60.0:
            raise DataValidationError("Largest delay behind the leader must be between 0 and 60 seconds")
        if speed_step_mps <= 0.0 or not 0.0 < lag_step_s <= maximum_lag_s:
            raise DataValidationError("Speed and delay steps must be positive, the delay step within the largest delay")
        self.maximum_lag_s = maximum_lag_s
        self._speed_step_mps = speed_step_mps
        self._lag_step_s = lag_step_s
        self._lag_grid = np.arange(0.0, maximum_lag_s + 0.5 * lag_step_s, lag_step_s)
        # With the whole drive known the delay limit is never broken; subclasses that plan blind may price lateness.
        self._late_penalty_g_per_s: float | None = None

    def optimize(self, leader: DriveCycle, fuel_map: CheapestFuelRateMap) -> DriveCycle:
        points, speeds, fuel_g, seconds, idle_gps = self._prepare(leader, fuel_map)
        cost_to_go = self._cost_to_go(points, fuel_g, seconds, idle_gps)
        if cost_to_go[0][0, 0] >= 0.5 * IMPOSSIBLE:
            raise DataValidationError(
                f"{leader.name}: no drive stays within {self.maximum_lag_s:g} s of the leader at these limits"
            )
        times, chosen = self._roll_out(points, speeds, fuel_g, seconds, idle_gps, cost_to_go)
        return self._to_drive(leader, times, chosen, f"following within {self.maximum_lag_s:g} s")

    def _prepare(
        self, leader: DriveCycle, fuel_map: CheapestFuelRateMap
    ) -> tuple[_Points, np.ndarray, np.ndarray, np.ndarray, float]:
        """Decision points, speed grid, fuel and duration of every move, and the idle fuel rate."""
        speed = leader.speed_mps
        if speed[0] != 0.0 or speed[-1] != 0.0:
            raise DataValidationError(f"{leader.name}: the drive must start and end at rest")
        position = np.concatenate([[0.0], np.cumsum(0.5 * (speed[1:] + speed[:-1]))])
        points = self._points(speed, position)
        speeds = np.arange(0.0, float(speed.max()) + self._speed_step_mps, self._speed_step_mps)
        change = np.diff(speed)
        grade = PlannedDriveSampler.grade_at(leader, 0.5 * (points.position_m[1:] + points.position_m[:-1]))
        if grade is None:
            grade = np.zeros(points.position_m.size - 1)
        fuel_g, seconds = self._moves(points, speeds, grade, float(change.max()), float(-change.min()), fuel_map)
        idle_gps = float(fuel_map.exact_rate_gps(np.zeros(1), np.zeros(1), np.zeros(1))[0])
        return points, speeds, fuel_g, seconds, idle_gps

    @staticmethod
    def _to_drive(leader: DriveCycle, times: np.ndarray, chosen: np.ndarray, label: str) -> DriveCycle:
        if times[-1] < leader.time_s[-1]:
            # The leader's drive ends with a pause at the destination; the follower idles through it too.
            times, chosen = np.append(times, leader.time_s[-1]), np.append(chosen, 0.0)
        return PlannedDriveSampler().sample(f"{leader.name}, {label}", times, chosen, leader)

    @staticmethod
    def _points(speed: np.ndarray, position: np.ndarray) -> _Points:
        place, time, stand, is_stop = [0.0], [0.0], [0.0], [True]
        for sample in range(1, speed.size):
            stopped = speed[sample] == 0.0
            if stopped and is_stop[-1] and position[sample] - place[-1] < MINIMUM_STEP_M:
                # Still (or again, after a creep of under 2 m) at the same stop: the leader leaves it later.
                stand[-1] += sample - time[-1]
                time[-1] = float(sample)
                continue
            if position[sample] - place[-1] < MINIMUM_STEP_M:
                if not stopped:
                    continue
                if not is_stop[-1]:
                    place.pop(), time.pop(), stand.pop(), is_stop.pop()
            place.append(float(position[sample]))
            time.append(float(sample))
            stand.append(0.0)
            is_stop.append(bool(stopped))
        if len(place) < 3 or not is_stop[-1]:
            raise DataValidationError("The leader's drive is too short to follow")
        # At the destination the leader's arrival, not the end of its last pause, is what counts.
        time[-1] -= stand[-1]
        stand[-1] = 0.0
        return _Points(np.asarray(place), np.asarray(time), np.asarray(stand))

    @staticmethod
    def _moves(
        points: _Points,
        speeds: np.ndarray,
        grade: np.ndarray,
        hardest_acceleration: float,
        hardest_braking: float,
        fuel_map: CheapestFuelRateMap,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Fuel (g) and duration (s) of every move [stage, speed before, speed after]; IMPOSSIBLE where barred."""
        step = np.diff(points.position_m)
        fuel = np.empty((step.size, speeds.size, speeds.size), dtype=np.float32)
        duration = np.empty_like(fuel)
        mean_speed = 0.5 * (speeds[:, None] + speeds[None, :])
        speed_change = speeds[None, :] ** 2 - speeds[:, None] ** 2
        moving = mean_speed > 0.0
        for low in range(0, step.size, 500):
            rows = slice(low, min(low + 500, step.size))
            acceleration = speed_change[None] / (2.0 * step[rows, None, None])
            with np.errstate(divide="ignore"):
                seconds = np.where(moving[None], step[rows, None, None] / mean_speed[None], np.inf)
            rate = fuel_map.rate_gps(mean_speed[None], acceleration, grade[rows, None, None])
            allowed = moving[None] & (acceleration <= hardest_acceleration) & (acceleration >= -hardest_braking)
            allowed &= np.isfinite(rate)
            fuel[rows] = np.where(allowed, np.where(allowed, rate, 0.0) * np.where(allowed, seconds, 0.0), IMPOSSIBLE)
            duration[rows] = np.where(allowed, seconds, 0.0)
        return fuel, duration

    def _value_after(
        self, next_cost_to_go: np.ndarray, new_lag: np.ndarray, stand_s: float, idle_gps: float
    ) -> np.ndarray:
        """Cost from the next point on, for arriving there at each speed [..., speed after, ...] with `new_lag`.

        `new_lag` has the speed after the move on axis -2 and anything on axis -1.
        Arriving before the leader has left is only possible at rest, at a
        place where the leader stood, and then costs idling until it leaves.
        """
        grid = self._lag_grid
        spot = new_lag / self._lag_step_s
        inside = (new_lag >= 0.0) & (new_lag <= grid[-1] + 1e-9)
        lower = np.clip(np.floor(spot).astype(int), 0, grid.size - 2)
        share = np.clip(spot - lower, 0.0, 1.0)
        after = np.arange(next_cost_to_go.shape[0])[:, None]
        value = (1.0 - share) * next_cost_to_go[after, lower] + share * next_cost_to_go[after, lower + 1]
        value = np.where(inside, value, IMPOSSIBLE)
        if self._late_penalty_g_per_s is not None:
            # A planner that cannot see far may find itself too late through no choice left; lateness then costs dearly.
            late = new_lag > grid[-1] + 1e-9
            lateness = self._late_penalty_g_per_s * (new_lag - grid[-1]) + next_cost_to_go[after, grid.size - 1]
            value = np.where(late, np.minimum(lateness, IMPOSSIBLE), value)
        if stand_s > 0.0:
            waits = (new_lag < 0.0) & (new_lag >= -stand_s - 1e-9)
            waiting = -new_lag * idle_gps + next_cost_to_go[0, 0]
            value[..., 0, :] = np.where(waits[..., 0, :], waiting[..., 0, :], value[..., 0, :])
        return value

    def _cost_to_go(
        self, points: _Points, fuel_g: np.ndarray, seconds: np.ndarray, idle_gps: float
    ) -> list[np.ndarray]:
        stages, speed_count = fuel_g.shape[0], fuel_g.shape[1]
        leader_step = np.diff(points.leader_time_s)
        final = np.full((speed_count, self._lag_grid.size), IMPOSSIBLE)
        final[0, :] = 0.0
        cost_to_go = [final]
        for stage in range(stages - 1, -1, -1):
            new_lag = self._lag_grid[None, None, :] + seconds[stage][:, :, None] - leader_step[stage]
            after = self._value_after(cost_to_go[-1], new_lag, float(points.leader_stand_s[stage + 1]), idle_gps)
            total = np.minimum(fuel_g[stage][:, :, None] + after, IMPOSSIBLE)
            cost_to_go.append(total.min(axis=1))
        cost_to_go.reverse()
        return cost_to_go

    def _roll_out(
        self,
        points: _Points,
        speeds: np.ndarray,
        fuel_g: np.ndarray,
        seconds: np.ndarray,
        idle_gps: float,
        cost_to_go: list[np.ndarray],
    ) -> tuple[np.ndarray, np.ndarray]:
        """Follow the cheapest moves from the start with the exact delay; returns times and speeds at each point."""
        leader_step = np.diff(points.leader_time_s)
        now, lag = 0, 0.0
        times, chosen = [0.0, float(points.leader_time_s[0])], [0.0, 0.0]
        for stage in range(fuel_g.shape[0]):
            new_lag = lag + seconds[stage][now].astype(float) - leader_step[stage]
            after = self._value_after(
                cost_to_go[stage + 1], new_lag[:, None], float(points.leader_stand_s[stage + 1]), idle_gps
            )[:, 0]
            total = fuel_g[stage][now] + after
            best = int(np.argmin(total))
            if total[best] >= 0.5 * IMPOSSIBLE:
                raise DataValidationError("Following plan ran into a place with no allowed move")
            leader_leaves = float(points.leader_time_s[stage + 1])
            times.append(leader_leaves + float(new_lag[best]))
            chosen.append(float(speeds[best]))
            lag = float(new_lag[best])
            if lag < 0.0:
                times.append(leader_leaves)
                chosen.append(0.0)
                lag = 0.0
            now = best
        return np.asarray(times), np.asarray(chosen)
