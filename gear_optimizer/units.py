"""Exact conversion factors between the EPA's U.S. units and SI/metric units."""

import math

KILOGRAMS_PER_POUND = 0.45359237
NEWTONS_PER_POUND_FORCE = 4.4482216152605
METERS_PER_SECOND_PER_MPH = 0.44704
KILOMETERS_PER_MILE = 1.609344
LITERS_PER_US_GALLON = 3.785411784
RPM_PER_RADIAN_PER_SECOND = 60.0 / (2.0 * math.pi)
KMH_PER_METER_PER_SECOND = 3.6


def liters_per_100km_from_mpg(miles_per_gallon: float) -> float:
    """Convert U.S. fuel economy (higher is better) to metric consumption (lower is better)."""
    if miles_per_gallon <= 0.0:
        raise ValueError(f"Fuel economy must be positive, got {miles_per_gallon}")
    return 100.0 * LITERS_PER_US_GALLON / (KILOMETERS_PER_MILE * miles_per_gallon)
