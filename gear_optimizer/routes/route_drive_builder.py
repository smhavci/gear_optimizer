"""Turns a road into the second-by-second drive a car would make on it with no traffic."""

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError
from gear_optimizer.routes.acceleration_envelope import AccelerationEnvelope
from gear_optimizer.routes.road_route import RoadRoute

STANDARD_GRAVITY_MPS2 = 9.80665
# Comfortable sideways acceleration in a bend: published values run from 0.2 g to 0.3 g
# (Glaser et al., American Control Conference 2010); the middle of that range is used.
COMFORT_LATERAL_ACCELERATION_G = 0.25
GRID_STEP_M = 10.0
# A bend's radius is that of the circle through three road points this far apart.
CURVE_BASELINE_M = 30.0
# SRTM heights are whole metres on a 30 m grid; averaging over this length removes the staircase.
ELEVATION_SMOOTHING_LENGTH_M = 500.0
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

    def build(self, route: RoadRoute) -> DriveCycle:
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
        grade_distance, grade = self._grade(route)
        return DriveCycle(
            name=route.name,
            time_s=np.arange(len(speeds), dtype=float),
            speed_mps=np.asarray(speeds),
            grade=np.interp(np.asarray(positions), grade_distance, grade),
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

        (x1, y1), (x2, y2), (x3, y3) = point(grid - CURVE_BASELINE_M), point(grid), point(grid + CURVE_BASELINE_M)
        side_a = np.hypot(x2 - x1, y2 - y1)
        side_b = np.hypot(x3 - x2, y3 - y2)
        side_c = np.hypot(x3 - x1, y3 - y1)
        twice_area = np.abs((x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1))
        with np.errstate(divide="ignore", invalid="ignore"):
            radius = side_a * side_b * side_c / (2.0 * twice_area)
        return np.where(twice_area > 1e-9, radius, np.inf)

    @staticmethod
    def _grade(route: RoadRoute) -> tuple[np.ndarray, np.ndarray]:
        distance, height = route.elevation_distance_m, route.elevation_m
        spacing = float(np.median(np.diff(distance)))
        half = max(int(round(0.5 * ELEVATION_SMOOTHING_LENGTH_M / spacing)), 0)
        padded = np.concatenate([np.full(half, height[0]), height, np.full(half, height[-1])])
        smooth = np.convolve(padded, np.ones(2 * half + 1) / (2 * half + 1), mode="valid")
        return distance, np.gradient(smooth, distance)
