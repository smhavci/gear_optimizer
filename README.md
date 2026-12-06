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
uv run python -m scripts.compare_with_epa
```

Results are reported in metric units (L/100 km, km/h, kg). The EPA files stay
in their original U.S. units and are converted when they are read.

## Status

- Done: reading and validating every EPA file; matching each vehicle to its
  EPA test records; a first per-second fuel model (`gear_optimizer/powertrain`)
  and its comparison with the EPA measurements (`gear_optimizer/validation`).
- The first model has no driveline losses and always uses the cheapest gear,
  so it predicts less fuel than the EPA measured (about 8 % on the highway
  cycle and 20–30 % on the city cycle). Closing this gap with sourced loss data
  is the next step.
- Not started: the dynamic-programming optimizer, the baselines and the user
  interface.
