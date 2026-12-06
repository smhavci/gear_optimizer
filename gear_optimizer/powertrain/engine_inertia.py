"""The torque needed to speed up the engine's own rotating parts."""

from gear_optimizer.errors import DataValidationError

# US EPA, "Benchmarking and Modeling of a Conventional Mid-Size Car Using ALPHA",
# SAE 2015-01-1140, section "Inertia", p. 5: an in-vehicle spin-down test of the
# 2013 Chevrolet Malibu 2.5 L engine matched "a 0.2 kg-m^2 total inertia" for
# the engine, its attached components and the torque converter impeller.
EPA_MALIBU_ENGINE_AND_IMPELLER_INERTIA_KGM2 = 0.2


class EngineInertia:
    """Rotational inertia of the engine with everything that always turns with it.

    While the vehicle accelerates in a gear, the engine speeds up with it and
    part of its torque goes into its own rotating mass instead of the wheels.
    The effect grows with the square of the gear ratio, so it matters most in
    the low gears. While the vehicle slows down in gear, the same amount comes
    back and reduces the torque the engine has to give.
    """

    def __init__(self, description: str, inertia_kgm2: float) -> None:
        if not 0.0 <= inertia_kgm2 < 5.0:
            raise DataValidationError(f"{description}: engine inertia must be between 0 and 5 kg m^2")
        self.description = description
        self.inertia_kgm2 = inertia_kgm2

    @classmethod
    def none(cls) -> "EngineInertia":
        return cls("no engine inertia", 0.0)

    @classmethod
    def epa_malibu_measurement(cls) -> "EngineInertia":
        return cls(
            f"{EPA_MALIBU_ENGINE_AND_IMPELLER_INERTIA_KGM2:g} kg m^2 engine and converter impeller inertia "
            "(EPA measurement on the 2013 Malibu 2.5 L, SAE 2015-01-1140)",
            EPA_MALIBU_ENGINE_AND_IMPELLER_INERTIA_KGM2,
        )
