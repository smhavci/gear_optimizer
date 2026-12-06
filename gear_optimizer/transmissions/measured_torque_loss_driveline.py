"""Driveline losses taken from a transmission measured on a test stand."""

import numpy as np

from gear_optimizer.errors import DataValidationError
from gear_optimizer.units import RPM_PER_RADIAN_PER_SECOND

REFERENCE_SPEED_RPM = 1500.0
REFERENCE_TORQUE_NM = 50.0


class MeasuredTorqueLossDriveline:
    """Per-gear torque loss fitted to measured efficiency points.

    For each gear the loss at the transmission input is modelled as
    `fixed + per_torque * |input torque| + per_rpm * input speed`, with the
    three numbers found by least squares on the measured points of that gear.

    The engine torque needed to hold the vehicle at standstill in gear comes
    from a direct measurement when there is one. Otherwise it is the torque
    converter's stall torque, (idle rpm / K)^2 from its measured K factor, plus
    the fitted loss of first gear at that speed. When no stall K factor was
    measured either, only the fitted loss is counted, which understates it.

    A transmission measured without its differential gets a constant
    differential efficiency applied on the wheel side.
    """

    def __init__(
        self,
        description: str,
        fixed_loss_nm: np.ndarray,
        loss_per_torque: np.ndarray,
        loss_nm_per_rpm: np.ndarray,
        fit_rms_error_nm: np.ndarray,
        measured_standstill_torque_nm: float | None = None,
        stall_k_factor_rpm_per_sqrt_nm: float | None = None,
        separate_differential_efficiency: float = 1.0,
    ) -> None:
        if not 0.9 <= separate_differential_efficiency <= 1.0:
            raise DataValidationError(f"{description}: differential efficiency must be between 0.9 and 1")
        self.separate_differential_efficiency = separate_differential_efficiency
        shapes = {fixed_loss_nm.shape, loss_per_torque.shape, loss_nm_per_rpm.shape, fit_rms_error_nm.shape}
        if len(shapes) != 1 or fixed_loss_nm.ndim != 1:
            raise DataValidationError(f"{description}: loss coefficients must be one value per gear")
        if np.any(loss_per_torque < 0.0) or np.any(loss_per_torque >= 0.5):
            raise DataValidationError(f"{description}: fitted torque-proportional loss is not plausible")
        reference_loss = (
            fixed_loss_nm + loss_per_torque * REFERENCE_TORQUE_NM + loss_nm_per_rpm * REFERENCE_SPEED_RPM
        )
        if np.any(reference_loss <= 0.0):
            raise DataValidationError(f"{description}: fitted loss is not positive at a typical operating point")
        if measured_standstill_torque_nm is not None and stall_k_factor_rpm_per_sqrt_nm is not None:
            raise DataValidationError(f"{description}: give a measured standstill torque or a stall K factor, not both")
        for value in (measured_standstill_torque_nm, stall_k_factor_rpm_per_sqrt_nm):
            if value is not None and value <= 0.0:
                raise DataValidationError(f"{description}: standstill data must be positive")
        self.description = description
        self.fixed_loss_nm = fixed_loss_nm
        self.loss_per_torque = loss_per_torque
        self.loss_nm_per_rpm = loss_nm_per_rpm
        self.fit_rms_error_nm = fit_rms_error_nm
        self.measured_standstill_torque_nm = measured_standstill_torque_nm
        self.stall_k_factor_rpm_per_sqrt_nm = stall_k_factor_rpm_per_sqrt_nm

    @property
    def gear_count(self) -> int:
        return int(self.fixed_loss_nm.shape[0])

    def engine_torque_nm(
        self, gear_index: int, ideal_torque_nm: np.ndarray, engine_speed_radps: np.ndarray
    ) -> np.ndarray:
        """Solve `input = ideal + fixed + per_rpm * speed + per_torque * |input|` for the input torque."""
        if not 0 <= gear_index < self.gear_count:
            raise DataValidationError(f"{self.description}: no loss data for gear {gear_index + 1}")
        speed_rpm = np.asarray(engine_speed_radps) * RPM_PER_RADIAN_PER_SECOND
        differential = self.separate_differential_efficiency
        after_differential = np.where(ideal_torque_nm >= 0.0, ideal_torque_nm / differential, ideal_torque_nm * differential)
        base = after_differential + self.fixed_loss_nm[gear_index] + self.loss_nm_per_rpm[gear_index] * speed_rpm
        per_torque = self.loss_per_torque[gear_index]
        return np.where(base >= 0.0, base / (1.0 - per_torque), base / (1.0 + per_torque))

    def standstill_torque_nm(self, engine_speed_radps: np.ndarray) -> np.ndarray:
        speed = np.asarray(engine_speed_radps, dtype=float)
        if self.measured_standstill_torque_nm is not None:
            return np.full(speed.shape, self.measured_standstill_torque_nm)
        if self.stall_k_factor_rpm_per_sqrt_nm is None:
            converter_torque = np.zeros(speed.shape)
        else:
            converter_torque = (speed * RPM_PER_RADIAN_PER_SECOND / self.stall_k_factor_rpm_per_sqrt_nm) ** 2
        base = converter_torque + self.fixed_loss_nm[0] + self.loss_nm_per_rpm[0] * speed * RPM_PER_RADIAN_PER_SECOND
        return np.maximum(base / (1.0 - self.loss_per_torque[0]), 0.0)
