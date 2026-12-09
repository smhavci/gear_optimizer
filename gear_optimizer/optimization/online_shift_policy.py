"""Causal, real-time O(1) ECU gear-shift controller with parameters optimized via Differential Evolution."""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import differential_evolution

from gear_optimizer.engines.engine_model import EngineModel
from gear_optimizer.errors import InfeasibleDriveError
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.powertrain.gear_fuel_table import GearFuelTable
from gear_optimizer.powertrain.gear_plan import GearPlan


@dataclass(frozen=True)
class OnlinePolicyParameters:
    """Six continuous thresholds governing causal BSFC-hysteresis gear selection.

    At each second, a shift from the current gear to a candidate gear is taken
    only when the instantaneous fuel-rate saving (g/s) exceeds a state-dependent
    hysteresis margin:
      - Upshift margin:   base_up + accel_up * max(a_t, 0) + load_up * load(cand)
      - Downshift margin: base_down + decel_down * max(-a_t, 0) + speed_down * (v_t / 30)

    Because every feature (instantaneous fuel rate, load, past/current speed and
    acceleration) is strictly causal, the controller runs in O(G) per second with
    zero future preview and is directly deployable on an embedded vehicle ECU.
    """

    base_up_gps: float
    base_down_gps: float
    accel_up_gps_per_mps2: float
    load_up_gps: float
    decel_down_gps_per_mps2: float
    speed_down_gps: float

    def to_vector(self) -> np.ndarray:
        return np.array(
            [
                self.base_up_gps,
                self.base_down_gps,
                self.accel_up_gps_per_mps2,
                self.load_up_gps,
                self.decel_down_gps_per_mps2,
                self.speed_down_gps,
            ],
            dtype=float,
        )

    @classmethod
    def from_vector(cls, vector: np.ndarray) -> "OnlinePolicyParameters":
        return cls(*(float(v) for v in vector))


PARAMETER_BOUNDS: tuple[tuple[float, float], ...] = (
    (0.0, 0.25),   # base_up_gps
    (0.0, 0.25),   # base_down_gps
    (0.0, 0.20),   # accel_up_gps_per_mps2
    (-0.10, 0.20), # load_up_gps
    (0.0, 0.25),   # decel_down_gps_per_mps2
    (-0.05, 0.15), # speed_down_gps
)


class OnlineShiftPolicy:
    """Strictly causal O(G)-per-step gear selector using learned BSFC hysteresis."""

    def __init__(self, engine: EngineModel, rules: ShiftRules, parameters: OnlinePolicyParameters) -> None:
        self._engine = engine
        self._rules = rules
        self.parameters = parameters

    def select(self, table: GearFuelTable) -> GearPlan:
        intervals, gears = table.interval_count, table.gear_count
        feasible = table.feasible
        rates = np.where(feasible, table.fuel_rate_gps, np.inf)
        full_torque = np.maximum(self._engine.full_throttle_torque.at(table.engine_speed_radps), 1e-9)
        load = np.clip(table.engine_torque_nm / full_torque, 0.0, 1.5)
        speed_mps = table.distance_m / np.maximum(table.step_s, 1e-9)
        # Strictly causal acceleration estimate using only current and previous intervals.
        accel = np.zeros(intervals, dtype=float)
        if intervals > 1:
            accel[1:] = (speed_mps[1:] - speed_mps[:-1]) / np.maximum(table.step_s[1:], 1e-9)

        return self._rollout(table, feasible, rates, load, speed_mps, accel, self.parameters)

    def _rollout(
        self,
        table: GearFuelTable,
        feasible: np.ndarray,
        rates: np.ndarray,
        load: np.ndarray,
        speed_mps: np.ndarray,
        accel: np.ndarray,
        params: OnlinePolicyParameters,
    ) -> GearPlan:
        intervals, gears = table.interval_count, table.gear_count
        chosen = np.empty(intervals, dtype=int)
        if not np.isfinite(rates[0]).any():
            raise InfeasibleDriveError("No gear can be used in the first second of the drive")
        chosen[0] = int(gears - 1 - np.argmin(rates[0][::-1]))
        held = self._rules.minimum_dwell_s  # first shift is free under ShiftRules
        step_limit = self._rules.maximum_gear_step if self._rules.maximum_gear_step is not None else gears
        min_dwell = self._rules.minimum_dwell_s

        p_up = params.base_up_gps
        p_dn = params.base_down_gps
        p_au = params.accel_up_gps_per_mps2
        p_lu = params.load_up_gps
        p_dd = params.decel_down_gps_per_mps2
        p_sd = params.speed_down_gps

        for t in range(1, intervals):
            curr = int(chosen[t - 1])
            usable = bool(feasible[t, curr])
            if not usable:
                row = rates[t]
                if not np.isfinite(row).any():
                    raise InfeasibleDriveError("No gear can be used in one of the seconds of the drive")
                chosen[t] = int(gears - 1 - np.argmin(row[::-1]))
                held = 1
                continue
            if held < min_dwell:
                chosen[t] = curr
                held += 1
                continue

            curr_rate = float(rates[t, curr])
            a_t = float(accel[t])
            v_norm = float(speed_mps[t]) / 30.0
            pos_a = a_t if a_t > 0.0 else 0.0
            neg_a = -a_t if a_t < 0.0 else 0.0

            best_gear = curr
            best_score = 0.0
            low_g = max(0, curr - step_limit)
            high_g = min(gears - 1, curr + step_limit)
            for cand in range(low_g, high_g + 1):
                if cand == curr or not feasible[t, cand]:
                    continue
                saving = curr_rate - float(rates[t, cand])
                if cand > curr:
                    threshold = p_up + p_au * pos_a + p_lu * float(load[t, cand])
                else:
                    threshold = p_dn + p_dd * neg_a + p_sd * v_norm
                margin = saving - threshold
                if margin > best_score:
                    best_score = margin
                    best_gear = cand

            chosen[t] = best_gear
            held = held + 1 if best_gear == curr else 1

        return GearPlan(table=table, gear_numbers=chosen + 1)

    @classmethod
    def fit_with_differential_evolution(
        cls,
        engine: EngineModel,
        rules: ShiftRules,
        training_tables: list[GearFuelTable],
        *,
        seed: int = 42,
        maxiter: int = 40,
        popsize: int = 10,
    ) -> "OnlineShiftPolicy":
        """Optimize the 6 causal ECU policy parameters using Differential Evolution."""
        precomputed = []
        for table in training_tables:
            feasible = table.feasible
            rates = np.where(feasible, table.fuel_rate_gps, np.inf)
            full_torque = np.maximum(engine.full_throttle_torque.at(table.engine_speed_radps), 1e-9)
            load = np.clip(table.engine_torque_nm / full_torque, 0.0, 1.5)
            speed_mps = table.distance_m / np.maximum(table.step_s, 1e-9)
            accel = np.zeros(table.interval_count, dtype=float)
            if table.interval_count > 1:
                accel[1:] = (speed_mps[1:] - speed_mps[:-1]) / np.maximum(table.step_s[1:], 1e-9)
            precomputed.append((table, feasible, rates, load, speed_mps, accel))

        dummy = cls(engine, rules, OnlinePolicyParameters(0.0, 0.0, 0.0, 0.0, 0.0, 0.0))

        def objective(vector: np.ndarray) -> float:
            params = OnlinePolicyParameters.from_vector(vector)
            total = 0.0
            for table, feasible, rates, load, speed_mps, accel in precomputed:
                plan = dummy._rollout(table, feasible, rates, load, speed_mps, accel, params)
                total += rules.penalized_cost_g(plan)
            return total

        result = differential_evolution(
            objective,
            bounds=PARAMETER_BOUNDS,
            seed=seed,
            maxiter=maxiter,
            popsize=popsize,
            tol=1e-4,
            polish=False,
        )
        return cls(engine, rules, OnlinePolicyParameters.from_vector(result.x))
