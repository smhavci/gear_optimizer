"""Reads the files written by `scripts/download_route.py` into a RoadRoute."""

import json
from pathlib import Path

import numpy as np

from gear_optimizer.errors import DataNotFoundError, DataValidationError
from gear_optimizer.routes.road_route import RoadRoute

EARTH_RADIUS_M = 6_371_000.0
PLAUSIBLE_ELEVATION_M = (-450.0, 6000.0)


class RoadRouteReader:
    """Maps the routing-service and elevation-service answers to a RoadRoute.

    Points of the road that coincide with the previous one are dropped. A
    stretch whose routing speed is missing or zero takes the speed of the
    stretch before it. The elevation file's own distances are rescaled to the
    road length computed here, which differs from it only by rounding.
    """

    def read(self, name: str, road_path: Path, elevation_path: Path) -> RoadRoute:
        road = self._load(road_path)
        elevation = self._load(elevation_path)
        try:
            route = road["routes"][0]
            coordinates = route["geometry"]["coordinates"]
            speeds = route["legs"][0]["annotation"]["speed"]
            elevation_points = elevation["points"]
        except (KeyError, IndexError, TypeError) as error:
            raise DataValidationError(f"{name}: route files do not have the expected structure ({error})") from error
        if len(route["legs"]) != 1 or len(speeds) != len(coordinates) - 1:
            raise DataValidationError(f"{name}: expected one leg with one speed per stretch of road")
        longitude = self._numbers([point[0] for point in coordinates], f"{name} longitude")
        latitude = self._numbers([point[1] for point in coordinates], f"{name} latitude")
        speed = self._numbers(speeds, f"{name} routing speed")
        if np.any(np.abs(latitude) > 90.0) or np.any(np.abs(longitude) > 180.0):
            raise DataValidationError(f"{name}: coordinates are outside the globe")
        # Flat local map: accurate to well under 1 % over a few hundred kilometres at these latitudes.
        east = np.radians(longitude - longitude[0]) * EARTH_RADIUS_M * np.cos(np.radians(latitude.mean()))
        north = np.radians(latitude - latitude[0]) * EARTH_RADIUS_M
        stretch = np.hypot(np.diff(east), np.diff(north))
        if np.any(speed < 0.0):
            raise DataValidationError(f"{name}: routing speed must not be negative")
        for index in range(speed.size):
            if speed[index] <= 0.0:
                speed[index] = speed[index - 1] if index > 0 else speed[speed > 0.0][0]
        keep = stretch > 0.0
        point_keep = np.concatenate([[True], keep])
        distance = np.concatenate([[0.0], np.cumsum(stretch[keep])])
        heights = self._numbers([point["elevation_m"] for point in elevation_points], f"{name} elevation")
        height_distance = self._numbers([point["distance_m"] for point in elevation_points], f"{name} elevation distance")
        low, high = PLAUSIBLE_ELEVATION_M
        if np.any(heights < low) or np.any(heights > high):
            raise DataValidationError(f"{name}: elevation outside {low} to {high} m")
        if height_distance[-1] <= 0.0 or abs(height_distance[-1] / distance[-1] - 1.0) > 0.02:
            raise DataValidationError(f"{name}: elevation file does not belong to this road (length differs)")
        return RoadRoute(
            name=name,
            distance_m=distance,
            east_m=east[point_keep],
            north_m=north[point_keep],
            map_speed_mps=speed[keep],
            elevation_distance_m=height_distance * distance[-1] / height_distance[-1],
            elevation_m=heights,
            longitude_deg=longitude[point_keep],
            latitude_deg=latitude[point_keep],
        )

    @staticmethod
    def _load(path: Path) -> dict:
        try:
            content = json.loads(path.read_text(encoding="utf-8"))
        except OSError as error:
            raise DataNotFoundError(f"{path.name}: could not be read ({error})") from error
        except json.JSONDecodeError as error:
            raise DataValidationError(f"{path.name}: not valid JSON ({error})") from error
        if not isinstance(content, dict):
            raise DataValidationError(f"{path.name}: expected a JSON object")
        return content

    @staticmethod
    def _numbers(values: list, where: str) -> np.ndarray:
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in values):
            raise DataValidationError(f"{where}: holds a value that is not a number")
        array = np.asarray(values, dtype=float)
        if not np.all(np.isfinite(array)):
            raise DataValidationError(f"{where}: holds a value that is not finite")
        return array
