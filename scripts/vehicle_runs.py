"""Runs a per-vehicle calculation for several vehicles at once and remembers finished results."""

import hashlib
import json
import os
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ProcessPoolExecutor
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parent.parent
CACHE_DIRECTORY = REPOSITORY / ".result_cache"
# Everything a result depends on: the code and the curated data are hashed in full, the raw downloads
# (never edited, some of them large) by name and size.
HASHED_IN_FULL = ("gear_optimizer", "scripts", "data/curated")
HASHED_BY_SIZE = ("data/raw",)

Options = tuple[object, ...]
Worker = Callable[[str, Options], list[str]]


class VehicleRunner:
    """Gives the printed rows of each vehicle, in the order asked, computing only what is not stored yet.

    A stored result is used only if the code, the data and the options are
    exactly those it was computed with, so a stale number cannot come back
    after any change. Vehicles that need computing run side by side in
    separate processes; `worker` must therefore be a module-level function.
    """

    def __init__(self, script_name: str, worker: Worker, cache_directory: Path = CACHE_DIRECTORY) -> None:
        self._script_name = script_name
        self._worker = worker
        self._cache_directory = cache_directory
        self._state = self._state_fingerprint()

    def run(self, vehicle_ids: list[str], options: Options, use_stored: bool = True) -> Iterator[list[str]]:
        stored = {vehicle_id: self._read(vehicle_id, options) if use_stored else None for vehicle_id in vehicle_ids}
        missing = [vehicle_id for vehicle_id in vehicle_ids if stored[vehicle_id] is None]
        if not missing:
            for vehicle_id in vehicle_ids:
                yield stored[vehicle_id] or []
            return
        with ProcessPoolExecutor(max_workers=min(len(missing), os.cpu_count() or 1)) as pool:
            running: dict[str, Future[list[str]]] = {
                vehicle_id: pool.submit(self._worker, vehicle_id, options) for vehicle_id in missing
            }
            for vehicle_id in vehicle_ids:
                rows = stored[vehicle_id]
                if rows is None:
                    rows = running[vehicle_id].result()
                    self._write(vehicle_id, options, rows)
                yield rows

    def _file(self, vehicle_id: str, options: Options) -> Path:
        key = json.dumps([self._state, vehicle_id, options], sort_keys=True, default=str)
        return self._cache_directory / self._script_name / f"{hashlib.sha256(key.encode()).hexdigest()}.json"

    def _read(self, vehicle_id: str, options: Options) -> list[str] | None:
        file = self._file(vehicle_id, options)
        if not file.is_file():
            return None
        try:
            rows = json.loads(file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            # A half-written file from an interrupted run: compute again and overwrite it.
            return None
        if not isinstance(rows, list) or not all(isinstance(row, str) for row in rows):
            return None
        return rows

    def _write(self, vehicle_id: str, options: Options, rows: list[str]) -> None:
        file = self._file(vehicle_id, options)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(rows), encoding="utf-8")

    @staticmethod
    def _state_fingerprint() -> str:
        digest = hashlib.sha256()
        for folder in HASHED_IN_FULL:
            for file in sorted((REPOSITORY / folder).rglob("*")):
                if file.is_file() and "__pycache__" not in file.parts:
                    digest.update(str(file.relative_to(REPOSITORY)).encode())
                    digest.update(file.read_bytes())
        for folder in HASHED_BY_SIZE:
            for file in sorted((REPOSITORY / folder).rglob("*")):
                if file.is_file():
                    digest.update(f"{file.relative_to(REPOSITORY)}:{file.stat().st_size}".encode())
        return digest.hexdigest()
