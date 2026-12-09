"""Tests of the gear selection methods on small hand-made tables and on a real cycle."""

import itertools

import numpy as np
import pytest

from gear_optimizer.cycles.epa_drive_cycle_reader import EpaDriveCycleReader
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import DataValidationError
from gear_optimizer.optimization.reserve_shift_schedule import ReserveScheduleSettings, ReserveShiftSchedule
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder
from gear_optimizer.optimization.dynamic_programming_gear_optimizer import DynamicProgrammingGearOptimizer
from gear_optimizer.optimization.milp_gear_optimizer import MilpGearOptimizer
from gear_optimizer.optimization.myopic_gear_selector import MyopicGearSelector
from gear_optimizer.optimization.online_shift_policy import OnlineShiftPolicy
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.powertrain.cheapest_gear_selector import CheapestGearSelector
from gear_optimizer.powertrain.gear_fuel_table import GearFuelTable
from gear_optimizer.powertrain.gear_plan import GearPlan


def table_from(rates: list[list[float]]) -> GearFuelTable:
    fuel = np.asarray(rates, dtype=float)
    intervals = fuel.shape[0]
    return GearFuelTable(
        start_time_s=np.arange(intervals, dtype=float),
        step_s=np.ones(intervals),
        distance_m=np.full(intervals, 10.0),
        fuel_rate_gps=fuel,
        feasible=np.isfinite(fuel),
        engine_speed_radps=np.full(fuel.shape, 150.0),
        engine_torque_nm=np.full(fuel.shape, 50.0),
    )


def brute_force_best(table: GearFuelTable, rules: ShiftRules) -> float:
    best = np.inf
    for gears in itertools.product(range(1, table.gear_count + 1), repeat=table.interval_count):
        numbers = np.asarray(gears)
        if not np.all(table.feasible[np.arange(table.interval_count), numbers - 1]):
            continue
        plan = GearPlan(table=table, gear_numbers=numbers)
        if rules.violations(plan) == 0:
            best = min(best, rules.penalized_cost_g(plan))
    return best


def test_without_rules_dynamic_programming_equals_the_cheapest_gear_each_second() -> None:
    table = table_from([[1.0, 2.0], [3.0, 1.0], [1.0, 4.0], [2.0, 1.0]])
    plan = DynamicProgrammingGearOptimizer(ShiftRules()).optimize(table)
    assert plan.gear_numbers.tolist() == [1, 2, 1, 2]
    assert plan.fuel_g.sum() == pytest.approx(CheapestGearSelector().select(table).fuel_g.sum())


def test_shift_penalty_stops_a_change_that_does_not_pay() -> None:
    table = table_from([[1.0, 2.0], [1.0, 2.0], [1.2, 1.0], [1.0, 2.0]])
    free = DynamicProgrammingGearOptimizer(ShiftRules()).optimize(table)
    charged = DynamicProgrammingGearOptimizer(ShiftRules(shift_penalty_g=0.5)).optimize(table)
    assert free.shift_count == 2
    assert charged.shift_count == 0


def test_minimum_dwell_is_kept_but_an_unusable_gear_may_be_left_at_once() -> None:
    infinite = np.inf
    # Gear 2 is cheaper from the second interval on, but becomes unusable in the fourth.
    table = table_from([[1.0, 5.0], [3.0, 1.0], [3.0, 1.0], [1.0, infinite], [1.0, 1.0], [5.0, 1.0], [5.0, 1.0]])
    rules = ShiftRules(minimum_dwell_s=3)
    plan = DynamicProgrammingGearOptimizer(rules).optimize(table)
    assert rules.violations(plan) == 0
    assert plan.gear_numbers[3] == 1
    assert rules.penalized_cost_g(plan) == pytest.approx(brute_force_best(table, rules))


@pytest.mark.parametrize(
    "dwell,penalty,step", [(1, 0.0, None), (2, 0.0, None), (3, 0.3, None), (4, 1.0, None), (1, 0.0, 1), (2, 0.2, 1)]
)
def test_dynamic_programming_matches_exhaustive_search_on_random_tables(
    dwell: int, penalty: float, step: int | None
) -> None:
    generator = np.random.default_rng(413)
    rules = ShiftRules(minimum_dwell_s=dwell, shift_penalty_g=penalty, maximum_gear_step=step)
    for _ in range(20):
        rates = generator.uniform(0.2, 3.0, size=(7, 3))
        rates[generator.uniform(size=rates.shape) < 0.15] = np.inf
        rates[np.arange(7), generator.integers(0, 3, size=7)] = 1.0  # at least one usable gear per second
        table = table_from(rates.tolist())
        expected = brute_force_best(table, rules)
        if not np.isfinite(expected):
            continue
        plan = DynamicProgrammingGearOptimizer(rules).optimize(table)
        assert rules.violations(plan) == 0
        assert rules.penalized_cost_g(plan) == pytest.approx(expected)


def test_myopic_selector_respects_the_rules_and_never_beats_dynamic_programming() -> None:
    generator = np.random.default_rng(7)
    rules = ShiftRules(minimum_dwell_s=3, shift_penalty_g=0.2, maximum_gear_step=1)
    for _ in range(20):
        table = table_from(generator.uniform(0.2, 3.0, size=(40, 4)).tolist())
        myopic = MyopicGearSelector(rules).select(table)
        optimal = DynamicProgrammingGearOptimizer(rules).optimize(table)
        assert rules.violations(myopic) == 0
        assert rules.penalized_cost_g(optimal) <= rules.penalized_cost_g(myopic) + 1e-9


def test_factory_like_schedule_obeys_the_rules_and_is_never_cheaper_than_the_optimum() -> None:
    data_paths = DataPaths.from_repository()
    definition = VehicleCatalog.load(data_paths.vehicle_catalog).get("chevrolet_malibu_2013_2_5")
    configuration = VehicleConfigurationFinder(data_paths, EpaTestCarListReader()).find_reference(definition)
    factory = VehicleFuelModelFactory(data_paths)
    engine = factory.engine(configuration)
    cycle = EpaDriveCycleReader().read(data_paths.drive_cycle("hwycol.txt"))
    table = factory.table_builder(configuration, engine).build(cycle)
    rules = ShiftRules(minimum_dwell_s=2, shift_penalty_g=0.1, maximum_gear_step=1)
    schedule = ReserveShiftSchedule(engine, rules, ReserveScheduleSettings.for_vehicle(definition)).select(table)
    optimal = DynamicProgrammingGearOptimizer(rules).optimize(table)
    assert rules.violations(schedule) == 0
    assert rules.violations(optimal) == 0
    assert rules.penalized_cost_g(optimal) <= rules.penalized_cost_g(schedule) + 1e-9
    with pytest.raises(DataValidationError):
        ReserveScheduleSettings(1000.0, 1100.0, 0.6, 0.8)


def test_shift_rules_reject_bad_values() -> None:
    with pytest.raises(DataValidationError):
        ShiftRules(minimum_dwell_s=0)
    with pytest.raises(DataValidationError):
        ShiftRules(shift_penalty_g=-1.0)


@pytest.mark.parametrize(
    "dwell,penalty,step", [(1, 0.0, None), (2, 0.1, 1), (3, 0.3, 1), (4, 0.5, None)]
)
def test_milp_matches_dynamic_programming_globally_on_random_tables(
    dwell: int, penalty: float, step: int | None
) -> None:
    generator = np.random.default_rng(100 + dwell)
    rules = ShiftRules(minimum_dwell_s=dwell, shift_penalty_g=penalty, maximum_gear_step=step)
    for _ in range(10):
        rates = generator.uniform(0.2, 3.0, size=(20, 4))
        rates[generator.uniform(size=rates.shape) < 0.15] = np.inf
        rates[np.arange(20), generator.integers(0, 4, size=20)] = 1.0
        table = table_from(rates.tolist())
        dp_plan = DynamicProgrammingGearOptimizer(rules).optimize(table)
        milp_opt = MilpGearOptimizer(rules)
        milp_plan = milp_opt.optimize(table)
        assert rules.violations(milp_plan) == 0
        assert milp_opt.last_stats is not None
        assert rules.penalized_cost_g(milp_plan) == pytest.approx(rules.penalized_cost_g(dp_plan), rel=1e-7)


def test_milp_and_online_de_policy_on_real_epa_cycles() -> None:
    data_paths = DataPaths.from_repository()
    definition = VehicleCatalog.load(data_paths.vehicle_catalog).get("toyota_camry_2018_2_5")
    configuration = VehicleConfigurationFinder(data_paths, EpaTestCarListReader()).find_reference(definition)
    factory = VehicleFuelModelFactory(data_paths)
    engine = factory.engine(configuration)
    builder = factory.table_builder(configuration, engine)
    reader = EpaDriveCycleReader()
    city_table = builder.build(reader.read(data_paths.drive_cycle("uddscol.txt")))
    hwy_table = builder.build(reader.read(data_paths.drive_cycle("hwycol.txt")))
    rules = ShiftRules(minimum_dwell_s=2, shift_penalty_g=0.1, maximum_gear_step=1)

    dp_hwy = DynamicProgrammingGearOptimizer(rules).optimize(hwy_table)
    milp_hwy = MilpGearOptimizer(rules).optimize(hwy_table)
    assert rules.violations(milp_hwy) == 0
    assert rules.penalized_cost_g(milp_hwy) == pytest.approx(rules.penalized_cost_g(dp_hwy), rel=1e-6)

    # Fit Online ECU Policy purely on city cycle via Differential Evolution, test out-of-sample on highway.
    policy = OnlineShiftPolicy.fit_with_differential_evolution(engine, rules, [city_table], seed=42, maxiter=20, popsize=8)
    online_city = policy.select(city_table)
    online_hwy = policy.select(hwy_table)
    assert rules.violations(online_city) == 0
    assert rules.violations(online_hwy) == 0
    myopic_city = MyopicGearSelector(rules).select(city_table)
    factory_city = ReserveShiftSchedule(engine, rules, ReserveScheduleSettings.for_vehicle(definition)).select(city_table)
    assert rules.penalized_cost_g(online_city) < rules.penalized_cost_g(myopic_city)
    assert rules.penalized_cost_g(online_city) < rules.penalized_cost_g(factory_city)
    assert rules.penalized_cost_g(dp_hwy) <= rules.penalized_cost_g(online_hwy) + 1e-9
