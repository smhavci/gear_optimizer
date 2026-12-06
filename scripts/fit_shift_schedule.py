"""Fits the factory-like shift schedule of a vehicle to the gears its real example used.

Run from the repository root with:
    uv run python -m scripts.fit_shift_schedule <vehicle id> <test weight lb> <A lbf> <B> <C>
        <speed column> <kmh|mps> <gear column> <recording.csv[@start_s]> [...]
Weight and road-load coefficients are those of the recorded test (data/sources.md, section 3c).
A grid of the four thresholds is searched. Among the settings whose gear matches the real car's
within two percentage points of the best match, the one whose fuel is closest to the fuel of the
real gears is taken. The result is what `factory_like_schedule` in data/curated/vehicles.json holds.
The commands used are listed in data/sources.md, section 3i.
"""
import csv
import dataclasses
import itertools
import sys

sys.argv.insert(1, "")  # keeps the argument positions below
import numpy as np

from gear_optimizer.data_paths import DataPaths
from gear_optimizer.optimization.dynamic_programming_gear_optimizer import DynamicProgrammingGearOptimizer
from gear_optimizer.optimization.reserve_shift_schedule import ReserveScheduleSettings, ReserveShiftSchedule
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.validation.recorded_drive import RecordedDrive
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder

repo, vehicle_id = sys.argv[1:3]
etw, ca, cb, cc = (float(x) for x in sys.argv[3:7])
speed_col, unit, gear_col = sys.argv[7:10]
paths = DataPaths.from_repository()
definition = VehicleCatalog.load(paths.vehicle_catalog).get(vehicle_id)
configuration = dataclasses.replace(
    VehicleConfigurationFinder(paths, EpaTestCarListReader()).find_reference(definition),
    equivalent_test_weight_lb=etw, target_coef_a_lbf=ca, target_coef_b_lbf_per_mph=cb, target_coef_c_lbf_per_mph2=cc)
factory = VehicleFuelModelFactory(paths)
engine = factory.engine(configuration)
builder = factory.table_builder(configuration, engine)
rules = ShiftRules(minimum_dwell_s=2, shift_penalty_g=0.1, maximum_gear_step=1)

drives = []
for item in sys.argv[10:]:
    path, _, start = item.partition("@")
    start_s = int(start) if start else 0
    with open(path, encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    names = [n.split(" [")[0] for n in rows[0]]
    raw = np.nan_to_num(np.asarray([[float(v) if v != "" else np.nan for v in r] for r in rows[1:]]))
    raw = raw[raw[:, 0] > -0.05]
    col = {n: raw[:, i] for i, n in enumerate(names)}
    speed = np.maximum(col[speed_col], 0.0) / (3.6 if unit == "kmh" else 1.0)
    zeros = np.zeros(speed.size)
    drive = RecordedDrive(path.split("/")[-1], speed, col["Engine Speed"], col[gear_col], zeros, zeros)
    table = builder.build(drive.to_drive_cycle())
    gear = drive.gear_per_second()
    idx = np.arange(table.interval_count)
    g0 = np.clip(gear, 1, table.gear_count) - 1
    usable = (gear >= 1) & (gear <= table.gear_count) & table.feasible[idx, g0] & (idx >= start_s)
    moving = usable & (table.distance_m > 1.0)
    drives.append((drive.name, table, gear, usable, moving, start_s))

def agreement(settings):
    same = total = 0
    for _, table, gear, _, moving, _ in drives:
        plan = ReserveShiftSchedule(engine, rules, settings).select(table)
        same += int((plan.gear_numbers[moving] == gear[moving]).sum())
        total += int(moving.sum())
    return same / total

def fuel_gap(settings):
    """Relative difference between the schedule's fuel and the fuel with the real gears, all drives together."""
    real_total = schedule_total = 0.0
    for _, table, gear, usable, _, start_s in drives:
        idx = np.arange(table.interval_count)
        part = idx >= start_s
        cheapest = np.min(table.fuel_rate_gps, axis=1)
        real = np.where(usable, table.fuel_rate_gps[idx, np.clip(gear, 1, table.gear_count) - 1], cheapest)
        plan = ReserveShiftSchedule(engine, rules, settings).select(table)
        real_total += float(real[part].sum())
        schedule_total += float(plan.fuel_g[part].sum())
    return schedule_total / real_total - 1.0

scored = []
for up_rpm, down_gap, up_load, load_gap in itertools.product(
        range(1000, 1701, 50), (0, 50, 100, 150, 200, 300), (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0), (0.0, 0.1, 0.2, 0.3)):
    down_load = min(1.0, up_load + load_gap)
    if up_rpm - down_gap < 900:
        continue
    settings = ReserveScheduleSettings(float(up_rpm), float(up_rpm - down_gap), up_load, down_load)
    scored.append((agreement(settings), settings))
top = max(score for score, _ in scored)
print("best agreement alone: %.1f %%" % (100 * top))
# Among the settings within two points of the best agreement, take the one whose fuel is closest to the real car's.
close = [(abs(fuel_gap(settings)), -score, index) for index, (score, settings) in enumerate(scored) if score >= top - 0.02]
_, _, chosen_index = min(close)
score, settings = scored[chosen_index]
print("fuel gap of the chosen settings: %+.2f %%" % (100 * fuel_gap(settings)))
print(definition.display_name, "| best settings:", settings, "| same gear as the real car in %.1f %% of the moving seconds" % (100 * score))

density = engine.fuel_density_kg_per_l
for name, table, gear, usable, moving, start_s in drives:
    part = np.arange(table.interval_count) >= start_s
    dist = table.distance_m[part].sum()
    f = lambda grams: grams / 1000 / density / dist * 1e5
    idx = np.arange(table.interval_count)
    cheapest = np.min(table.fuel_rate_gps, axis=1)
    real = np.where(usable, table.fuel_rate_gps[idx, np.clip(gear, 1, table.gear_count) - 1], cheapest)
    schedule = ReserveShiftSchedule(engine, rules, settings).select(table)
    optimal = DynamicProgrammingGearOptimizer(rules).optimize(table)
    r, s, o, c = (f(x[part].sum()) for x in (real, schedule.fuel_g, optimal.fuel_g, cheapest))
    km = dist / 1000
    real_shifts = int(np.count_nonzero(np.diff(gear[part])))
    print("  %-44s real gears %.2f | schedule %.2f (%+.1f%% vs real) | optimal %.2f (%+.1f%% vs real, %+.1f%% vs schedule) | floor %.2f | changes/km real %.1f schedule %.1f optimal %.1f | agreement %.1f%%" % (
        name, r, s, 100 * (s / r - 1), o, 100 * (o / r - 1), 100 * (o / s - 1), c,
        real_shifts / km, np.count_nonzero(np.diff(schedule.gear_numbers[part])) / km, np.count_nonzero(np.diff(optimal.gear_numbers[part])) / km,
        100 * (schedule.gear_numbers[moving] == gear[moving]).mean()))
