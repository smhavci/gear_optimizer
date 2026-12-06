"""Follows a vehicle through traffic knowing only its next few seconds, re-planning at every step."""

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError
from gear_optimizer.optimization.traffic_following_speed_optimizer import (
    IMPOSSIBLE,
    TrafficFollowingSpeedOptimizer,
    _Points,
)
from gear_optimizer.powertrain.cheapest_fuel_rate_map import CheapestFuelRateMap

# Controller setting, not vehicle data: what the planner charges itself for each second it falls further
# behind than allowed when it has no other choice. Large against any fuel saving, so it only decides then.
LATENESS_COST_G_PER_S = 100.0


class LimitedPreviewFollowingOptimizer(TrafficFollowingSpeedOptimizer):
    """The follower of `TrafficFollowingSpeedOptimizer` without knowledge of the whole trip.

    At every decision point the car knows where the leader will be for the
    next `preview_s` seconds (what radar, traffic-light and map information
    can give) and nothing after that. It plans the cheapest drive over that
    stretch, takes the first move, and plans again at the next point with
    one more step of knowledge.

    Past the edge of its knowledge the car assumes the worst: the leader
    brakes to a stop as hard as it ever does in the whole drive. Every plan
    therefore ends at rest (or at a 0.5 m/s crawl) behind that stopping place. This keeps the car
    safe whatever the leader really does, and it is what makes a short
    preview costly: the car never counts on speed it cannot see a use for.

    Because the leader usually does not stop, the car can find itself
    further behind than allowed; lateness is then priced instead of
    forbidden, and the largest delay that occurred is kept in
    `largest_delay_s`. If the coarse grid ever leaves no plan at all, the
    car brakes harder than the traffic's own hardest braking; such moves are
    counted in `emergency_moves`.
    """

    def __init__(self, maximum_lag_s: float, preview_s: float) -> None:
        super().__init__(maximum_lag_s)
        if not 1.0 <= preview_s <= 600.0:
            raise DataValidationError("Preview must be between 1 and 600 seconds")
        self.preview_s = preview_s
        self._late_penalty_g_per_s = LATENESS_COST_G_PER_S
        self.largest_delay_s = 0.0
        self.emergency_moves = 0

    def optimize(self, leader: DriveCycle, fuel_map: CheapestFuelRateMap) -> DriveCycle:
        points, speeds, fuel_g, seconds, idle_gps = self._prepare(leader, fuel_map)
        leader_time = points.leader_time_s
        now, lag = 0, 0.0
        self.largest_delay_s, self.emergency_moves = 0.0, 0
        times, chosen = [0.0, float(leader_time[0])], [0.0, 0.0]
        for stage in range(leader_time.size - 1):
            horizon_s = float(leader_time[stage]) + lag + self.preview_s
            window_time, window_stand = self._window(points, stage, horizon_s, leader)
            value = np.full((speeds.size, self._lag_grid.size), IMPOSSIBLE)
            # A plan may end at rest or at the slowest crawl of the grid (0.5 m/s, which stops within 0.1 m):
            # the grid has no move from rest to rest, so a strict ending would trap a standing car.
            value[:2, :] = 0.0
            for inner in range(stage + window_time.size - 2, stage, -1):
                step = window_time[inner + 1 - stage] - window_time[inner - stage]
                new_lag = self._lag_grid[None, None, :] + seconds[inner][:, :, None] - step
                after = self._value_after(value, new_lag, float(window_stand[inner + 1 - stage]), idle_gps)
                value = np.minimum(fuel_g[inner][:, :, None] + after, IMPOSSIBLE).min(axis=1)
            duration = seconds[stage][now].astype(float)
            planned_lag = lag + duration - (window_time[1] - window_time[0])
            after = self._value_after(value, planned_lag[:, None], float(window_stand[1]), idle_gps)[:, 0]
            total = fuel_g[stage][now] + after
            best = int(np.argmin(total))
            if total[best] >= 0.5 * IMPOSSIBLE:
                best, duration = self._emergency_move(points, stage, speeds, now, lag, leader.name)
            # The move is carried out against what the leader really does.
            leader_leaves = float(leader_time[stage + 1])
            lag = lag + float(duration[best]) - float(leader_time[stage + 1] - leader_time[stage])
            times.append(leader_leaves + lag)
            chosen.append(float(speeds[best]))
            if lag < 0.0:
                if best > 1:
                    raise DataValidationError(f"{leader.name}: the limited-preview plan ran into the leader")
                if best == 1:
                    # Crawled up to a place the leader still stands at: stop there (0.1 m, taken as on the spot).
                    times.append(leader_leaves + lag)
                    chosen.append(0.0)
                    best = 0
                times.append(leader_leaves)
                chosen.append(0.0)
                lag = 0.0
            self.largest_delay_s = max(self.largest_delay_s, lag)
            now = best
        return self._to_drive(
            leader,
            np.asarray(times),
            np.asarray(chosen),
            f"following within {self.maximum_lag_s:g} s, seeing {self.preview_s:g} s ahead",
        )

    def _emergency_move(
        self, points: _Points, stage: int, speeds: np.ndarray, now: int, lag: float, name: str
    ) -> tuple[int, np.ndarray]:
        """No plan is left: slow down, braking limit ignored, as little as keeps the car behind the leader."""
        step_m = points.position_m[stage + 1] - points.position_m[stage]
        with np.errstate(divide="ignore"):
            duration = np.where(speeds + speeds[now] > 0.0, 2.0 * step_m / (speeds + speeds[now]), np.inf)
        if now == 0:
            raise DataValidationError(f"{name}: the limited-preview plan is stuck at rest")
        leader_step_s = points.leader_time_s[stage + 1] - points.leader_time_s[stage]
        behind = (lag + duration - leader_step_s >= 0.0) & (speeds <= speeds[now])
        self.emergency_moves += 1
        # If even a full stop arrives early, the car stops and waits there for the leader to clear.
        return (int(np.flatnonzero(behind)[-1]) if behind.any() else 0), duration

    @staticmethod
    def _window(points: _Points, stage: int, horizon_s: float, leader: DriveCycle) -> tuple[np.ndarray, np.ndarray]:
        """When the leader leaves each point the plan covers, and how long it stands there.

        Points the leader has reached by the horizon carry its real times.
        If it is standing at the last of them, the plan ends there. Otherwise
        the points up to where the hardest braking would bring it to rest
        follow, with the times that braking gives; the plan ends at the last
        of those. The plan always ends at rest.
        """
        leader_time, stand, place = points.leader_time_s, points.leader_stand_s, points.position_m
        arrival = leader_time - stand
        last = leader_time.size - 1
        known = stage + 1
        while known < last and arrival[known + 1] <= horizon_s:
            known += 1
        window_time = leader_time[stage : known + 1].copy()
        window_stand = stand[stage : known + 1].copy()
        if known == last:
            return window_time, window_stand
        if leader_time[known] > horizon_s:
            # The leader is standing there when knowledge ends: for all the car knows, it stays.
            window_time[-1] = max(horizon_s, arrival[known])
            window_stand[-1] = window_time[-1] - arrival[known]
            return window_time, window_stand
        speed = leader.speed_mps
        position = np.concatenate([[0.0], np.cumsum(0.5 * (speed[1:] + speed[:-1]))])
        braking = float(-np.diff(speed).min())
        at_horizon = float(np.interp(horizon_s, leader.time_s, position))
        speed_at_horizon = float(np.interp(horizon_s, leader.time_s, speed))
        stops_at = at_horizon + speed_at_horizon**2 / (2.0 * braking)
        end = known
        while end < last and place[end + 1] <= stops_at:
            end += 1
        beyond = np.maximum(place[known + 1 : end + 1] - at_horizon, 0.0)
        speed_there = np.sqrt(np.maximum(speed_at_horizon**2 - 2.0 * braking * beyond, 0.0))
        predicted = horizon_s + (speed_at_horizon - speed_there) / braking
        return np.concatenate([window_time, predicted]), np.concatenate([window_stand, np.zeros(end - known)])
