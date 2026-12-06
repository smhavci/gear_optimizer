"""Downloads the road and the elevation of one study route, once, into data/raw/routes/.

Run from the repository root with:
    uv run python -m scripts.download_route <route id>
Two public services are asked:
- the OSRM demo server (OpenStreetMap data) for the road geometry and the routing speed of every segment;
- Open Topo Data (NASA SRTM, 30 m) for the elevation at points spaced about 100 m along the road.
The raw answers are stored unchanged; everything else reads those files, so no network is needed later.
Only the route's town-centre coordinates and points on the road are sent.
"""

import json
import math
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

OSRM_URL = (
    "https://router.project-osrm.org/route/v1/driving/{start_lon},{start_lat};{end_lon},{end_lat}"
    "?overview=full&geometries=geojson&annotations=distance,duration,speed&steps=false"
)
ELEVATION_URL = "https://api.opentopodata.org/v1/srtm30m"
ELEVATION_SPACING_M = 100.0
ELEVATION_POINTS_PER_REQUEST = 100
SECONDS_BETWEEN_REQUESTS = 1.1
EARTH_RADIUS_M = 6_371_000.0
USER_AGENT = "route-elevation-study/1.0"
TIMEOUT_S = 60


def _get_json(url: str, body: bytes | None = None) -> dict:
    request = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
    if body is not None:
        request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return json.loads(response.read().decode("utf-8"))


def _distance_m(first: list[float], second: list[float]) -> float:
    """Great-circle distance between two [longitude, latitude] points."""
    lon1, lat1, lon2, lat2 = (math.radians(value) for value in (*first, *second))
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def _points_along(coordinates: list[list[float]], spacing_m: float) -> list[dict]:
    """Points every `spacing_m` along the road, with their distance from the start."""
    points = [{"distance_m": 0.0, "latitude": coordinates[0][1], "longitude": coordinates[0][0]}]
    travelled, next_mark = 0.0, spacing_m
    for first, second in zip(coordinates, coordinates[1:]):
        length = _distance_m(first, second)
        while length > 0.0 and travelled + length >= next_mark:
            share = (next_mark - travelled) / length
            points.append(
                {
                    "distance_m": next_mark,
                    "latitude": first[1] + share * (second[1] - first[1]),
                    "longitude": first[0] + share * (second[0] - first[0]),
                }
            )
            next_mark += spacing_m
        travelled += length
    points.append({"distance_m": travelled, "latitude": coordinates[-1][1], "longitude": coordinates[-1][0]})
    return points


def main(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    repository = Path(__file__).resolve().parents[1]
    catalog = json.loads((repository / "data" / "curated" / "routes.json").read_text(encoding="utf-8"))
    matches = [route for route in catalog["routes"] if route["route_id"] == arguments[0]]
    if len(matches) != 1:
        print(f"Unknown route id '{arguments[0]}'", file=sys.stderr)
        return 1
    route = matches[0]
    folder = repository / "data" / "raw" / "routes"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        road = _get_json(
            OSRM_URL.format(
                start_lon=route["start"]["longitude"], start_lat=route["start"]["latitude"],
                end_lon=route["end"]["longitude"], end_lat=route["end"]["latitude"],
            )
        )
        if road.get("code") != "Ok" or not road.get("routes"):
            print(f"The routing service did not return a road: {road.get('code')} {road.get('message', '')}", file=sys.stderr)
            return 1
        (folder / f"{route['route_id']}_osrm.json").write_text(json.dumps(road), encoding="utf-8")
        points = _points_along(road["routes"][0]["geometry"]["coordinates"], ELEVATION_SPACING_M)
        print(f"Road: {road['routes'][0]['distance'] / 1000:.1f} km, {len(points)} elevation points to ask")
        for start in range(0, len(points), ELEVATION_POINTS_PER_REQUEST):
            batch = points[start : start + ELEVATION_POINTS_PER_REQUEST]
            locations = "|".join(f"{point['latitude']:.6f},{point['longitude']:.6f}" for point in batch)
            answer = _get_json(ELEVATION_URL, json.dumps({"locations": locations}).encode("utf-8"))
            results = answer.get("results")
            if answer.get("status") != "OK" or not isinstance(results, list) or len(results) != len(batch):
                print(f"The elevation service failed at point {start}: {answer.get('status')} {answer.get('error', '')}", file=sys.stderr)
                return 1
            for point, result in zip(batch, results):
                point["elevation_m"] = result["elevation"]
            time.sleep(SECONDS_BETWEEN_REQUESTS)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError) as error:
        print(f"Download failed: {error}", file=sys.stderr)
        return 1
    missing = sum(1 for point in points if point.get("elevation_m") is None)
    if missing:
        print(f"The elevation service has no value for {missing} point(s)", file=sys.stderr)
        return 1
    elevation = {"dataset": "srtm30m", "service": ELEVATION_URL, "spacing_m": ELEVATION_SPACING_M, "points": points}
    (folder / f"{route['route_id']}_elevation.json").write_text(json.dumps(elevation), encoding="utf-8")
    print(f"Saved {route['route_id']}: {len(points)} elevation points")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
