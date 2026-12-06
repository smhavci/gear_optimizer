"""Least-squares fit of per-gear torque loss to measured points."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.errors import DataValidationError

MINIMUM_POINTS_PER_GEAR = 10


@dataclass(frozen=True)
class GearLossPoints:
    """Measured points of one gear: input speed, input torque and torque lost."""

    input_speed_rpm: np.ndarray
    input_torque_nm: np.ndarray
    loss_nm: np.ndarray


@dataclass(frozen=True)
class TorqueLossCoefficients:
    """`loss = fixed + per_torque * torque + per_rpm * speed`, one entry per gear."""

    fixed_loss_nm: np.ndarray
    loss_per_torque: np.ndarray
    loss_nm_per_rpm: np.ndarray
    fit_rms_error_nm: np.ndarray


class TorqueLossFit:
    """Fits the three loss coefficients of every gear."""

    def fit(self, points_by_gear: list[GearLossPoints], where: str) -> TorqueLossCoefficients:
        fixed, per_torque, per_rpm, rms = [], [], [], []
        for gear_number, points in enumerate(points_by_gear, start=1):
            if points.loss_nm.size < MINIMUM_POINTS_PER_GEAR:
                raise DataValidationError(f"{where}: too few measured points for gear {gear_number}")
            design = np.column_stack([np.ones(points.loss_nm.size), points.input_torque_nm, points.input_speed_rpm])
            solution, *_ = np.linalg.lstsq(design, points.loss_nm, rcond=None)
            fixed.append(float(solution[0]))
            per_torque.append(float(solution[1]))
            per_rpm.append(float(solution[2]))
            rms.append(float(np.sqrt(np.mean((design @ solution - points.loss_nm) ** 2))))
        return TorqueLossCoefficients(
            fixed_loss_nm=np.asarray(fixed),
            loss_per_torque=np.asarray(per_torque),
            loss_nm_per_rpm=np.asarray(per_rpm),
            fit_rms_error_nm=np.asarray(rms),
        )
