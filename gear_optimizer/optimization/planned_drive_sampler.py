"""Turns a planned speed-over-time curve into a one-second drive that stays on the plan's positions."""

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError
from gear_optimizer.routes.acceleration_envelope import AccelerationEnvelope

# Share of the distance the sampled drive has fallen behind the plan that is added to the next speed (1/s).
CORRECTION_PER_SECOND = 1.0
# Speeds at or below this are left alone, so that stops stay stops while slow creeps stay on position.
MINIMUM_CORRECTED_SPEED_MPS = 0.05


class PlannedDriveSampler:
    """Samples a plan whose speed changes in straight lines between arbitrary moments.

    The speed is read off the plan once a second. Between two readings the
    fuel model assumes a straight line, while the plan may have a peak or a
    dip there, so each second the sampled drive covers a little less or more
    road than the plan; over a long stop-and-go drive that would add up to
    metres. The shortfall so far is therefore fed back into the next speed
    reading while respecting any supplied physical bounds (acceleration
    envelope, speed ceiling, or leader position). A plan whose speed only
    changes on whole seconds (such as a given drive itself) has no shortfall
    and is reproduced exactly.
    """

    def sample(
        self,
        name: str,
        plan_time_s: np.ndarray,
        plan_speed_mps: np.ndarray,
        reference: DriveCycle,
        *,
        envelope: AccelerationEnvelope | None = None,
        speed_ceiling_reference: DriveCycle | None = None,
        max_position_m: np.ndarray | None = None,
        max_acceleration_mps2: float | None = None,
        max_braking_mps2: float | None = None,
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
        ceiling_pos: np.ndarray | None = None
        ceiling_sq: np.ndarray | None = None
        if speed_ceiling_reference is not None:
            ref_v = speed_ceiling_reference.speed_mps
            ref_pos = np.concatenate([[0.0], np.cumsum(0.5 * (ref_v[1:] + ref_v[:-1]))])
            ceiling_pos, first_index = np.unique(ref_pos, return_index=True)
            ceiling_sq = ref_v[first_index] ** 2
        has_bounds = any(
            bound is not None
            for bound in (envelope, ceiling_pos, max_position_m, max_acceleration_mps2, max_braking_mps2)
        )
        exact_whole_seconds = np.allclose(plan_time_s - plan_time_s[0], np.arange(plan_time_s.size, dtype=float), atol=1e-9)
        travelled = 0.0
        for second in range(1, speed.size - 1):
            prev = float(speed[second - 1])
            candidate = float(speed[second])
            behind = position[second] - (travelled + 0.5 * (prev + candidate))
            if candidate > MINIMUM_CORRECTED_SPEED_MPS:
                candidate = max(candidate + CORRECTION_PER_SECOND * behind, 0.0)
            if has_bounds and not (exact_whole_seconds and abs(behind) < 1e-9):
                candidate = self._clamp_speed(
                    candidate,
                    prev,
                    travelled,
                    second,
                    envelope,
                    ceiling_pos,
                    ceiling_sq,
                    max_position_m,
                    max_acceleration_mps2,
                    max_braking_mps2,
                )
            speed[second] = candidate
            travelled += 0.5 * (prev + candidate)
        sampled_position = np.concatenate([[0.0], np.cumsum(0.5 * (speed[1:] + speed[:-1]))])
        return DriveCycle(
            name=name,
            time_s=seconds,
            speed_mps=speed,
            grade=self.grade_at(reference, sampled_position),
        )

    @staticmethod
    def _clamp_speed(
        candidate: float,
        prev: float,
        travelled: float,
        second: int,
        envelope: AccelerationEnvelope | None,
        ceiling_pos: np.ndarray | None,
        ceiling_sq: np.ndarray | None,
        max_position_m: np.ndarray | None,
        max_acceleration_mps2: float | None,
        max_braking_mps2: float | None,
    ) -> float:
        low = 0.0
        high = np.inf
        if envelope is not None:
            low = max(low, prev - envelope.maximum_braking_mps2)
            # Fixed-point upper bound so candidate - prev <= max_accel(0.5 * (prev + candidate)).
            upper = prev + float(envelope.maximum_acceleration_mps2(prev))
            for _ in range(3):
                upper = prev + float(envelope.maximum_acceleration_mps2(0.5 * (prev + upper)))
            high = min(high, upper)
        if max_braking_mps2 is not None:
            low = max(low, prev - max_braking_mps2)
        if max_acceleration_mps2 is not None:
            high = min(high, prev + max_acceleration_mps2)
        v = float(np.clip(candidate, low, high))
        if ceiling_pos is not None and ceiling_sq is not None:
            next_pos = travelled + 0.5 * (prev + v)
            ceil_v = float(np.sqrt(max(float(np.interp(next_pos, ceiling_pos, ceiling_sq)), 0.0)))
            if v > ceil_v:
                # Exact bisection for largest x in [0, v] with x <= ceiling(travelled + 0.5 * (prev + x)).
                lo, hi = 0.0, v
                for _ in range(24):
                    mid = 0.5 * (lo + hi)
                    c_mid = float(np.sqrt(max(float(np.interp(travelled + 0.5 * (prev + mid), ceiling_pos, ceiling_sq)), 0.0)))
                    if mid <= c_mid:
                        lo = mid
                    else:
                        hi = mid
                v = lo
        if max_position_m is not None and second < max_position_m.size:
            brake = max_braking_mps2 if max_braking_mps2 is not None else np.inf
            if not PlannedDriveSampler._stays_behind_under_braking(
                v, prev, travelled, second, max_position_m, brake
            ):
                # Multi-step braking-distance bisection in [low, v]: guarantees BOTH
                # v >= low (braking limit never exceeded) AND follower_pos <= leader_pos
                # at this second and every subsequent braking second.
                if PlannedDriveSampler._stays_behind_under_braking(
                    low, prev, travelled, second, max_position_m, brake
                ):
                    lo, hi = low, v
                    for _ in range(24):
                        mid = 0.5 * (lo + hi)
                        if PlannedDriveSampler._stays_behind_under_braking(
                            mid, prev, travelled, second, max_position_m, brake
                        ):
                            lo = mid
                        else:
                            hi = mid
                    v = lo
                else:
                    pos_cap = max(0.0, 2.0 * (float(max_position_m[second]) - travelled) - prev)
                    v = min(v, pos_cap)
        return max(v, 0.0)

    @staticmethod
    def _stays_behind_under_braking(
        v_now: float,
        prev: float,
        travelled: float,
        second: int,
        max_position_m: np.ndarray,
        max_braking_mps2: float,
    ) -> bool:
        """True iff choosing `v_now` at `second` stays <= `max_position_m` now and under max legal braking."""
        pos = travelled + 0.5 * (prev + v_now)
        if pos > float(max_position_m[second]) + 1e-12:
            return False
        if not np.isfinite(max_braking_mps2) or max_braking_mps2 <= 0.0:
            if second + 1 < max_position_m.size:
                return pos + 0.5 * v_now <= float(max_position_m[second + 1]) + 1e-12
            return True
        v = v_now
        t = second
        while v > 1e-9 and t + 1 < max_position_m.size:
            v_next = max(v - max_braking_mps2, 0.0)
            pos += 0.5 * (v + v_next)
            t += 1
            if pos > float(max_position_m[t]) + 1e-12:
                return False
            v = v_next
        return True

    @staticmethod
    def grade_at(reference: DriveCycle, where_m: np.ndarray) -> np.ndarray | None:
        """Slope of the reference drive's road at the given distances from its start."""
        if reference.grade is None:
            return None
        speed = reference.speed_mps
        position = np.concatenate([[0.0], np.cumsum(0.5 * (speed[1:] + speed[:-1]))])
        distinct, first_index = np.unique(position, return_index=True)
        return np.interp(where_m, distinct, reference.grade[first_index])
