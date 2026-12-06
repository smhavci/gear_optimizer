"""Locations of the data files inside the repository."""

from dataclasses import dataclass
from pathlib import Path

from gear_optimizer.errors import DataNotFoundError


@dataclass(frozen=True)
class DataPaths:
    """Resolves data file names to paths under one data root folder."""

    root: Path

    @classmethod
    def from_repository(cls) -> "DataPaths":
        """Use the `data/` folder of the repository this package lives in."""
        repository_root = Path(__file__).resolve().parents[1]
        return cls(root=repository_root / "data")

    @property
    def vehicle_catalog(self) -> Path:
        return self._existing(self.root / "curated" / "vehicles.json")

    @property
    def recorded_test_catalog(self) -> Path:
        return self._existing(self.root / "curated" / "recorded_tests.json")

    @property
    def route_catalog(self) -> Path:
        return self._existing(self.root / "curated" / "routes.json")

    def route_road(self, route_id: str) -> Path:
        return self._existing(self.root / "raw" / "routes" / f"{route_id}_osrm.json")

    def route_elevation(self, route_id: str) -> Path:
        return self._existing(self.root / "raw" / "routes" / f"{route_id}_elevation.json")

    def vehicle_test(self, file_name: str) -> Path:
        return self._existing(self.root / "raw" / "vehicle_tests" / file_name)

    def engine_map(self, file_name: str) -> Path:
        return self._existing(self.root / "raw" / "engine_maps" / file_name)

    def transmission_test(self, file_name: str) -> Path:
        return self._existing(self.root / "raw" / "transmissions" / file_name)

    def drive_cycle(self, file_name: str) -> Path:
        return self._existing(self.root / "raw" / "drive_cycles" / file_name)

    def test_car_list(self, file_name: str) -> Path:
        return self._existing(self.root / "raw" / "test_car_lists" / file_name)

    @staticmethod
    def _existing(path: Path) -> Path:
        if not path.is_file():
            raise DataNotFoundError(f"Data file is missing: {path}")
        return path
