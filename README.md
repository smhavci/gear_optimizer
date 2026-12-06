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
| `data/curated/` | Cleaned, per-vehicle inputs derived from the raw data (to be added) |
| `data/sources.md` | Where every data file and every transcribed number comes from |

## Status

Data collection is complete; the model, the optimizer and the user interface
have not been written yet.
