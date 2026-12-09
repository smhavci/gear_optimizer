"""Tests of the speed profile optimization and of the fuel rate lookup it plans with."""

import numpy as np
import pytest

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.cycles.epa_drive_cycle_reader import EpaDriveCycleReader
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import DataValidationError
from gear_optimizer.optimization.dynamic_programming_gear_optimizer import DynamicProgrammingGearOptimizer
from gear_optimizer.optimization.engine_stop_at_standstill import EngineStopAtStandstill
from gear_optimizer.optimization.gear_aware_speed_profile_optimizer import GearAwareSpeedProfileOptimizer
from gear_optimizer.optimization.limited_preview_following_optimizer import LimitedPreviewFollowingOptimizer
from gear_optimizer.optimization.planned_drive_sampler import PlannedDriveSampler
from gear_optimizer.optimization.shift_rules import ShiftRules
from gear_optimizer.optimization.speed_profile_optimizer import SpeedProfileOptimizer
from gear_optimizer.optimization.traffic_following_speed_optimizer import TrafficFollowingSpeedOptimizer
from gear_optimizer.powertrain.cheapest_fuel_rate_map import CheapestFuelRateMap
from gear_optimizer.powertrain.gear_fuel_rate_map import GearFuelRateMap
from gear_optimizer.powertrain.gear_fuel_table_builder import GearFuelTableBuilder
from gear_optimizer.powertrain.vehicle_fuel_model_factory import VehicleFuelModelFactory
from gear_optimizer.routes.acceleration_envelope import AccelerationEnvelope
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder

BAND = 0.10


@pytest.fixture(scope="module")
def data_paths() -> DataPaths:
    return DataPaths.from_repository()


@pytest.fixture(scope="module")
def city_cycle(data_paths: DataPaths) -> DriveCycle:
    return EpaDriveCycleReader().read(data_paths.drive_cycle("uddscol.txt"))


@pytest.fixture(scope="module")
def envelope(data_paths: DataPaths, city_cycle: DriveCycle) -> AccelerationEnvelope:
    highway = EpaDriveCycleReader().read(data_paths.drive_cycle("hwycol.txt"))
    return AccelerationEnvelope([city_cycle, highway])


@pytest.fixture(scope="module")
def builder(data_paths: DataPaths) -> GearFuelTableBuilder:
    definition = VehicleCatalog.load(data_paths.vehicle_catalog).get("chevrolet_malibu_2013_2_5")
    configuration = VehicleConfigurationFinder(data_paths, EpaTestCarListReader()).find_reference(definition)
    factory = VehicleFuelModelFactory(data_paths)
    return factory.table_builder(configuration, factory.engine(configuration))


@pytest.fixture(scope="module")
def fuel_map(builder: GearFuelTableBuilder) -> CheapestFuelRateMap:
    return CheapestFuelRateMap(builder, 30.0, (-2.0, 2.0), (-0.01, 0.01))


def _cheapest_fuel_g(builder: GearFuelTableBuilder, drive: DriveCycle) -> float:
    table = builder.build(drive)
    return float((table.fuel_rate_gps.min(axis=1) * table.step_s).sum())


def test_fuel_rate_map_matches_the_model_on_and_between_its_grid_points(
    builder: GearFuelTableBuilder, fuel_map: CheapestFuelRateMap
) -> None:
    speed, acceleration, grade = np.array([10.0, 20.5]), np.array([0.5, 0.0]), np.array([0.0, 0.0025])
    assert fuel_map.rate_gps(speed, acceleration, grade) == pytest.approx(
        builder.cheapest_fuel_rate_gps(speed, acceleration, grade)
    )
    between = fuel_map.rate_gps(np.array([20.2]), np.array([0.02]), np.array([0.001]))
    exact = fuel_map.exact_rate_gps(np.array([20.2]), np.array([0.02]), np.array([0.001]))
    assert between == pytest.approx(exact, rel=0.05)
    assert np.isinf(fuel_map.rate_gps(np.array([40.0]), np.array([0.0]), np.array([0.0])))
    assert np.isinf(fuel_map.rate_gps(np.array([25.0]), np.array([2.5]), np.array([0.0])))
    # No gear gives a 1.6 t car 6 m/s2 at 108 km/h: the model itself says so.
    assert np.isinf(builder.cheapest_fuel_rate_gps(np.array([30.0]), np.array([6.0]), np.array([0.0])))


def test_cheapest_fuel_rate_agrees_with_the_table_of_a_steady_drive(builder: GearFuelTableBuilder) -> None:
    time = np.arange(11.0)
    table = builder.build(DriveCycle("steady", time, np.full(time.size, 22.0), np.full(time.size, 0.01)))
    direct = builder.cheapest_fuel_rate_gps(np.array([22.0]), np.array([0.0]), np.array([0.01]))
    assert direct[0] == pytest.approx(table.fuel_rate_gps.min(axis=1)[5])


def test_planned_speed_saves_fuel_without_arriving_late_or_leaving_the_band(
    builder: GearFuelTableBuilder,
    fuel_map: CheapestFuelRateMap,
    envelope: AccelerationEnvelope,
    city_cycle: DriveCycle,
) -> None:
    given = DriveCycle("city start", city_cycle.time_s[:341], city_cycle.speed_mps[:341].copy())
    assert given.speed_mps[-1] == 0.0
    planned = SpeedProfileOptimizer(envelope, BAND).optimize(given, fuel_map)
    assert planned.speed_mps[0] == 0.0 and planned.speed_mps[-1] == 0.0
    assert planned.duration_s <= given.duration_s + 1.0
    assert planned.distance_m == pytest.approx(given.distance_m, rel=0.002)
    assert _cheapest_fuel_g(builder, planned) < _cheapest_fuel_g(builder, given)
    given_position = np.concatenate([[0.0], np.cumsum(0.5 * (given.speed_mps[1:] + given.speed_mps[:-1]))])
    planned_position = np.concatenate([[0.0], np.cumsum(0.5 * (planned.speed_mps[1:] + planned.speed_mps[:-1]))])
    distinct, first_index = np.unique(given_position, return_index=True)
    given_there = np.interp(planned_position, distinct, given.speed_mps[first_index])
    fast = given_there > 10.0
    assert np.all(np.abs(planned.speed_mps[fast] / given_there[fast] - 1.0) <= BAND + 0.03)
    assert planned.grade is None


def _position(drive: DriveCycle) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(0.5 * (drive.speed_mps[1:] + drive.speed_mps[:-1]))])


def test_sampled_plan_stays_within_a_metre_of_the_planned_distance() -> None:
    reference = DriveCycle("road", np.arange(3.0), np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.01, 0.02]))
    plan_time = np.array([0.0, 2.4, 3.1, 7.7, 9.3, 9.3, 12.0])
    plan_speed = np.array([0.0, 6.0, 5.0, 11.0, 0.0, 0.0, 0.0])
    planned_distance = float(np.sum(0.5 * (plan_speed[1:] + plan_speed[:-1]) * np.diff(plan_time)))
    drive = PlannedDriveSampler().sample("plan", plan_time, plan_speed, reference)
    assert drive.speed_mps[0] == 0.0 and drive.speed_mps[-1] == 0.0
    assert drive.distance_m == pytest.approx(planned_distance, abs=1.0)
    assert drive.grade is not None and drive.grade.max() == pytest.approx(0.02)
    # A plan that only changes on whole seconds comes back unchanged.
    given = DriveCycle("given", np.arange(6.0), np.array([0.0, 2.0, 5.0, 5.0, 1.0, 0.0]))
    same = PlannedDriveSampler().sample("same", given.time_s, given.speed_mps, given)
    assert np.array_equal(same.speed_mps, given.speed_mps)
    with pytest.raises(DataValidationError):
        PlannedDriveSampler().sample("backwards", np.array([0.0, 2.0, 1.0]), np.zeros(3), reference)


def test_following_plan_stays_behind_the_leader_and_saves_fuel(
    builder: GearFuelTableBuilder, fuel_map: CheapestFuelRateMap, city_cycle: DriveCycle
) -> None:
    leader = DriveCycle("city start", city_cycle.time_s[:341], city_cycle.speed_mps[:341].copy())
    leader_change = np.diff(leader.speed_mps)
    max_acc, max_brake = float(leader_change.max()), float(-leader_change.min())
    fuel = {}
    for lag in (2.0, 8.0):
        follower = TrafficFollowingSpeedOptimizer(lag).optimize(leader, fuel_map)
        assert follower.speed_mps[0] == 0.0 and follower.speed_mps[-1] == 0.0
        assert follower.distance_m == pytest.approx(leader.distance_m, abs=1.0)
        assert leader.duration_s <= follower.duration_s <= leader.duration_s + lag + 3.0
        seconds = leader.time_s.size
        ahead = _position(follower)[:seconds] - _position(leader)
        assert ahead.max() <= 1e-6
        # Must simultaneously obey the leader's acceleration and braking extremes.
        follower_change = np.diff(follower.speed_mps)
        assert np.all(follower_change <= max_acc + 1e-6)
        assert np.all(-follower_change <= max_brake + 1e-6)
        # Lag in road terms: where the leader was `lag` seconds (plus tolerance) ago, the follower has been.
        late = int(lag) + 3
        assert np.all(_position(follower)[late:seconds] >= _position(leader)[: seconds - late] - 2.0)
        fuel[lag] = _cheapest_fuel_g(builder, follower)
    assert fuel[2.0] < _cheapest_fuel_g(builder, leader)
    assert fuel[8.0] < fuel[2.0]
    # Coarse-to-fine refinement strictly improves over the single-pass coarse DP.
    coarse_fuel = _cheapest_fuel_g(builder, TrafficFollowingSpeedOptimizer(2.0, refine=False).optimize(leader, fuel_map))
    assert fuel[2.0] < coarse_fuel
    with pytest.raises(DataValidationError):
        TrafficFollowingSpeedOptimizer(0.0)


def test_ceiling_speed_plan_respects_ceiling_and_acceleration_envelope(
    builder: GearFuelTableBuilder,
    fuel_map: CheapestFuelRateMap,
    envelope: AccelerationEnvelope,
    city_cycle: DriveCycle,
) -> None:
    given = DriveCycle("city start", city_cycle.time_s[:341], city_cycle.speed_mps[:341].copy())
    coarse = SpeedProfileOptimizer(envelope, 0.5, True, 0.05, refinement_passes=0).optimize(given, fuel_map)
    refined = SpeedProfileOptimizer(envelope, 0.5, True, 0.05, refinement_passes=2).optimize(given, fuel_map)
    assert _cheapest_fuel_g(builder, refined) <= _cheapest_fuel_g(builder, coarse)
    accel = np.diff(refined.speed_mps)
    mid_v = 0.5 * (refined.speed_mps[1:] + refined.speed_mps[:-1])
    assert np.all(accel <= envelope.maximum_acceleration_mps2(mid_v) + 1e-6)
    assert np.all(accel >= -envelope.maximum_braking_mps2 - 1e-6)
    gpos = _position(given)
    ppos = _position(refined)
    distinct, first_index = np.unique(gpos, return_index=True)
    ceiling = np.sqrt(np.interp(ppos, distinct, given.speed_mps[first_index] ** 2))
    assert np.all(refined.speed_mps <= ceiling + 1e-6)


def test_limited_preview_follower_stays_behind_and_gains_from_seeing_further(
    builder: GearFuelTableBuilder, fuel_map: CheapestFuelRateMap, city_cycle: DriveCycle
) -> None:
    leader = DriveCycle("city start", city_cycle.time_s[:341], city_cycle.speed_mps[:341].copy())
    fuel = {}
    for preview in (5.0, 30.0):
        optimizer = LimitedPreviewFollowingOptimizer(5.0, preview)
        follower = optimizer.optimize(leader, fuel_map)
        assert optimizer.emergency_moves == 0
        assert follower.speed_mps[0] == 0.0 and follower.speed_mps[-1] == 0.0
        # Within the planner's own 2 m resolution.
        assert follower.distance_m == pytest.approx(leader.distance_m, abs=2.0)
        seconds = leader.time_s.size
        assert (_position(follower)[:seconds] - _position(leader)).max() <= 2.0
        fuel[preview] = _cheapest_fuel_g(builder, follower)
    all_knowing = _cheapest_fuel_g(builder, TrafficFollowingSpeedOptimizer(5.0).optimize(leader, fuel_map))
    assert all_knowing <= fuel[30.0] * 1.01
    assert fuel[30.0] < fuel[5.0]
    with pytest.raises(DataValidationError):
        LimitedPreviewFollowingOptimizer(5.0, 0.5)


def test_gear_aware_plan_is_a_valid_drive_and_no_worse_under_the_shift_rules(
    builder: GearFuelTableBuilder,
    fuel_map: CheapestFuelRateMap,
    envelope: AccelerationEnvelope,
    city_cycle: DriveCycle,
) -> None:
    rules = ShiftRules(minimum_dwell_s=2, shift_penalty_g=0.1, maximum_gear_step=1)
    given = DriveCycle("city start", city_cycle.time_s[:341], city_cycle.speed_mps[:341].copy())
    gear_map = GearFuelRateMap(builder, 30.0, (-2.0, 2.0), (-0.01, 0.01))
    # Both maps describe the same vehicle: the cheapest gear of one is the other.
    state = (np.array([12.0, 20.5]), np.array([0.3, 0.0]), np.array([0.0, 0.0025]))
    assert gear_map.rates_gps(*state).min(axis=1) == pytest.approx(fuel_map.rate_gps(*state), rel=1e-4)
    plain = SpeedProfileOptimizer(envelope, BAND).optimize(given, fuel_map)
    aware = GearAwareSpeedProfileOptimizer(envelope, rules, BAND).optimize(given, gear_map)
    assert aware.speed_mps[0] == 0.0 and aware.speed_mps[-1] == 0.0
    assert aware.duration_s <= given.duration_s + 1.0
    assert aware.distance_m == pytest.approx(given.distance_m, rel=0.002)
    optimizer = DynamicProgrammingGearOptimizer(rules)
    cost = {
        name: rules.penalized_cost_g(optimizer.optimize(builder.build(drive)))
        for name, drive in (("given", given), ("plain", plain), ("aware", aware))
    }
    assert cost["aware"] < cost["given"]
    # Planning with the gears in view should not lose to planning without them (1 % for the coarser time search).
    assert cost["aware"] <= cost["plain"] * 1.01


def test_engine_stop_saves_the_idling_beyond_the_restart_cost(builder: GearFuelTableBuilder) -> None:
    hop = [2.0, 4.0, 6.0, 4.0, 2.0]
    speed = np.array([0.0] * 21 + hop + [0.0] * 5 + hop + [0.0] * 16)
    plan = DynamicProgrammingGearOptimizer(ShiftRules()).optimize(
        builder.build(DriveCycle("stops", np.arange(float(speed.size)), speed))
    )
    idle_g = float(plan.fuel_g[0])
    assert idle_g > 0.0
    burned = float(plan.fuel_g.sum())
    engine_stop = EngineStopAtStandstill(10.0)
    # Stops of 20, 4 and 15 s: the short one costs 6 s of idling if the engine is switched off anyway.
    # The idle rate differs by about a percent between standing seconds, hence the tolerance.
    assert burned - engine_stop.fuel_g(plan, only_worthwhile_stops=True) == pytest.approx(15.0 * idle_g, rel=0.03)
    assert burned - engine_stop.fuel_g(plan, only_worthwhile_stops=False) == pytest.approx(9.0 * idle_g, rel=0.03)
    with pytest.raises(DataValidationError):
        EngineStopAtStandstill(-1.0)


def test_speed_optimizer_rejects_bad_input(envelope: AccelerationEnvelope, fuel_map: CheapestFuelRateMap) -> None:
    with pytest.raises(DataValidationError):
        SpeedProfileOptimizer(envelope, 0.0)
    moving_end = DriveCycle("no stop", np.arange(4.0), np.array([0.0, 3.0, 6.0, 6.0]))
    with pytest.raises(DataValidationError):
        SpeedProfileOptimizer(envelope, BAND).optimize(moving_end, fuel_map)
