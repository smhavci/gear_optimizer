"""An open (unlocked) torque converter described by its measured characteristic."""

import numpy as np

from gear_optimizer.errors import DataValidationError
from gear_optimizer.units import RPM_PER_RADIAN_PER_SECOND

SEARCH_POINTS = 400
SMALLEST_SEARCH_SPEED_RATIO = 0.01


class TorqueConverter:
    """Relates engine speed and torque to turbine speed and torque while slipping.

    The characteristic is the usual pair of curves over the speed ratio
    (turbine speed / engine speed):
    - K factor = engine rpm / sqrt(engine-side torque in Nm),
    - torque ratio = turbine torque / engine-side torque.
    Above the last measured speed ratio the converter is treated as staying at
    that ratio (the coupling point).
    """

    def __init__(
        self, description: str, speed_ratio: np.ndarray, torque_ratio: np.ndarray, k_factor: np.ndarray
    ) -> None:
        if not (speed_ratio.ndim == 1 and speed_ratio.shape == torque_ratio.shape == k_factor.shape):
            raise DataValidationError(f"{description}: converter curves must be equally long")
        if speed_ratio.size < 5 or speed_ratio[0] != 0.0 or np.any(np.diff(speed_ratio) <= 0.0) or speed_ratio[-1] >= 1.0:
            raise DataValidationError(f"{description}: speed ratios must rise from 0 to below 1")
        if np.any(k_factor <= 0.0) or np.any(torque_ratio < 0.9) or np.any(torque_ratio > 3.0):
            raise DataValidationError(f"{description}: K factor or torque ratio is not plausible")
        self.description = description
        self._speed_ratio = speed_ratio
        self._torque_ratio = torque_ratio
        self._k_factor = k_factor
        # Turbine torque the converter passes at a turbine speed of 1 rpm, per speed ratio.
        self._search_ratio = np.linspace(SMALLEST_SEARCH_SPEED_RATIO, speed_ratio[-1], SEARCH_POINTS)
        search_k = np.interp(self._search_ratio, speed_ratio, k_factor)
        search_torque_ratio = np.interp(self._search_ratio, speed_ratio, torque_ratio)
        self._search_capacity = search_torque_ratio / (self._search_ratio * search_k) ** 2
        if np.any(np.diff(self._search_capacity) >= 0.0):
            raise DataValidationError(f"{description}: converter capacity must fall as the speed ratio rises")

    @property
    def stall_k_factor(self) -> float:
        return float(self._k_factor[0])

    @property
    def coupling_speed_ratio(self) -> float:
        return float(self._speed_ratio[-1])

    def scaled_to_stall_k_factor(self, stall_k_factor: float, description: str) -> "TorqueConverter":
        """The same curve shapes with every K factor scaled to a given stall value."""
        if stall_k_factor <= 0.0:
            raise DataValidationError(f"{description}: stall K factor must be positive")
        return TorqueConverter(
            description, self._speed_ratio, self._torque_ratio, self._k_factor * stall_k_factor / self.stall_k_factor
        )

    def engine_point(
        self, turbine_speed_radps: np.ndarray, turbine_torque_nm: np.ndarray, idle_speed_radps: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Engine speed (rad/s) and engine-side converter torque (Nm) for a driving turbine load.

        `turbine_torque_nm` must be positive. The engine never turns slower
        than idle; when idle speed already passes more torque than needed, the
        engine carries that torque and the brakes hold the vehicle back.
        """
        turbine_rpm = np.asarray(turbine_speed_radps, dtype=float) * RPM_PER_RADIAN_PER_SECOND
        torque = np.asarray(turbine_torque_nm, dtype=float)
        idle_rpm = np.asarray(idle_speed_radps, dtype=float) * RPM_PER_RADIAN_PER_SECOND
        if np.any(torque <= 0.0) or np.any(turbine_rpm < 0.0):
            raise DataValidationError(f"{self.description}: needs a positive turbine torque and a non-negative speed")
        moving = turbine_rpm > 1e-6
        needed_capacity = np.where(moving, torque / np.where(moving, turbine_rpm, 1.0) ** 2, np.inf)
        ratio = np.interp(needed_capacity, self._search_capacity[::-1], self._search_ratio[::-1])
        near_stall = needed_capacity > self._search_capacity[0]
        stall_rpm = self.stall_k_factor * np.sqrt(torque / float(self._torque_ratio[0]))
        engine_rpm = np.where(near_stall, stall_rpm, turbine_rpm / ratio)
        ratio = np.where(near_stall, np.minimum(turbine_rpm / stall_rpm, self.coupling_speed_ratio), ratio)

        at_idle = engine_rpm < idle_rpm
        ratio = np.where(at_idle, np.minimum(turbine_rpm / idle_rpm, self.coupling_speed_ratio), ratio)
        engine_rpm = np.where(at_idle, idle_rpm, engine_rpm)
        torque_ratio = np.interp(ratio, self._speed_ratio, self._torque_ratio)
        k_factor = np.interp(ratio, self._speed_ratio, self._k_factor)
        engine_side_torque = np.where(at_idle, np.maximum((idle_rpm / k_factor) ** 2, torque / torque_ratio), torque / torque_ratio)
        return engine_rpm / RPM_PER_RADIAN_PER_SECOND, engine_side_torque
