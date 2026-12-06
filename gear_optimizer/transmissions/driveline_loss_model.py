"""How much engine torque is lost between the engine and the wheels."""

from typing import Protocol

import numpy as np

from gear_optimizer.errors import DataValidationError


class DrivelineLossModel(Protocol):
    """Converts the torque the wheels need into the torque the engine must give.

    `ideal_torque_nm` is wheel power divided by engine speed, i.e. the engine
    torque a loss-free driveline would need (negative while the wheels push the
    engine). Implementations return the engine torque including losses.
    """

    description: str

    def engine_torque_nm(
        self, gear_index: int, ideal_torque_nm: np.ndarray, engine_speed_radps: np.ndarray
    ) -> np.ndarray: ...

    def standstill_torque_nm(self, engine_speed_radps: np.ndarray) -> np.ndarray:
        """Engine torque needed to idle with the vehicle stopped and a gear engaged."""
        ...


class ConstantEfficiencyDriveline:
    """The same fixed efficiency in every gear; no load on the engine at standstill."""

    def __init__(self, efficiency: float) -> None:
        if not 0.0 < efficiency <= 1.0:
            raise DataValidationError(f"Driveline efficiency must be in (0, 1], got {efficiency}")
        self._efficiency = efficiency
        self.description = f"constant efficiency {efficiency:g}"

    def engine_torque_nm(
        self, gear_index: int, ideal_torque_nm: np.ndarray, engine_speed_radps: np.ndarray
    ) -> np.ndarray:
        return np.where(
            ideal_torque_nm >= 0.0, ideal_torque_nm / self._efficiency, ideal_torque_nm * self._efficiency
        )

    def standstill_torque_nm(self, engine_speed_radps: np.ndarray) -> np.ndarray:
        return np.zeros(np.shape(engine_speed_radps))
