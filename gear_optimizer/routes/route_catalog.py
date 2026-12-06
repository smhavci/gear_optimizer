"""Loads and validates `data/curated/routes.json`."""

import json
from dataclasses import dataclass
from pathlib import Path

from gear_optimizer.errors import DataNotFoundError, DataValidationError


@dataclass(frozen=True)
class RouteDefinition:
    """One real road of the study."""

    route_id: str
    display_name: str
    character: str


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
            definitions.append(RouteDefinition(*(value.strip() for value in values)))
        return cls(tuple(definitions))

    def get(self, route_id: str) -> RouteDefinition:
        for definition in self.definitions:
            if definition.route_id == route_id:
                return definition
        raise DataNotFoundError(f"Unknown route id '{route_id}'")
