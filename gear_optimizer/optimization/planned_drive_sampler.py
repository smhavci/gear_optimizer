"""Turns a planned speed-over-time curve into a one-second drive that stays on the plan's positions."""

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError

# Share of the distance the sampled drive has fallen behind the plan that is added to the next speed (1/s).
CORRECTION_PER_SECOND = 1.0
# Speeds at or below this are left alone, so that stops stay stops.
MINIMUM_CORRECTED_SPEED_MPS = 0.5


class PlannedDriveSampler:
    """Samples a plan whose speed changes in straight lines between arbitrary moments.

    The speed is read off the plan once a second. Between two readings the
    fuel model assumes a straight line, while the plan may have a peak or a
    dip there, so each second the sampled drive covers a little less or more
    road than the plan; over a long stop-and-go drive that would add up to
    metres. The shortfall so far is therefore fed back into the next speed
    reading. A plan whose speed only changes on whole seconds (such as a
    given drive itself) has no shortfall and is reproduced exactly.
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
        speed = plan_speed_mps[piece] + slope * into
        speed[0] = speed[-1] = 0.0
        travelled = 0.0
        for second in range(1, speed.size - 1):
            behind = position[second] - (travelled + 0.5 * (speed[second - 1] + speed[second]))
            if speed[second] > MINIMUM_CORRECTED_SPEED_MPS:
                speed[second] = max(speed[second] + CORRECTION_PER_SECOND * behind, 0.0)
            travelled += 0.5 * (speed[second - 1] + speed[second])
        sampled_position = np.concatenate([[0.0], np.cumsum(0.5 * (speed[1:] + speed[:-1]))])
        return DriveCycle(
            name=name,
            time_s=seconds,
            speed_mps=speed,
            grade=self.grade_at(reference, sampled_position),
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
