"""A chassis-dynamometer test recorded by the EPA at 10 Hz."""

from dataclasses import dataclass

import numpy as np

from gear_optimizer.cycles.drive_cycle import DriveCycle
from gear_optimizer.errors import DataValidationError

SAMPLES_PER_SECOND = 10
STANDSTILL_SPEED_MPS = 0.03


@dataclass(frozen=True)
class RecordedDrive:
    """Measured signals of one test run, ten samples per second from time zero."""

    name: str
    speed_mps: np.ndarray
    engine_speed_rpm: np.ndarray
    commanded_gear: np.ndarray
    fuel_flow_gps: np.ndarray
    alternator_power_w: np.ndarray

    def __post_init__(self) -> None:
        sizes = {
            signal.shape
            for signal in (
                self.speed_mps,
                self.engine_speed_rpm,
                self.commanded_gear,
                self.fuel_flow_gps,
                self.alternator_power_w,
            )
        }
        if len(sizes) != 1 or self.speed_mps.ndim != 1 or self.speed_mps.size < 2 * SAMPLES_PER_SECOND:
            raise DataValidationError(f"{self.name}: recorded signals must be equally long and cover at least 2 s")

    @property
    def whole_seconds(self) -> int:
        return (self.speed_mps.size - 1) // SAMPLES_PER_SECOND

    def to_drive_cycle(self) -> DriveCycle:
        """The driven speed at one-second steps, as the model needs it.

        Each one-second value is the average of the recording over the second
        centred on it, which removes the measurement noise of the roller speed
        that would otherwise appear as acceleration. Speeds below 0.03 m/s are
        treated as standstill.
        """
        half = SAMPLES_PER_SECOND // 2
        padded = np.concatenate([np.full(half, self.speed_mps[0]), self.speed_mps, np.full(half, self.speed_mps[-1])])
        window = np.ones(2 * half + 1) / (2 * half + 1)
        smooth = np.convolve(padded, window, mode="valid")
        seconds = self.whole_seconds
        at_seconds = smooth[: seconds * SAMPLES_PER_SECOND + 1 : SAMPLES_PER_SECOND]
        return DriveCycle(
            name=f"recorded {self.name}",
            time_s=np.arange(seconds + 1, dtype=float),
            speed_mps=np.where(at_seconds < STANDSTILL_SPEED_MPS, 0.0, at_seconds),
        )

    def gear_per_second(self) -> np.ndarray:
        """The commanded gear in the middle of every one-second interval."""
        seconds = self.whole_seconds
        middle = self.commanded_gear[SAMPLES_PER_SECOND // 2 : seconds * SAMPLES_PER_SECOND : SAMPLES_PER_SECOND]
        return np.rint(middle).astype(int)

    def per_second_mean(self, signal: np.ndarray) -> np.ndarray:
        """Average of a 10 Hz signal over every one-second interval."""
        seconds = self.whole_seconds
        return signal[: seconds * SAMPLES_PER_SECOND].reshape(seconds, SAMPLES_PER_SECOND).mean(axis=1)
