"""Turns a planned speed-over-time curve into a one-second drive that covers exactly the same road."""

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError


class PlannedDriveSampler:
    """Samples a plan whose speed changes in straight lines between arbitrary moments.

    Reading the speed off the plan once a second would lose a little
    distance at every peak and gain a little in every dip, and over a long
    stop-and-go drive the car would drift metres away from where the plan
    has it. Instead the plan's exact position is taken at every whole
    second; the distance covered in each second is thereby exact. The speed
    reported at a second is the mean of the second before and the second
    after, so the drive's own distance (which the fuel model integrates with
    the trapezoidal rule) follows the plan without drift. A second of
    standing is added at either end when the plan starts or ends moving.
    """

    def sample(
        self, name: str, plan_time_s: np.ndarray, plan_speed_mps: np.ndarray, reference: DriveCycle
    ) -> DriveCycle:
        if plan_time_s.size < 2 or plan_time_s.shape != plan_speed_mps.shape or np.any(np.diff(plan_time_s) < 0.0):
            raise DataValidationError(f"{name}: plan needs matching times and speeds with time not running backwards")
        duration = np.diff(plan_time_s)
        plan_position = np.concatenate([[0.0], np.cumsum(0.5 * (plan_speed_mps[1:] + plan_speed_mps[:-1]) * duration)])
        seconds = np.arange(int(np.ceil(plan_time_s[-1] - plan_time_s[0] - 1e-9)) + 1, dtype=float)
        piece = np.clip(np.searchsorted(plan_time_s, plan_time_s[0] + seconds, side="right") - 1, 0, duration.size - 1)
        into = np.clip(plan_time_s[0] + seconds - plan_time_s[piece], 0.0, duration[piece])
        with np.errstate(divide="ignore", invalid="ignore"):
            slope = np.where(duration[piece] > 0.0, (plan_speed_mps[piece + 1] - plan_speed_mps[piece]) / duration[piece], 0.0)
        position = plan_position[piece] + plan_speed_mps[piece] * into + 0.5 * slope * into**2
        position[-1] = plan_position[-1]
        covered = np.concatenate([[0.0], np.diff(position), [0.0]])
        if covered[1] > 0.0:
            covered = np.concatenate([[0.0], covered])
        if covered[-2] > 0.0:
            covered = np.concatenate([covered, [0.0]])
        speed = 0.5 * (covered[1:] + covered[:-1])
        speed[0] = speed[-1] = 0.0
        travelled = np.concatenate([[0.0], np.cumsum(0.5 * (speed[1:] + speed[:-1]))])
        return DriveCycle(
            name=name,
            time_s=np.arange(speed.size, dtype=float),
            speed_mps=speed,
            grade=self.grade_at(reference, travelled),
        )

    @staticmethod
    def grade_at(reference: DriveCycle, where_m: np.ndarray) -> np.ndarray | None:
        """Slope of the reference drive's road at the given distances from its start."""
        if reference.grade is None:
            return None
        speed = reference.speed_mps
        position = np.concatenate([[0.0], np.cumsum(0.5 * (speed[1:] + speed[:-1]))])
        distinct, first_index = np.unique(position, return_index=True)
        return np.interp(where_m, distinct, reference.grade[first_index])
