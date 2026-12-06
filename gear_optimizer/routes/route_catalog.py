"""Loads and validates `data/curated/routes.json`."""

import json
from dataclasses import dataclass
from pathlib import Path

from gear_optimizer.errors import DataNotFoundError, DataValidationError


@dataclass(frozen=True)
class RouteDefinition:
    """One real road of the study.

    `maximum_grade` is the design slope limit (rise over run) of the road's
    class, if known. `traffic_pattern` names the drive cycle files repeated
    along the road for a rush-hour drive; empty means a free-flow drive.
    """

    route_id: str
    display_name: str
    character: str
    maximum_grade: float | None = None
    traffic_pattern: tuple[str, ...] = ()


class RouteCatalog:
    """The fixed set of real roads studied in this project."""

    def __init__(self, definitions: tuple[RouteDefinition, ...]) -> None:
        identifiers = [definition.route_id for definition in definitions]
        if len(set(identifiers)) != len(identifiers):
            raise DataValidationError("Route catalog has duplicate ids")
        self.definitions = definitions

    @classmethod
    def load(cls, catalog_path: Path) -> "RouteCatalog":
        try:
            content = json.loads(catalog_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise DataValidationError(f"{catalog_path.name}: not valid JSON ({error})") from error
        entries = content.get("routes") if isinstance(content, dict) else None
        if not isinstance(entries, list) or not entries:
            raise DataValidationError(f"{catalog_path.name}: expected a non-empty 'routes' list")
        definitions = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise DataValidationError(f"{catalog_path.name}: every route must be a JSON object")
            values = [entry.get(key) for key in ("route_id", "display_name", "character")]
            if not all(isinstance(value, str) and value.strip() for value in values):
                raise DataValidationError(f"{catalog_path.name}: route id, display name and character must be texts")
            grade_percent = entry.get("maximum_grade_percent")
            if grade_percent is not None and (
                isinstance(grade_percent, bool) or not isinstance(grade_percent, (int, float)) or not 0.0 < grade_percent <= 30.0
            ):
                raise DataValidationError(f"{catalog_path.name}: maximum grade must be a percentage between 0 and 30")
            pattern = entry.get("traffic_pattern", [])
            if not isinstance(pattern, list) or not all(isinstance(name, str) and name.strip() for name in pattern):
                raise DataValidationError(f"{catalog_path.name}: traffic pattern must be a list of drive cycle file names")
            definitions.append(
                RouteDefinition(
                    route_id=values[0].strip(),
                    display_name=values[1].strip(),
                    character=values[2].strip(),
                    maximum_grade=None if grade_percent is None else float(grade_percent) / 100.0,
                    traffic_pattern=tuple(name.strip() for name in pattern),
                )
            )
        return cls(tuple(definitions))

    def get(self, route_id: str) -> RouteDefinition:
        for definition in self.definitions:
            if definition.route_id == route_id:
                return definition
        raise DataNotFoundError(f"Unknown route id '{route_id}'")
