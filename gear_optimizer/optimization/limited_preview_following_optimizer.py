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
MPC_SPEED_STEP_MPS = 0.25
MPC_LAG_STEP_S = 0.25


class LimitedPreviewFollowingOptimizer(TrafficFollowingSpeedOptimizer):
    """Receding-horizon MPC follower without knowledge of the whole trip.

    At every re-planning point the car knows where the leader will be for the
    next `preview_s` seconds (what radar, traffic-light and map information
    can give) and nothing after that. It solves a finite-horizon backward DP
    on a fine 0.25 m/s speed grid, executes up to `replan_steps` planned moves
    (multi-step MPC), and re-plans with fresh preview.

    Past the edge of its knowledge the car enforces recursive collision safety:
    any terminal speed at or below the leader's speed at the horizon boundary
    can brake to rest behind the leader under identical maximum braking.
    Instead of forcing a full stop at every horizon edge, a physics-derived
    terminal cost-to-go (read directly from the vehicle's own fuel map as
    marginal fuel per unit kinetic energy) prevents myopic coasting dumps.

    Lateness beyond `maximum_lag_s` is priced at `LATENESS_COST_G_PER_S`
    instead of forbidden, and the largest delay that occurred is kept in
    `largest_delay_s`. If the grid ever leaves no feasible move, the car
    brakes harder than the leader's hardest braking; such moves are counted in
    `emergency_moves`.
    """

    def __init__(
        self,
        maximum_lag_s: float,
        preview_s: float,
        speed_step_mps: float = MPC_SPEED_STEP_MPS,
        lag_step_s: float = MPC_LAG_STEP_S,
        replan_steps: int | None = None,
    ) -> None:
        super().__init__(maximum_lag_s, speed_step_mps=speed_step_mps, lag_step_s=lag_step_s, refine=False)
        if not 1.0 <= preview_s <= 600.0:
            raise DataValidationError("Preview must be between 1 and 600 seconds")
        if replan_steps is None:
            replan_steps = max(1, min(4, int(preview_s // 6.0)))
        if replan_steps < 1:
            raise DataValidationError("Replan steps must be at least 1")
        self.preview_s = preview_s
        self._replan_steps = replan_steps
        self._late_penalty_g_per_s = LATENESS_COST_G_PER_S
        self.largest_delay_s = 0.0
        self.emergency_moves = 0

    def optimize(self, leader: DriveCycle, fuel_map: CheapestFuelRateMap) -> DriveCycle:
        points, speeds, fuel_g, seconds, idle_gps, _, limits = self._prepare_full(leader, fuel_map)
        _, hardest_braking = limits
        ke_fuel_coeff = self._kinetic_energy_fuel_coeff(fuel_map, float(speeds[-1]))
        leader_time = points.leader_time_s
        leader_arrival = leader_time - points.leader_stand_s
        leader_pos_1hz = np.concatenate([[0.0], np.cumsum(0.5 * (leader.speed_mps[1:] + leader.speed_mps[:-1]))])
        leader_speed_at_point = np.interp(leader_time, leader.time_s, leader.speed_mps)
        now, lag = 0, 0.0
        self.largest_delay_s, self.emergency_moves = 0.0, 0
        times, chosen = [0.0, float(leader_time[0])], [0.0, 0.0]
        last_point = leader_time.size - 1
        stage = 0
        while stage < last_point:
            horizon_s = float(leader_time[stage]) + lag + self.preview_s
            known = stage + 1
            while known < last_point and leader_arrival[known + 1] <= horizon_s:
                known += 1
            window_time = leader_time[stage : known + 1].copy()
            window_stand = points.leader_stand_s[stage : known + 1].copy()
            value = np.full((speeds.size, self._lag_grid.size), IMPOSSIBLE)
            if known == last_point:
                # Destination is inside preview: must end at rest (or slowest crawl on grid).
                value[:2, :] = 0.0
            elif leader_time[known] > horizon_s:
                # Leader is standing at `known` when knowledge ends: assume it stays stopped.
                window_time[-1] = max(horizon_s, float(leader_arrival[known]))
                window_stand[-1] = window_time[-1] - float(leader_arrival[known])
                value[:2, :] = 0.0
            else:
                # Leader is moving past `known`. Account for both its speed at `known` and any
                # slow-down / crawl already visible between `leader_time[known]` and `horizon_s`.
                v_at_known = float(leader_speed_at_point[known])
                v_safe = v_at_known
                rem_s = horizon_s - float(leader_time[known])
                if rem_s > 1e-6:
                    at_horizon = float(np.interp(horizon_s, leader.time_s, leader_pos_1hz))
                    speed_at_horizon = float(np.interp(horizon_s, leader.time_s, leader.speed_mps))
                    rem_dist = max(at_horizon - float(points.position_m[known]), 0.0)
                    v_brake_cap = float(np.sqrt(max(speed_at_horizon**2 + 2.0 * hardest_braking * rem_dist, 0.0)))
                    v_safe = min(v_safe, v_brake_cap)
                    if rem_s >= 0.5:
                        # Leader spends >= 0.5 s inside the next spatial step without completing it (slow crawl).
                        v_vis = rem_dist / rem_s
                        # Never demand harder braking than physically reachable over the current window.
                        win_dist = float(points.position_m[known] - points.position_m[stage])
                        v_min_reach = float(np.sqrt(max(float(speeds[now]) ** 2 - 2.0 * hardest_braking * win_dist, 0.0)))
                        v_safe = min(v_safe, max(v_vis, v_min_reach + float(self._speed_step_mps)))
                v_safe = max(v_safe, float(speeds[1]))
                safe = speeds <= v_safe + 1e-9
                # Physics-derived terminal cost-to-go: fuel needed to restore kinetic energy up to v_safe.
                ke_deficit = 0.5 * np.maximum(v_safe**2 - speeds[safe] ** 2, 0.0)
                value[safe, :] = ke_fuel_coeff * ke_deficit[:, None]
            window_len = window_time.size - 1
            execute_count = min(self._replan_steps, window_len)
            saved_values: dict[int, np.ndarray] = {window_len: value}
            for inner in range(stage + window_len - 1, stage, -1):
                offset = inner - stage
                step = window_time[offset + 1] - window_time[offset]
                new_lag = self._lag_grid[None, None, :] + seconds[inner][:, :, None] - step
                after = self._value_after(value, new_lag, float(window_stand[offset + 1]), idle_gps)
                value = np.minimum(fuel_g[inner][:, :, None] + after, IMPOSSIBLE).min(axis=1)
                if offset <= execute_count:
                    saved_values[offset] = value
            for step_i in range(execute_count):
                cur_stage = stage + step_i
                duration = seconds[cur_stage][now].astype(float)
                planned_lag = lag + duration - (window_time[step_i + 1] - window_time[step_i])
                after = self._value_after(
                    saved_values[step_i + 1], planned_lag[:, None], float(window_stand[step_i + 1]), idle_gps
                )[:, 0]
                total = fuel_g[cur_stage][now] + after
                best = int(np.argmin(total))
                if total[best] >= 0.5 * IMPOSSIBLE:
                    # Fallback for this single step: re-plan with conservative worst-case braking tail.
                    fb_horizon = float(leader_time[cur_stage]) + lag + self.preview_s
                    fb_time, fb_stand = self._window(points, cur_stage, fb_horizon, leader)
                    fb_val = np.full((speeds.size, self._lag_grid.size), IMPOSSIBLE)
                    fb_val[:2, :] = 0.0
                    for inner in range(cur_stage + fb_time.size - 2, cur_stage, -1):
                        fb_step = fb_time[inner + 1 - cur_stage] - fb_time[inner - cur_stage]
                        fb_lag = self._lag_grid[None, None, :] + seconds[inner][:, :, None] - fb_step
                        fb_after = self._value_after(fb_val, fb_lag, float(fb_stand[inner + 1 - cur_stage]), idle_gps)
                        fb_val = np.minimum(fuel_g[inner][:, :, None] + fb_after, IMPOSSIBLE).min(axis=1)
                    fb_planned = lag + duration - (fb_time[1] - fb_time[0])
                    fb_after0 = self._value_after(fb_val, fb_planned[:, None], float(fb_stand[1]), idle_gps)[:, 0]
                    fb_total = fuel_g[cur_stage][now] + fb_after0
                    fb_best = int(np.argmin(fb_total))
                    if fb_total[fb_best] < 0.5 * IMPOSSIBLE:
                        best = fb_best
                    else:
                        best, duration = self._emergency_move(points, cur_stage, speeds, now, lag, leader.name)
                # The move is carried out against what the leader really does.
                leader_leaves = float(leader_time[cur_stage + 1])
                lag = lag + float(duration[best]) - float(leader_time[cur_stage + 1] - leader_time[cur_stage])
                times.append(leader_leaves + lag)
                chosen.append(float(speeds[best]))
                if lag < 0.0:
                    if best > 1:
                        raise DataValidationError(f"{leader.name}: the limited-preview plan ran into the leader")
                    if best == 1:
                        # Crawled up to a place the leader still stands at: stop there.
                        times.append(leader_leaves + lag)
                        chosen.append(0.0)
                        best = 0
                    times.append(leader_leaves)
                    chosen.append(0.0)
                    lag = 0.0
                self.largest_delay_s = max(self.largest_delay_s, lag)
                now = best
            stage += execute_count
        return self._to_drive(
            leader,
            np.asarray(times),
            np.asarray(chosen),
            f"following within {self.maximum_lag_s:g} s, seeing {self.preview_s:g} s ahead",
            limits,
        )

    @staticmethod
    def _kinetic_energy_fuel_coeff(fuel_map: CheapestFuelRateMap, max_speed: float) -> float:
        """Marginal fuel per unit specific kinetic energy [g / (m^2/s^2)], read directly from the vehicle model."""
        probes = np.array([6.0, 10.0, 14.0, 18.0])
        probes = probes[probes <= max_speed]
        if probes.size == 0:
            probes = np.array([max(0.5 * max_speed, 1.0)])
        accel = 0.8
        zero_grade = np.zeros_like(probes)
        rate_acc = fuel_map.exact_rate_gps(probes, np.full_like(probes, accel), zero_grade)
        rate_cruise = fuel_map.exact_rate_gps(probes, zero_grade, zero_grade)
        valid = np.isfinite(rate_acc) & np.isfinite(rate_cruise) & (rate_acc > rate_cruise)
        if not valid.any():
            return 0.0
        return float(np.median((rate_acc[valid] - rate_cruise[valid]) / (probes[valid] * accel)))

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
