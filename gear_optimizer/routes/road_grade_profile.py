"""The slope of a road along its length, from the elevation of the terrain under it."""

import numpy as np

from gear_optimizer.errors import DataValidationError
from gear_optimizer.routes.road_route import RoadRoute

# SRTM heights are whole metres on a 30 m grid; averaging over this length removes the staircase.
ELEVATION_SMOOTHING_LENGTH_M = 500.0


class RoadGradeProfile:
    """Slope (rise over run) at any distance along a road.

    The elevation is averaged over 500 m and differentiated. Satellite
    elevation follows the terrain, not the road, so cuttings, viaducts and
    tunnels show slopes the road does not have; when a `maximum_grade` is
    given (the design limit of the road's class) steeper values are cut back
    to it. Cutting changes the total height difference of the road slightly.
    """

    def __init__(self, route: RoadRoute, maximum_grade: float | None = None) -> None:
        if maximum_grade is not None and not 0.0 < maximum_grade < 1.0:
            raise DataValidationError(f"{route.name}: maximum grade must be a fraction between 0 and 1")
        distance, height = route.elevation_distance_m, route.elevation_m
        spacing = float(np.median(np.diff(distance)))
        half = max(int(round(0.5 * ELEVATION_SMOOTHING_LENGTH_M / spacing)), 0)
        padded = np.concatenate([np.full(half, height[0]), height, np.full(half, height[-1])])
        smooth = np.convolve(padded, np.ones(2 * half + 1) / (2 * half + 1), mode="valid")
        grade = np.gradient(smooth, distance)
        self.unlimited_grade = grade
        self.limited_share = 0.0
        if maximum_grade is not None:
            self.limited_share = float(np.mean(np.abs(grade) > maximum_grade))
            grade = np.clip(grade, -maximum_grade, maximum_grade)
        self.distance_m = distance
        self.grade = grade

    def at(self, position_m: np.ndarray) -> np.ndarray:
        return np.interp(position_m, self.distance_m, self.grade)

    @property
    def total_climb_m(self) -> float:
        mean_grade = 0.5 * (self.grade[1:] + self.grade[:-1])
        return float(np.sum(np.maximum(mean_grade * np.diff(self.distance_m), 0.0)))
