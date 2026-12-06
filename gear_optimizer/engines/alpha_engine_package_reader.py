"""Reads an EPA "ALPHA map package" zip file into an EngineModel.

Two members of the package are used:
- the engine definition (`7- engine_*.m`), a MATLAB text file holding the fuel
  map grid, the torque limit curves and the idle speed. It is parsed as text;
  nothing in it is executed. Where the package also holds a map measured with
  cylinder deactivation, its lower fuel rates replace the normal ones at the
  grid points where it was measured, as the engine does in the vehicle.
- the generation report (`3- ... ALPHA Generation Process.html`), which lists
  the properties of the fuel the engine was measured with.
"""

import re
import zipfile
from pathlib import Path

import numpy as np

from gear_optimizer.engines.engine_model import EngineModel
from gear_optimizer.engines.lookup_curve import LookupCurve
from gear_optimizer.errors import DataNotFoundError, DataValidationError

ENGINE_DEFINITION_PATTERN = re.compile(r"^7- engine_.*\.m$")
GENERATION_REPORT_SUFFIX = "ALPHA Generation Process.html"
DEACTIVATION_MAP_FIELD = "deac_fuel_map_gps"
IDLE_FIELD_NAMES = ("idle_speed_radps", "idle_target_speed_radps")
IDLE_SIGNAL_VEHICLE_SPEED = "veh_spd_mps"
IDLE_SIGNAL_ENGINE_RUNTIME = "eng_runtime_sec"
PACKAGE_TEXT_ENCODING = "latin-1"


class AlphaEnginePackageReader:
    """Parses one EPA ALPHA engine package."""

    def read(self, package_path: Path) -> EngineModel:
        definition, report = self._read_members(package_path)
        where = package_path.name
        grid_speed = self._vector(definition, "fuel_map_speed_radps", where)
        grid_torque = self._vector(definition, "fuel_map_torque_Nm", where)
        fuel_description, fuel_density = self._fuel_properties(report, where)
        fuel_grid = self._matrix(definition, "fuel_map_gps", grid_torque.size, where)
        deactivation_points = 0
        if re.search(rf"^engine\.{DEACTIVATION_MAP_FIELD}\s*=", definition, re.MULTILINE) is not None:
            # A second map measured with cylinders switched off; empty (NaN) where the engine does not do so.
            deactivation_grid = self._matrix(definition, DEACTIVATION_MAP_FIELD, grid_torque.size, where)
            if deactivation_grid.shape != fuel_grid.shape:
                raise DataValidationError(f"{where}: cylinder deactivation map has a different shape")
            measured = np.isfinite(deactivation_grid)
            saves_fuel = measured & (np.where(measured, deactivation_grid, np.inf) < fuel_grid)
            fuel_grid = np.where(saves_fuel, deactivation_grid, fuel_grid)
            deactivation_points = int(saves_fuel.sum())
        return EngineModel(
            cylinder_deactivation_grid_points=deactivation_points,
            name=self._quoted(definition, "name", where),
            displacement_l=self._scalar(definition, "displacement_L", where),
            grid_speed_radps=grid_speed,
            grid_torque_nm=grid_torque,
            fuel_rate_grid_gps=fuel_grid,
            full_throttle_torque=LookupCurve(
                name=f"{where} full-throttle torque",
                x=self._vector(definition, "full_throttle_speed_radps", where),
                y=self._vector(definition, "full_throttle_torque_Nm", where),
            ),
            closed_throttle_torque=LookupCurve(
                name=f"{where} closed-throttle torque",
                x=self._vector(definition, "closed_throttle_speed_radps", where),
                y=self._vector(definition, "closed_throttle_torque_Nm", where),
            ),
            idle_speed_by_vehicle_speed=self._idle_speed(definition, where),
            fuel_description=fuel_description,
            fuel_density_kg_per_l=fuel_density,
        )

    @staticmethod
    def _read_members(package_path: Path) -> tuple[str, str]:
        try:
            with zipfile.ZipFile(package_path) as package:
                names = package.namelist()
                definitions = [name for name in names if ENGINE_DEFINITION_PATTERN.match(name)]
                reports = [name for name in names if name.endswith(GENERATION_REPORT_SUFFIX)]
                if len(definitions) != 1 or len(reports) != 1:
                    raise DataNotFoundError(
                        f"{package_path.name}: expected one engine definition and one generation report, "
                        f"found {len(definitions)} and {len(reports)}"
                    )
                return (
                    package.read(definitions[0]).decode(PACKAGE_TEXT_ENCODING),
                    package.read(reports[0]).decode(PACKAGE_TEXT_ENCODING),
                )
        except zipfile.BadZipFile as error:
            raise DataValidationError(f"{package_path.name}: not a valid zip package") from error

    @staticmethod
    def _bracket_body(definition: str, field: str, where: str) -> str:
        match = re.search(rf"^engine\.{re.escape(field)}\s*=\s*\[(.*?)\]", definition, re.MULTILINE | re.DOTALL)
        if match is None:
            raise DataNotFoundError(f"{where}: engine field '{field}' not found")
        return match.group(1)

    @staticmethod
    def _numbers(text: str, field: str, where: str) -> list[float]:
        tokens = text.replace(",", " ").replace("...", " ").split()
        try:
            return [float(token) for token in tokens]
        except ValueError as error:
            raise DataValidationError(f"{where}: engine field '{field}' holds a non-numeric value") from error

    @classmethod
    def _vector(cls, definition: str, field: str, where: str) -> np.ndarray:
        body = cls._bracket_body(definition, field, where).replace(";", " ")
        values = cls._numbers(body, field, where)
        if not values:
            raise DataValidationError(f"{where}: engine field '{field}' is empty")
        return np.asarray(values, dtype=float)

    @classmethod
    def _matrix(cls, definition: str, field: str, row_count: int, where: str) -> np.ndarray:
        rows = [
            cls._numbers(row, field, where)
            for row in cls._bracket_body(definition, field, where).split(";")
            if row.strip()
        ]
        if len(rows) != row_count or len({len(row) for row in rows}) != 1:
            raise DataValidationError(
                f"{where}: engine field '{field}' is not a rectangular table with {row_count} rows"
            )
        return np.asarray(rows, dtype=float)

    @staticmethod
    def _scalar(definition: str, field: str, where: str) -> float:
        match = re.search(rf"^engine\.{re.escape(field)}\s*=\s*([-+0-9.eE]+)\s*;", definition, re.MULTILINE)
        if match is None:
            raise DataNotFoundError(f"{where}: engine field '{field}' not found")
        return float(match.group(1))

    @staticmethod
    def _quoted(definition: str, field: str, where: str) -> str:
        match = re.search(rf"^engine\.{re.escape(field)}\s*=\s*'([^']*)'", definition, re.MULTILINE)
        if match is None or not match.group(1).strip():
            raise DataNotFoundError(f"{where}: engine field '{field}' not found")
        return match.group(1).strip()

    @classmethod
    def _idle_speed(cls, definition: str, where: str) -> LookupCurve:
        """Idle speed as a function of vehicle speed (m/s).

        Most packages give it that way. One gives it against engine run time
        instead; its warmed-up (last) value is then used at every vehicle speed.
        """
        for field in IDLE_FIELD_NAMES:
            if re.search(rf"^engine\.{field}\.table", definition, re.MULTILINE) is None:
                continue
            signal = cls._quoted(definition, f"{field}.axis_1.signal", where)
            breakpoints = cls._vector(definition, f"{field}.axis_1.breakpoints", where)
            table = cls._vector(definition, f"{field}.table", where)
            if signal == IDLE_SIGNAL_VEHICLE_SPEED:
                curve = LookupCurve(name=f"{where} idle speed", x=breakpoints, y=table)
            elif signal == IDLE_SIGNAL_ENGINE_RUNTIME:
                curve = LookupCurve(name=f"{where} idle speed", x=np.asarray([0.0]), y=table[-1:])
            else:
                raise DataValidationError(f"{where}: unsupported idle speed signal '{signal}'")
            if np.any(curve.y <= 0.0):
                raise DataValidationError(f"{where}: idle speed must be positive")
            return curve
        raise DataNotFoundError(f"{where}: idle speed table not found")

    @staticmethod
    def _fuel_properties(report_html: str, where: str) -> tuple[str, float]:
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", report_html))
        blocks = set(
            re.findall(r"class_REVS_fuel with properties:.*?description: '([^']*)' density_kgpL_15C: ([0-9.]+)", text)
        )
        if len(blocks) != 1:
            raise DataNotFoundError(
                f"{where}: expected one fuel description and density in the generation report, found {len(blocks)}"
            )
        description, density = next(iter(blocks))
        return description.strip(), float(density)
