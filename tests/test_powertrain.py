"""Checks the per-second fuel model against values worked out by hand."""

import numpy as np
import pytest

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.cycles.epa_drive_cycle_reader import EpaDriveCycleReader
from gear_optimizer.data_paths import DataPaths
from gear_optimizer.engines.alpha_engine_package_reader import AlphaEnginePackageReader
from gear_optimizer.errors import DataValidationError, InfeasibleDriveError
from gear_optimizer.powertrain.accessory_load import AccessoryLoad
from gear_optimizer.powertrain.engine_inertia import EngineInertia
from gear_optimizer.powertrain.fuel_cut_limit import FuelCutLimit
from gear_optimizer.powertrain.cheapest_gear_selector import CheapestGearSelector
from gear_optimizer.powertrain.gear_fuel_table_builder import GearFuelTableBuilder
from gear_optimizer.powertrain.gear_plan import GearPlan
from gear_optimizer.transmissions.driveline_catalog import DrivelineCatalog
from gear_optimizer.transmissions.driveline_loss_model import ConstantEfficiencyDriveline
from gear_optimizer.transmissions.measured_torque_loss_driveline import MeasuredTorqueLossDriveline
from gear_optimizer.transmissions.torque_converter_catalog import TorqueConverterCatalog
from gear_optimizer.units import RPM_PER_RADIAN_PER_SECOND, liters_per_100km_from_mpg
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.vehicle_catalog import VehicleCatalog
from gear_optimizer.vehicles.vehicle_configuration_finder import VehicleConfigurationFinder

DATA_PATHS = DataPaths.from_repository()
CATALOG = VehicleCatalog.load(DATA_PATHS.vehicle_catalog)
CONFIGURATION = VehicleConfigurationFinder(DATA_PATHS, EpaTestCarListReader()).find_reference(
    CATALOG.get("mazda3_2014_2_0")
)
LOSSLESS = ConstantEfficiencyDriveline(1.0)
ENGINE = AlphaEnginePackageReader().read(DATA_PATHS.engine_map(CONFIGURATION.definition.engine_map_file))


def constant_speed_cycle(speed_mps: float, seconds: int = 10) -> DriveCycle:
    return DriveCycle(
        name=f"constant {speed_mps} m/s",
        time_s=np.arange(seconds + 1, dtype=float),
        speed_mps=np.full(seconds + 1, speed_mps),
    )


def test_cruise_operating_point_matches_hand_calculation() -> None:
    speed_mps = 25.0
    table = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(constant_speed_cycle(speed_mps))
    top = table.gear_count - 1
    # 2014 Mazda3: A=20.37 lbf, B=0.21162 lbf/mph, C=0.017038 lbf/mph^2, N/V=29.1 rpm/mph.
    speed_mph = speed_mps / 0.44704
    force_n = (20.37 + 0.21162 * speed_mph + 0.017038 * speed_mph**2) * 4.4482216152605
    expected_rpm = 29.1 * speed_mph
    expected_torque = force_n * speed_mps / (expected_rpm * 2.0 * np.pi / 60.0)
    assert table.engine_speed_radps[0, top] * RPM_PER_RADIAN_PER_SECOND == pytest.approx(expected_rpm)
    assert table.engine_torque_nm[0, top] == pytest.approx(expected_torque)
    assert table.distance_m.sum() == pytest.approx(250.0)
    assert table.feasible[0, top]


def test_lower_efficiency_needs_more_fuel() -> None:
    cycle = constant_speed_cycle(25.0)
    selector = CheapestGearSelector()
    ideal = selector.select(GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(cycle))
    lossy = selector.select(GearFuelTableBuilder(CONFIGURATION, ENGINE, ConstantEfficiencyDriveline(0.9)).build(cycle))
    assert lossy.fuel_g.sum() > ideal.fuel_g.sum()


def test_standstill_idles_in_first_gear() -> None:
    table = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(constant_speed_cycle(0.0))
    plan = CheapestGearSelector().select(table)
    idle_speed = float(ENGINE.idle_speed_by_vehicle_speed.at(np.asarray(0.0)))
    assert np.all(plan.gear_numbers == 1)
    assert not table.feasible[:, 1:].any()
    assert table.engine_speed_radps[0, 0] == pytest.approx(idle_speed)
    assert table.engine_torque_nm[0, 0] == 0.0
    assert 0.05 < table.fuel_rate_gps[0, 0] < 0.5


def test_cheapest_plan_is_never_beaten_by_a_fixed_gear() -> None:
    cycle = EpaDriveCycleReader().read(DATA_PATHS.drive_cycle("hwycol.txt"))
    table = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(cycle)
    plan = CheapestGearSelector().select(table)
    cheapest_possible = np.min(table.fuel_rate_gps, axis=1) * table.step_s
    assert plan.fuel_g.sum() == pytest.approx(cheapest_possible.sum())
    assert plan.shift_count > 0
    consumption = plan.liters_per_100km(ENGINE.fuel_density_kg_per_l, 0.0, float(cycle.time_s[-1]))
    assert 2.5 < consumption < liters_per_100km_from_mpg(CONFIGURATION.highway_fuel_economy_mpg[0])


def test_impossible_acceleration_is_reported() -> None:
    cycle = DriveCycle(name="impossible", time_s=np.asarray([0.0, 1.0, 2.0]), speed_mps=np.asarray([0.0, 30.0, 60.0]))
    with pytest.raises(InfeasibleDriveError):
        GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(cycle)


def test_plan_with_an_unusable_gear_is_rejected() -> None:
    table = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(constant_speed_cycle(0.0))
    with pytest.raises(InfeasibleDriveError):
        GearPlan(table=table, gear_numbers=np.full(table.interval_count, table.gear_count))


def test_invalid_efficiency_is_rejected() -> None:
    with pytest.raises(DataValidationError):
        ConstantEfficiencyDriveline(0.0)


def test_measured_ub80e_losses_are_plausible_and_raise_fuel_use() -> None:
    camry = CATALOG.get("toyota_camry_2018_2_5")
    driveline = DrivelineCatalog(DATA_PATHS, LOSSLESS).for_vehicle(camry)
    assert isinstance(driveline, MeasuredTorqueLossDriveline)
    assert driveline.gear_count == 8
    # SAE 2020-01-1286: Table 5 gives 15.8 Nm at idle in drive; Figure 9 shows losses of a few Nm
    # at low torque rising with torque, and 90 % of points within 1 Nm of the per-gear average.
    speed = np.asarray([150.0])
    assert driveline.standstill_torque_nm(speed)[0] == pytest.approx(15.85, abs=0.1)
    assert np.all((0.0 < driveline.loss_per_torque) & (driveline.loss_per_torque < 0.12))
    assert np.all(driveline.fit_rms_error_nm < 1.5)
    assert 100.0 < driveline.engine_torque_nm(5, np.asarray([100.0]), speed)[0] < 112.0
    assert driveline.engine_torque_nm(5, np.asarray([-50.0]), speed)[0] > -50.0


def test_measured_6t40_losses_are_plausible() -> None:
    catalog = DrivelineCatalog(DATA_PATHS, LOSSLESS)
    malibu = catalog.for_vehicle(CATALOG.get("chevrolet_malibu_2013_2_5"))
    assert isinstance(malibu, MeasuredTorqueLossDriveline)
    assert malibu.gear_count == 6
    assert malibu.stall_k_factor_rpm_per_sqrt_nm == pytest.approx(204.1, abs=0.1)
    # FEV table, 1st gear, 93 degC, 1000 rpm, 100 Nm: efficiency 88.53 % -> loss 11.5 Nm.
    assert malibu.engine_torque_nm(0, np.asarray([88.53]), np.asarray([1000.0 / 9.5493]))[0] == pytest.approx(
        100.0, abs=2.5
    )
    assert np.all(malibu.fit_rms_error_nm < 2.5)
    idle = malibu.standstill_torque_nm(np.asarray([650.0 / 9.5493]))[0]
    assert 10.0 < idle < 25.0
    # Vehicles without their own measurement share the same stand-in model.
    assert catalog.for_vehicle(CATALOG.get("mazda6_2018_2_5")) is catalog.for_vehicle(
        CATALOG.get("mazda_cx5_2018_2_5")
    )
    assert not CATALOG.get("mazda6_2018_2_5").transmission_test_is_own


def test_measured_845re_losses_stand_in_for_the_bmw() -> None:
    bmw = DrivelineCatalog(DATA_PATHS, LOSSLESS).for_vehicle(CATALOG.get("bmw_535d_2015"))
    assert isinstance(bmw, MeasuredTorqueLossDriveline)
    assert bmw.gear_count == 8
    assert bmw.separate_differential_efficiency == 0.985
    assert bmw.stall_k_factor_rpm_per_sqrt_nm is None
    # FEV table, 1st gear, 100 degC, 1000 rpm, 100 Nm: efficiency 94.34 %, then 1.5 % for the differential.
    wheel_side_torque = 94.34 * 0.985
    assert bmw.engine_torque_nm(0, np.asarray([wheel_side_torque]), np.asarray([1000.0 / 9.5493]))[
        0
    ] == pytest.approx(100.0, abs=2.5)
    assert np.all(bmw.fit_rms_error_nm < 2.5)
    assert 0.0 < bmw.standstill_torque_nm(np.asarray([57.6]))[0] < 15.0


def test_accessory_load_adds_the_expected_engine_torque() -> None:
    cycle = constant_speed_cycle(25.0)
    plain = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(cycle)
    loaded = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS, AccessoryLoad.epa_present_vehicles()).build(cycle)
    top = plain.gear_count - 1
    # 390 W electrical at 65 % alternator efficiency is 600 W at the engine.
    assert AccessoryLoad.epa_present_vehicles().engine_power_w(4) == pytest.approx(np.full(4, 600.0))
    extra_torque = loaded.engine_torque_nm[0, top] - plain.engine_torque_nm[0, top]
    assert extra_torque * plain.engine_speed_radps[0, top] == pytest.approx(600.0)
    assert loaded.fuel_rate_gps[0, top] > plain.fuel_rate_gps[0, top]
    with pytest.raises(DataValidationError):
        AccessoryLoad("bad", -1.0, 0.65)
    with pytest.raises(DataValidationError):
        GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS, AccessoryLoad("short", np.ones(3), 0.65)).build(cycle)


def test_engine_inertia_adds_torque_when_accelerating_and_returns_it_when_slowing() -> None:
    inertia = EngineInertia.epa_malibu_measurement()
    speeding_up = DriveCycle(name="up", time_s=np.asarray([0.0, 1.0]), speed_mps=np.asarray([20.0, 21.0]))
    plain = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(speeding_up)
    loaded = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS, engine_inertia=inertia).build(speeding_up)
    # Third gear: engine speed changes by N/V * ratio(3rd)/ratio(top) rpm per mph of road speed.
    rpm_per_mps = 29.1 / 0.44704 * 1.452 / 0.599
    expected = 0.2 * rpm_per_mps * 2.0 * np.pi / 60.0 * 1.0
    assert loaded.engine_torque_nm[0, 2] - plain.engine_torque_nm[0, 2] == pytest.approx(expected)
    # The effect is larger in a lower gear.
    assert (loaded.engine_torque_nm[0, 1] - plain.engine_torque_nm[0, 1]) > expected
    slowing = DriveCycle(name="down", time_s=np.asarray([0.0, 1.0]), speed_mps=np.asarray([21.0, 20.9]))
    plain = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(slowing)
    loaded = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS, engine_inertia=inertia).build(slowing)
    assert loaded.engine_torque_nm[0, 2] < plain.engine_torque_nm[0, 2]
    with pytest.raises(DataValidationError):
        EngineInertia("bad", -0.1)


def test_measured_converter_reproduces_its_own_test_points() -> None:
    converters = TorqueConverterCatalog(DATA_PATHS)
    malibu = converters.for_vehicle(CATALOG.get("chevrolet_malibu_2013_2_5"))
    assert malibu.stall_k_factor == pytest.approx(204.1, abs=0.1)
    # FEV table row at speed ratio 0.5: turbine 1000 rpm, input torque 103.8 Nm, torque ratio 1.36, K 196.3.
    to_radps = 1.0 / RPM_PER_RADIAN_PER_SECOND
    speed, torque = malibu.engine_point(
        np.asarray([1000.0 * to_radps]), np.asarray([103.8 * 1.36]), np.asarray([600.0 * to_radps])
    )
    assert speed[0] * RPM_PER_RADIAN_PER_SECOND == pytest.approx(2000.0, rel=0.01)
    assert torque[0] == pytest.approx(103.8, rel=0.02)
    # Stall: 96.05 Nm at the engine gives 204.1 * sqrt(96.05) = 2000 rpm.
    speed, torque = malibu.engine_point(np.asarray([0.0]), np.asarray([96.05 * 1.811]), np.asarray([60.0]))
    assert speed[0] * RPM_PER_RADIAN_PER_SECOND == pytest.approx(2000.0, rel=0.01)
    # A light load cannot pull the engine below idle; it then carries the converter's idle drag.
    speed, torque = malibu.engine_point(np.asarray([0.0]), np.asarray([5.0]), np.asarray([650.0 * to_radps]))
    assert speed[0] * RPM_PER_RADIAN_PER_SECOND == pytest.approx(650.0)
    assert torque[0] == pytest.approx((650.0 / 204.1) ** 2, rel=0.01)
    camry = converters.for_vehicle(CATALOG.get("toyota_camry_2018_2_5"))
    assert camry.stall_k_factor == pytest.approx(185.0)
    bmw = converters.for_vehicle(CATALOG.get("bmw_535d_2015"))
    assert bmw.stall_k_factor == pytest.approx(156.8, abs=0.1)
    with pytest.raises(DataValidationError):
        malibu.engine_point(np.asarray([10.0]), np.asarray([-1.0]), np.asarray([60.0]))


def test_open_converter_raises_engine_speed_and_fuel_in_a_launch() -> None:
    cycle = DriveCycle(name="launch", time_s=np.arange(4.0), speed_mps=np.asarray([0.0, 1.5, 3.5, 5.5]))
    converter = TorqueConverterCatalog(DATA_PATHS).for_vehicle(CONFIGURATION.definition)
    plain = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(cycle)
    slipping = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS, converter=converter).build(cycle)
    assert np.all(slipping.engine_speed_radps[:, 0] >= plain.engine_speed_radps[:, 0] - 1e-9)
    assert slipping.fuel_rate_gps[:, 0].sum() > plain.fuel_rate_gps[:, 0].sum()
    # Second gear can also pull away with an open converter; third gear cannot.
    assert slipping.feasible[1, 1] and not slipping.feasible[1, 2]


def test_locked_gears_are_not_used_below_1000_rpm() -> None:
    converter = TorqueConverterCatalog(DATA_PATHS).for_vehicle(CONFIGURATION.definition)
    # Top gear of the 2014 Mazda3 turns 29.1 rpm per mph: 900 rpm at 30.9 mph, 1100 rpm at 37.8 mph.
    slow = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS, converter=converter).build(
        constant_speed_cycle(900.0 / 29.1 * 0.44704)
    )
    fast = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS, converter=converter).build(
        constant_speed_cycle(1100.0 / 29.1 * 0.44704)
    )
    top = slow.gear_count - 1
    assert not slow.feasible[0, top]
    assert fast.feasible[0, top]


def test_hard_launch_revs_the_engine_above_idle() -> None:
    # 0 -> 5 m/s in one second needs more torque than the engine has at idle speed.
    cycle = DriveCycle(name="launch", time_s=np.asarray([0.0, 1.0, 2.0]), speed_mps=np.asarray([0.0, 5.0, 7.0]))
    table = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(cycle)
    idle_speed = float(ENGINE.idle_speed_by_vehicle_speed.at(np.asarray(2.5)))
    assert table.feasible[0, 0]
    assert table.engine_speed_radps[0, 0] > idle_speed
    full_torque = float(ENGINE.full_throttle_torque.at(table.engine_speed_radps[0, 0]))
    assert table.engine_torque_nm[0, 0] <= full_torque


def test_vehicle_uses_its_own_measured_electrical_load_when_there_is_one() -> None:
    catalog = VehicleCatalog.load(DATA_PATHS.vehicle_catalog)
    malibu = AccessoryLoad.for_vehicle(catalog.get("chevrolet_malibu_2013_2_5"))
    assert malibu.engine_power_w(1)[0] == pytest.approx(491.0 / 0.66 + 50.0)
    fusion = AccessoryLoad.for_vehicle(catalog.get("ford_fusion_2013_1_6"))
    assert fusion.engine_power_w(1)[0] == pytest.approx(600.0)


def test_slow_moving_car_burns_at_least_idle_fuel_below_the_fuel_cut_speed() -> None:
    # Slowing down from 8 m/s to 2 m/s: the wheels push the engine the whole time.
    cycle = DriveCycle(name="slowing", time_s=np.arange(4.0), speed_mps=np.array([8.0, 6.0, 4.0, 2.0]))
    limit = FuelCutLimit("test limit", 20.0)
    free = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(cycle)
    limited = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS, fuel_cut=limit).build(cycle)
    standing = GearFuelTableBuilder(CONFIGURATION, ENGINE, LOSSLESS).build(
        DriveCycle(name="standing", time_s=np.arange(2.0), speed_mps=np.zeros(2))
    )
    idle_rate = standing.fuel_rate_gps[0, 0]
    # First interval averages 7 m/s (25 km/h): above the limit, unchanged. The others are below it.
    assert limited.fuel_rate_gps[0, 0] == pytest.approx(free.fuel_rate_gps[0, 0])
    assert free.fuel_rate_gps[2, 0] < idle_rate
    # The idle speed, and with it the idle fuel, varies slightly with road speed.
    assert np.all(limited.fuel_rate_gps[1:, 0] >= 0.95 * idle_rate)
    assert limited.fuel_rate_gps[2, 0] > free.fuel_rate_gps[2, 0]
    with pytest.raises(DataValidationError):
        FuelCutLimit("bad", -1.0)


def test_cylinder_deactivation_map_is_used_where_the_epa_measured_it() -> None:
    reader = AlphaEnginePackageReader()
    mazda_2_5 = reader.read(DATA_PATHS.engine_map("mazda_2018_2_5l_skyactiv_g_tier2.zip"))
    # The package's second map holds 57 measured grid points (580 cells, 523 empty).
    assert 40 <= mazda_2_5.cylinder_deactivation_grid_points <= 57
    assert ENGINE.cylinder_deactivation_grid_points == 0


def test_metric_conversion_of_fuel_economy() -> None:
    assert liters_per_100km_from_mpg(23.5214583) == pytest.approx(10.0, rel=1e-6)
