"""Tests of running per-vehicle calculations side by side and storing their results."""

from pathlib import Path

import pytest

from gear_optimizer.errors import DataValidationError
from scripts.vehicle_runs import Options, VehicleRunner


def _rows(vehicle_id: str, options: Options) -> list[str]:
    return [f"{vehicle_id} {options[0]}"]


def _fails(vehicle_id: str, options: Options) -> list[str]:
    raise DataValidationError(f"{vehicle_id}: cannot be computed")


def _must_not_run(vehicle_id: str, options: Options) -> list[str]:
    raise AssertionError("a stored result was computed again")


def test_results_come_in_the_order_asked_and_are_stored(tmp_path: Path) -> None:
    vehicles = ["b", "a", "c"]
    first = list(VehicleRunner("trial", _rows, tmp_path).run(vehicles, (1,)))
    assert first == [["b 1"], ["a 1"], ["c 1"]]
    # Stored: the same question is answered without computing.
    assert list(VehicleRunner("trial", _must_not_run, tmp_path).run(vehicles, (1,))) == first
    # Other options, or asking for a fresh run, compute again.
    assert list(VehicleRunner("trial", _rows, tmp_path).run(["a"], (2,))) == [["a 2"]]
    with pytest.raises(AssertionError):
        list(VehicleRunner("trial", _must_not_run, tmp_path).run(["a"], (1,), use_stored=False))


def test_a_failed_vehicle_is_reported_and_not_stored(tmp_path: Path) -> None:
    with pytest.raises(DataValidationError):
        list(VehicleRunner("trial", _fails, tmp_path).run(["a"], (1,)))
    assert list(VehicleRunner("trial", _rows, tmp_path).run(["a"], (1,))) == [["a 1"]]
