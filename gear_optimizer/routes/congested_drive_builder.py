"""Turns a road into a rush-hour drive by repeating measured stop-and-go driving along it."""

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError
from gear_optimizer.routes.road_grade_profile import RoadGradeProfile
from gear_optimizer.routes.road_route import RoadRoute

MAXIMUM_DRIVE_SECONDS = 100_000


class CongestedDriveBuilder:
    """Rush-hour drive along a road.

    The speed does not come from the map: a fixed pattern of measured drive
    cycles (each starting and ending at rest) is repeated until the road's
    length is covered, and the car then brakes to a stop no harder than the
    hardest braking in the pattern. Only the road's length and slope are used,
    so bends and the map's speeds play no part.
    """

    def __init__(self, pattern: list[DriveCycle]) -> None:
        if not pattern:
            raise DataValidationError("Congested drive needs at least one reference cycle")
        for cycle in pattern:
            if cycle.speed_mps[0] != 0.0 or cycle.speed_mps[-1] != 0.0 or cycle.distance_m <= 0.0:
                raise DataValidationError(f"{cycle.name}: a traffic pattern cycle must start and end at rest and move")
        # Every cycle starts at rest where the one before ended, so its first sample is dropped.
        self._pattern_speed = np.concatenate([cycle.speed_mps[1:] for cycle in pattern])
        self._braking_mps2 = float(-min(np.diff(cycle.speed_mps).min() for cycle in pattern))
        distance = sum(cycle.distance_m for cycle in pattern)
        duration = sum(cycle.duration_s for cycle in pattern)
        self.pattern_mean_speed_mps = distance / duration

    def build(self, route: RoadRoute, grade_profile: RoadGradeProfile) -> DriveCycle:
        speeds, positions = [0.0], [0.0]
        speed, position, index = 0.0, 0.0, 0
        while True:
            if len(speeds) > MAXIMUM_DRIVE_SECONDS:
                raise DataValidationError(f"{route.name}: the drive does not reach the end of the road")
            target = float(self._pattern_speed[index % self._pattern_speed.size])
            index += 1
            stopping_distance = target**2 / (2.0 * self._braking_mps2)
            if position + 0.5 * (speed + target) + stopping_distance >= route.length_m:
                break
            position += 0.5 * (speed + target)
            speed = target
            speeds.append(speed)
            positions.append(position)
        while speed > 0.0:
            new_speed = max(speed - self._braking_mps2, 0.0)
            position = min(position + 0.5 * (speed + new_speed), route.length_m)
            speed = new_speed
            speeds.append(speed)
            positions.append(position)
        if len(speeds) < 2:
            raise DataValidationError(f"{route.name}: road is too short for a drive")
        return DriveCycle(
            name=route.name,
            time_s=np.arange(len(speeds), dtype=float),
            speed_mps=np.asarray(speeds),
            grade=grade_profile.at(np.asarray(positions)),
        )
