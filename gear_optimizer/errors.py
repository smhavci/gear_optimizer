"""Error classes shared by the whole package.

Every failure is raised as one of these so callers (scripts, the user interface)
can tell the kind of problem apart and show a suitable message.
"""


class GearOptimizerError(Exception):
    """Base class for every error raised by this package."""


class DataNotFoundError(GearOptimizerError):
    """A required file, sheet, column or record does not exist."""


class DataValidationError(GearOptimizerError):
    """Data was found but its content is not what the model can safely use."""


class InfeasibleDriveError(GearOptimizerError):
    """The vehicle cannot follow the requested speed profile in any gear."""
