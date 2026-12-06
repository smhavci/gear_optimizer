"""Driveline losses taken from a transmission measured on a test stand."""

import numpy as np

from gear_optimizer.errors import DataValidationError


class MeasuredTorqueLossDriveline:
    """Per-gear torque loss that grows linearly with the transmitted torque.

    For each gear the loss at the transmission input is modelled as
    `fixed_loss_nm + proportional_loss * |input torque|`, with both numbers
    fitted to measured points. The EPA found the loss to depend little on speed
    (90 % of its points lie within 1 Nm of the per-gear average at the same
    torque), so speed is not a variable here.
    """

    def __init__(
        self,
        description: str,
        fixed_loss_nm: np.ndarray,
        proportional_loss: np.ndarray,
        fit_rms_error_nm: np.ndarray,
        idle_in_drive_torque_nm: float,
    ) -> None:
        if not (fixed_loss_nm.shape == proportional_loss.shape == fit_rms_error_nm.shape) or fixed_loss_nm.ndim != 1:
            raise DataValidationError(f"{description}: loss coefficients must be one value per gear")
        if np.any(fixed_loss_nm < 0.0) or np.any(proportional_loss < 0.0) or np.any(proportional_loss >= 0.5):
            raise DataValidationError(f"{description}: fitted loss coefficients are not physically plausible")
        if idle_in_drive_torque_nm < 0.0:
            raise DataValidationError(f"{description}: idle torque must not be negative")
        self.description = description
        self.fixed_loss_nm = fixed_loss_nm
        self.proportional_loss = proportional_loss
        self.fit_rms_error_nm = fit_rms_error_nm
        self.idle_in_drive_torque_nm = idle_in_drive_torque_nm

    @property
    def gear_count(self) -> int:
        return int(self.fixed_loss_nm.shape[0])

    def engine_torque_nm(self, gear_index: int, ideal_torque_nm: np.ndarray) -> np.ndarray:
        """Solve `input = ideal + fixed + proportional * |input|` for the input torque."""
        if not 0 <= gear_index < self.gear_count:
            raise DataValidationError(f"{self.description}: no loss data for gear {gear_index + 1}")
        fixed = self.fixed_loss_nm[gear_index]
        proportional = self.proportional_loss[gear_index]
        base = ideal_torque_nm + fixed
        return np.where(base >= 0.0, base / (1.0 - proportional), base / (1.0 + proportional))
