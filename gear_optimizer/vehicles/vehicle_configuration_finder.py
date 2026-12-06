"""Finds the EPA test configurations that belong to a vehicle definition."""

from gear_optimizer.data_paths import DataPaths
from gear_optimizer.errors import DataNotFoundError, DataValidationError
from gear_optimizer.vehicles.epa_test_car_list_reader import EpaTestCarListReader
from gear_optimizer.vehicles.epa_test_record import EpaTestRecord
from gear_optimizer.vehicles.vehicle_configuration import VehicleConfiguration
from gear_optimizer.vehicles.vehicle_definition import VehicleDefinition

CITY_TEST_CATEGORY = "FTP"
HIGHWAY_TEST_CATEGORY = "HWY"
DISPLACEMENT_TOLERANCE_L = 0.05

ConfigurationKey = tuple[str, str, float, float, float, float, float, float]


class VehicleConfigurationFinder:
    """Selects and groups EPA test rows for the vehicles of the study.

    A row belongs to a vehicle when make, model name, displacement, rated power,
    transmission type, number of gears and test fuel all match its definition.
    Rows are then grouped into configurations that share test weight, axle
    ratio, N/V ratio and road-load coefficients.
    """

    def __init__(self, data_paths: DataPaths, reader: EpaTestCarListReader) -> None:
        self._data_paths = data_paths
        self._reader = reader

    def find_all(self, definition: VehicleDefinition) -> tuple[VehicleConfiguration, ...]:
        """Every tested configuration of the vehicle, in the order the EPA lists them."""
        list_path = self._data_paths.test_car_list(definition.test_car_list_file)
        records = [
            record
            for record in self._reader.read_make(list_path, definition.make)
            if self._matches(record, definition)
        ]
        if not records:
            raise DataNotFoundError(
                f"{definition.vehicle_id}: no matching city/highway test rows in {definition.test_car_list_file}"
            )
        grouped: dict[ConfigurationKey, list[EpaTestRecord]] = {}
        for record in self._without_repeated_tests(records, definition):
            grouped.setdefault(self._key(record, definition), []).append(record)
        return tuple(self._to_configuration(definition, key, rows) for key, rows in grouped.items())

    def find_reference(self, definition: VehicleDefinition) -> VehicleConfiguration:
        """The configuration used for the optimization experiments.

        Rule: the first configuration in EPA's listing order that has both a
        city and a highway result. The rule is fixed in advance so that no
        configuration is hand-picked for a favourable outcome.
        """
        for configuration in self.find_all(definition):
            if configuration.has_city_and_highway_tests:
                return configuration
        raise DataNotFoundError(f"{definition.vehicle_id}: no configuration has both city and highway tests")

    @staticmethod
    def _without_repeated_tests(
        records: list[EpaTestRecord], definition: VehicleDefinition
    ) -> list[EpaTestRecord]:
        """Keep one row per laboratory test.

        The EPA repeats a test row once for every exhaust aftertreatment device
        of the vehicle, so one test can appear several times. Rows sharing a
        test number must agree on everything this project reads.
        """
        first_seen: dict[tuple[str, str], EpaTestRecord] = {}
        for record in records:
            identity = (record.test_number, record.test_category)
            earlier = first_seen.setdefault(identity, record)
            if earlier != record:
                raise DataValidationError(
                    f"{definition.vehicle_id}: EPA test {record.test_number} appears with conflicting values"
                )
        return list(first_seen.values())

    @staticmethod
    def _matches(record: EpaTestRecord, definition: VehicleDefinition) -> bool:
        model_names = {name.casefold() for name in definition.model_names}
        return (
            record.model.casefold() in model_names
            and abs(record.displacement_l - definition.displacement_l) <= DISPLACEMENT_TOLERANCE_L
            and record.rated_horsepower in definition.rated_horsepower
            and record.transmission_code in definition.transmission_codes
            and record.gear_count == definition.gear_count
            and record.fuel_description == definition.test_fuel_description
            and record.test_category in (CITY_TEST_CATEGORY, HIGHWAY_TEST_CATEGORY)
        )

    @staticmethod
    def _key(record: EpaTestRecord, definition: VehicleDefinition) -> ConfigurationKey:
        coefficients = (
            record.target_coef_a_lbf,
            record.target_coef_b_lbf_per_mph,
            record.target_coef_c_lbf_per_mph2,
        )
        if any(value is None for value in coefficients):
            raise DataValidationError(
                f"{definition.vehicle_id}: EPA row for '{record.model}' has no road-load coefficients"
            )
        return (
            record.model,
            record.drive_code,
            record.equivalent_test_weight_lb,
            record.axle_ratio,
            record.nv_ratio,
            float(coefficients[0]),
            float(coefficients[1]),
            float(coefficients[2]),
        )

    @staticmethod
    def _to_configuration(
        definition: VehicleDefinition, key: ConfigurationKey, rows: list[EpaTestRecord]
    ) -> VehicleConfiguration:
        model, drive_code, test_weight, axle_ratio, nv_ratio, coef_a, coef_b, coef_c = key
        if test_weight <= 0.0 or axle_ratio <= 0.0 or nv_ratio <= 0.0:
            raise DataValidationError(
                f"{definition.vehicle_id}: test weight, axle ratio and N/V must be positive for '{model}'"
            )
        missing = [row for row in rows if row.fuel_economy_mpg is None]
        if missing:
            raise DataValidationError(
                f"{definition.vehicle_id}: {len(missing)} EPA test row(s) for '{model}' have no fuel economy in MPG"
            )
        return VehicleConfiguration(
            definition=definition,
            epa_model_name=model,
            drive_code=drive_code,
            equivalent_test_weight_lb=test_weight,
            axle_ratio=axle_ratio,
            nv_ratio=nv_ratio,
            target_coef_a_lbf=coef_a,
            target_coef_b_lbf_per_mph=coef_b,
            target_coef_c_lbf_per_mph2=coef_c,
            city_fuel_economy_mpg=tuple(
                float(row.fuel_economy_mpg) for row in rows if row.test_category == CITY_TEST_CATEGORY
            ),
            highway_fuel_economy_mpg=tuple(
                float(row.fuel_economy_mpg) for row in rows if row.test_category == HIGHWAY_TEST_CATEGORY
            ),
        )
