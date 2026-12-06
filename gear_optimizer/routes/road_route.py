"""A real road as downloaded from the map and elevation services."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.errors import DataValidationError


@dataclass(frozen=True)
class RoadRoute:
    """Geometry, routing speed and elevation along one road.

    `east_m`/`north_m` are the road's points on a flat local map (metres from
    the first point); `distance_m` is the distance travelled to each of them.
    `map_speed_mps[i]` is the routing speed on the stretch between point i and
    i+1. Elevation is given at its own, coarser set of distances.
    """

    name: str
    distance_m: np.ndarray
    east_m: np.ndarray
    north_m: np.ndarray
    map_speed_mps: np.ndarray
    elevation_distance_m: np.ndarray
    elevation_m: np.ndarray
    # Map position of every road point, for drawing the road; absent for roads made up in tests.
    longitude_deg: np.ndarray | None = None
    latitude_deg: np.ndarray | None = None

    def __post_init__(self) -> None:
        points = self.distance_m.size
        for degrees in (self.longitude_deg, self.latitude_deg):
            if degrees is not None and degrees.shape != (points,):
                raise DataValidationError(f"{self.name}: map positions must match the road points")
        if points < 3 or self.east_m.shape != (points,) or self.north_m.shape != (points,):
            raise DataValidationError(f"{self.name}: road needs at least three points with matching coordinates")
        if self.distance_m[0] != 0.0 or np.any(np.diff(self.distance_m) <= 0.0):
            raise DataValidationError(f"{self.name}: distance along the road must start at 0 and increase")
        if self.map_speed_mps.shape != (points - 1,) or np.any(self.map_speed_mps <= 0.0):
            raise DataValidationError(f"{self.name}: every stretch of road needs a positive routing speed")
        if self.elevation_distance_m.shape != self.elevation_m.shape or self.elevation_m.size < 2:
            raise DataValidationError(f"{self.name}: elevation needs matching distances and at least two points")
        if np.any(np.diff(self.elevation_distance_m) <= 0.0) or not np.all(np.isfinite(self.elevation_m)):
            raise DataValidationError(f"{self.name}: elevation distances must increase and values be finite")

    @property
    def length_m(self) -> float:
        return float(self.distance_m[-1])
