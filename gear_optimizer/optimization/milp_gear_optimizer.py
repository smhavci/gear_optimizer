"""Exact Mixed-Integer Linear Programming (MILP) solver for fuel-optimal gear selection."""

import time
from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from gear_optimizer.errors import InfeasibleDriveError
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.powertrain.gear_fuel_table import GearFuelTable
from gear_optimizer.powertrain.gear_plan import GearPlan


@dataclass(frozen=True)
class MilpSolveStats:
    """Solver diagnostics recorded from the most recent MILP optimization."""

    solve_time_s: float
    build_time_s: float
    variable_count: int
    constraint_count: int
    mip_gap: float
    status: int


class MilpGearOptimizer:
    """Exact MILP formulation of optimal gear selection under `ShiftRules`.

    Decision variables:
      - x[t, g] in {0, 1}: 1 iff gear g is engaged during interval t (0 where infeasible).
      - s[t]    in [0, 1]: shift indicator at interval t >= 1 (1 iff gear changes from t-1 to t).

    Objective:
      min  sum_{t, g} fuel_g[t, g] * x[t, g]  +  shift_penalty_g * sum_{t >= 1} s[t]

    Constraints:
      1. One gear per interval: sum_g x[t, g] = 1.
      2. Shift indicator:       x[t, g] - x[t-1, g] - s[t] <= 0  for all t >= 1, g.
      3. Step limit K (lifted if g is infeasible at t):
                                x[t-1, g] - sum_{|g'-g| <= K} x[t, g'] <= 0.
      4. Minimum dwell D (first shift free; lifted if g becomes infeasible within horizon):
                                x[t0, g] - x[t0-1, g] - x[t0+k, g] <= 0  for k = 1..D-1.

    This formulation is mathematically equivalent to `DynamicProgrammingGearOptimizer`
    and serves two roles: (i) independent verification of DP's global optimality,
    and (ii) computational benchmarking showing why Bellman DP outperforms a
    general-purpose MILP solver (HiGHS) on this Markovian sequential structure.
    """

    def __init__(self, rules: ShiftRules, time_limit_s: float | None = None) -> None:
        self._rules = rules
        self._time_limit_s = time_limit_s
        self.last_stats: MilpSolveStats | None = None

    def optimize(self, table: GearFuelTable) -> GearPlan:
        t_build_start = time.perf_counter()
        intervals, gears = table.interval_count, table.gear_count
        feasible = table.feasible
        if not np.all(feasible.any(axis=1)):
            raise InfeasibleDriveError("No gear plan can follow this drive under the shift rules")

        n_x = intervals * gears
        n_s = max(intervals - 1, 0)
        n_vars = n_x + n_s

        stage_cost = np.where(feasible, table.fuel_rate_gps * table.step_s[:, None], 0.0)
        c = np.zeros(n_vars, dtype=float)
        c[:n_x] = stage_cost.ravel()
        c[n_x:] = self._rules.shift_penalty_g

        lb = np.zeros(n_vars, dtype=float)
        ub = np.ones(n_vars, dtype=float)
        ub[:n_x] = feasible.ravel().astype(float)

        integrality = np.zeros(n_vars, dtype=int)
        integrality[:n_x] = 1

        rows: list[np.ndarray] = []
        cols: list[np.ndarray] = []
        vals: list[np.ndarray] = []
        c_lb: list[np.ndarray] = []
        c_ub: list[np.ndarray] = []
        row_offset = 0

        # 1. Assignment: sum_g x[t, g] == 1 for all t.
        t_grid = np.repeat(np.arange(intervals), gears)
        g_grid = np.tile(np.arange(gears), intervals)
        rows.append(row_offset + t_grid)
        cols.append(t_grid * gears + g_grid)
        vals.append(np.ones(n_x, dtype=float))
        c_lb.append(np.ones(intervals, dtype=float))
        c_ub.append(np.ones(intervals, dtype=float))
        row_offset += intervals

        if intervals > 1:
            t_all = np.repeat(np.arange(1, intervals), gears)
            g_all = np.tile(np.arange(gears), intervals - 1)
            # Only need shift-indicator rows where gear g is feasible at t.
            mask_shift = feasible[t_all, g_all]
            t_sh, g_sh = t_all[mask_shift], g_all[mask_shift]
            n_sh = t_sh.size
            if n_sh > 0:
                r_sh = row_offset + np.arange(n_sh)
                rows.extend([r_sh, r_sh, r_sh])
                cols.extend([t_sh * gears + g_sh, (t_sh - 1) * gears + g_sh, n_x + (t_sh - 1)])
                vals.extend([np.ones(n_sh), -np.ones(n_sh), -np.ones(n_sh)])
                c_lb.append(np.full(n_sh, -np.inf))
                c_ub.append(np.zeros(n_sh))
                row_offset += n_sh

            # 3. Maximum gear step K (lifted if previous gear g is infeasible at t).
            step_limit = self._rules.maximum_gear_step
            if step_limit is not None and step_limit < gears - 1:
                for g in range(gears):
                    active_t = np.flatnonzero(feasible[:-1, g] & feasible[1:, g]) + 1
                    if active_t.size == 0:
                        continue
                    allowed_next = [g2 for g2 in range(gears) if abs(g2 - g) <= step_limit]
                    r_step = row_offset + np.arange(active_t.size)
                    rows.append(r_step)
                    cols.append((active_t - 1) * gears + g)
                    vals.append(np.ones(active_t.size))
                    for g2 in allowed_next:
                        rows.append(r_step)
                        cols.append(active_t * gears + g2)
                        vals.append(-np.ones(active_t.size))
                    c_lb.append(np.full(active_t.size, -np.inf))
                    c_ub.append(np.zeros(active_t.size))
                    row_offset += active_t.size

            # 4. Minimum dwell D >= 2 (first shift is free; lifted if g becomes infeasible).
            dwell = self._rules.minimum_dwell_s
            if dwell >= 2:
                for k in range(1, dwell):
                    if intervals - k <= 1:
                        break
                    for g in range(gears):
                        # Valid t0 in [1, intervals - 1 - k] where g is feasible at t0..t0+k.
                        t0_candidates = np.arange(1, intervals - k)
                        stay_ok = feasible[t0_candidates, g].copy()
                        for offset in range(1, k + 1):
                            stay_ok &= feasible[t0_candidates + offset, g]
                        t0 = t0_candidates[stay_ok]
                        if t0.size == 0:
                            continue
                        r_dw = row_offset + np.arange(t0.size)
                        rows.extend([r_dw, r_dw, r_dw])
                        cols.extend([t0 * gears + g, (t0 - 1) * gears + g, (t0 + k) * gears + g])
                        vals.extend([np.ones(t0.size), -np.ones(t0.size), -np.ones(t0.size)])
                        c_lb.append(np.full(t0.size, -np.inf))
                        c_ub.append(np.zeros(t0.size))
                        row_offset += t0.size

        A = coo_matrix(
            (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
            shape=(row_offset, n_vars),
        ).tocsc()
        constraint = LinearConstraint(A, np.concatenate(c_lb), np.concatenate(c_ub))
        build_time = time.perf_counter() - t_build_start

        options: dict[str, object] = {"mip_rel_gap": 1e-9, "presolve": True}
        if self._time_limit_s is not None:
            options["time_limit"] = self._time_limit_s

        t_solve_start = time.perf_counter()
        result = milp(c=c, integrality=integrality, bounds=Bounds(lb, ub), constraints=constraint, options=options)
        solve_time = time.perf_counter() - t_solve_start

        if result.x is None:
            raise InfeasibleDriveError(f"MILP found no feasible gear plan (status={result.status}: {result.message})")

        x_sol = result.x[:n_x].reshape(intervals, gears)
        chosen = np.argmax(x_sol, axis=1)
        mip_gap = float(getattr(result, "mip_gap", 0.0) or 0.0)
        self.last_stats = MilpSolveStats(
            solve_time_s=solve_time,
            build_time_s=build_time,
            variable_count=n_vars,
            constraint_count=row_offset,
            mip_gap=mip_gap,
            status=int(result.status),
        )
        return GearPlan(table=table, gear_numbers=chosen + 1)
