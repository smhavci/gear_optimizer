# Fuel-optimal gear selection for automatic transmissions

Term project for CSE 413 Optimization Theory and Applications (Akdeniz
University, Fall 2026–2027).

Author: Semih Avcı (20220808018)

## Problem

For a vehicle with an automatic transmission driving a given route, choose the
gear at every second so that the total fuel consumed is minimal, subject to
engine speed limits, available engine torque and gear-shift restrictions. The
result is compared with simple shifting rules on measured data for ten
production vehicles.

## Repository layout

| Path | Content |
|---|---|
| `data/raw/` | Source data exactly as published by the U.S. EPA (engine fuel maps, drive cycles, vehicle test records) |
| `data/curated/vehicles.json` | The ten study vehicles: gear ratios (with source) and the keys that select their EPA records |
| `data/sources.md` | Where every data file and every transcribed number comes from |
| `gear_optimizer/` | Python package: readers for the EPA files and the vehicle data model |
| `scripts/` | Command-line helpers |
| `tests/` | Automated checks |

## Running

Requires [uv](https://docs.astral.sh/uv/). From the repository root:

```
uv run pytest
uv run python -m scripts.list_vehicle_configurations
```

## Status

The data layer is complete: every EPA file is read and validated, and each
vehicle is matched to its EPA test records. The fuel model, the optimizer and
the user interface have not been written yet.
