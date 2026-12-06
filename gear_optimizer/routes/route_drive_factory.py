"""Builds the drive of every study road from the stored map and elevation files."""

from dataclasses import dataclass

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.cycles.epa_drive_cycle_reader import EpaDriveCycleReader
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.routes.acceleration_envelope import AccelerationEnvelope
from gear_optimizer.routes.congested_drive_builder import CongestedDriveBuilder
from gear_optimizer.routes.road_grade_profile import RoadGradeProfile
from gear_optimizer.routes.road_route import RoadRoute
from gear_optimizer.routes.road_route_reader import RoadRouteReader
from gear_optimizer.routes.route_catalog import RouteCatalog, RouteDefinition
from gear_optimizer.routes.route_drive_builder import RouteDriveBuilder

# The EPA city and highway cycles: the source of the acceleration and braking limits.
ENVELOPE_CYCLE_FILES = ("uddscol.txt", "hwycol.txt")


@dataclass(frozen=True)
class RouteDrive:
    """One road with the drive made for it and the slope profile that drive uses."""

    definition: RouteDefinition
    drive: DriveCycle
    grade_profile: RoadGradeProfile
    road: RoadRoute


class RouteDriveFactory:
    """Free-flow drives for open roads, repeated traffic patterns for roads that name one."""

    def __init__(self, data_paths: DataPaths, limit_grade: bool = True) -> None:
        self._data_paths = data_paths
        self._limit_grade = limit_grade
        self._cycle_reader = EpaDriveCycleReader()
        self.envelope = AccelerationEnvelope(
            [self._cycle_reader.read(data_paths.drive_cycle(name)) for name in ENVELOPE_CYCLE_FILES]
        )

    def drives(self) -> list[RouteDrive]:
        return [self.drive(route) for route in RouteCatalog.load(self._data_paths.route_catalog).definitions]

    def drive(self, route: RouteDefinition) -> RouteDrive:
        paths = self._data_paths
        road = RoadRouteReader().read(
            route.display_name, paths.route_road(route.route_id), paths.route_elevation(route.route_id)
        )
        grade_profile = RoadGradeProfile(road, route.maximum_grade if self._limit_grade else None)
        if route.traffic_pattern:
            pattern = [self._cycle_reader.read(paths.drive_cycle(name)) for name in route.traffic_pattern]
            drive = CongestedDriveBuilder(pattern).build(road, grade_profile)
        else:
            drive = RouteDriveBuilder(self.envelope).build(road, grade_profile)
        return RouteDrive(route, drive, grade_profile, road)
