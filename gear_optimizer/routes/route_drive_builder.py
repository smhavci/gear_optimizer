"""Turns a road into the second-by-second drive a car would make on it with no traffic."""

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError
from gear_optimizer.routes.acceleration_envelope import AccelerationEnvelope
from gear_optimizer.routes.road_grade_profile import RoadGradeProfile
from gear_optimizer.routes.road_route import RoadRoute

STANDARD_GRAVITY_MPS2 = 9.80665
# Comfortable sideways acceleration in a bend: published values run from 0.2 g to 0.3 g
# (Glaser et al., American Control Conference 2010); the middle of that range is used.
COMFORT_LATERAL_ACCELERATION_G = 0.25
GRID_STEP_M = 10.0
# Shortest distance between the three road points a bend's radius is measured through.
CURVE_BASELINE_M = 30.0
MAXIMUM_DRIVE_SECONDS = 100_000
END_TOLERANCE_M = 1.0


class RouteDriveBuilder:
    """Idealised free-flow drive along a road.

    At every point the car aims for the lower of the map's routing speed and
    the speed at which the bend there gives the comfort sideways acceleration.
    It speeds up and brakes no harder than the acceleration envelope allows,
    starts and ends at rest, and meets no traffic, junction stops or signals.
    The road's slope comes from smoothed elevation.
    """

    def __init__(self, envelope: AccelerationEnvelope) -> None:
        self._envelope = envelope

    def build(self, route: RoadRoute, grade_profile: RoadGradeProfile) -> DriveCycle:
        grid = np.append(np.arange(0.0, route.length_m, GRID_STEP_M), route.length_m)
        if grid[-1] - grid[-2] < 1e-6:
            grid = grid[:-1]
        # Between grid points the speed limit is read off its square, which is what changes
        # evenly with distance under a steady acceleration or braking.
        limit_squared = self._speed_limit(route, grid) ** 2
        speeds, positions = [0.0], [0.0]
        speed, position = 0.0, 0.0
        while position < route.length_m - END_TOLERANCE_M:
            if len(speeds) > MAXIMUM_DRIVE_SECONDS:
                raise DataValidationError(f"{route.name}: the drive does not reach the end of the road")
            free = speed + float(self._envelope.maximum_acceleration_mps2(speed))
            new_speed = free
            for _ in range(4):
                ahead = min(position + 0.5 * (speed + new_speed), route.length_m)
                new_speed = min(free, float(np.sqrt(np.interp(ahead, grid, limit_squared))))
            if new_speed < 0.2 and speed < 0.2:
                break  # the remaining metre or two is the stop itself
            position = min(position + 0.5 * (speed + new_speed), route.length_m)
            speed = new_speed
            speeds.append(speed)
            positions.append(position)
        speeds.append(0.0)
        positions.append(positions[-1])
        return DriveCycle(
            name=route.name,
            time_s=np.arange(len(speeds), dtype=float),
            speed_mps=np.asarray(speeds),
            grade=grade_profile.at(np.asarray(positions)),
        )

    def _speed_limit(self, route: RoadRoute, grid: np.ndarray) -> np.ndarray:
        """Highest speed at each grid point that the map, the bends and the braking limit allow."""
        stretch = np.clip(np.searchsorted(route.distance_m, grid, side="right") - 1, 0, route.map_speed_mps.size - 1)
        lateral = COMFORT_LATERAL_ACCELERATION_G * STANDARD_GRAVITY_MPS2
        limit = np.minimum(route.map_speed_mps[stretch], np.sqrt(lateral * self._bend_radius(route, grid)))
        limit[0] = limit[-1] = 0.0
        step = np.diff(grid)
        braking = self._envelope.maximum_braking_mps2
        for index in range(grid.size - 2, -1, -1):
            limit[index] = min(limit[index], np.sqrt(limit[index + 1] ** 2 + 2.0 * braking * step[index]))
        for index in range(grid.size - 1):
            gain = float(self._envelope.maximum_acceleration_mps2(limit[index]))
            limit[index + 1] = min(limit[index + 1], np.sqrt(limit[index] ** 2 + 2.0 * gain * step[index]))
        return limit

    @staticmethod
    def _bend_radius(route: RoadRoute, grid: np.ndarray) -> np.ndarray:
        def point(distance: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            clipped = np.clip(distance, 0.0, route.length_m)
            return np.interp(clipped, route.distance_m, route.east_m), np.interp(clipped, route.distance_m, route.north_m)

        # The map draws a bend as a chain of straight lines whose corners lie on the real bend. The
        # radius is therefore measured at each corner, through the corner and one point on either
        # side: the neighbouring corner, or a point 30 m along when the neighbour is nearer than
        # that. Measuring across a corner with a baseline shorter than the lines would turn every
        # corner of a gentle motorway bend into a hairpin.
        corner = route.distance_m[1:-1]
        back = np.maximum(np.diff(route.distance_m)[:-1], CURVE_BASELINE_M)
        ahead = np.maximum(np.diff(route.distance_m)[1:], CURVE_BASELINE_M)
        (x1, y1), (x2, y2), (x3, y3) = point(corner - back), point(corner), point(corner + ahead)
        side_a = np.hypot(x2 - x1, y2 - y1)
        side_b = np.hypot(x3 - x2, y3 - y2)
        side_c = np.hypot(x3 - x1, y3 - y1)
        twice_area = np.abs((x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1))
        with np.errstate(divide="ignore", invalid="ignore"):
            curvature = np.where(twice_area > 1e-9, 2.0 * twice_area / (side_a * side_b * side_c), 0.0)
        curvature_at_points = np.concatenate([[0.0], curvature, [0.0]])
        along = np.interp(grid, route.distance_m, curvature_at_points)
        with np.errstate(divide="ignore"):
            return np.where(along > 1e-9, 1.0 / along, np.inf)
