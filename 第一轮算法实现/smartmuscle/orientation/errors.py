"""Stable error types for the A06 orientation module.

Only *programmer / contract* errors raise.  Data-quality problems (missing
samples, gaps, non-finite values, magnetic disturbance, low motion) are normal
stream states and are returned as ``Orientation`` / ``OrientationFeatures``
values with a ``reason`` code instead.
"""

from __future__ import annotations


class OrientationError(Exception):
    """Base class for A06 errors."""

    code = "orientation_error"

    def __init__(self, message: str = "", code: str | None = None) -> None:
        if code is not None:
            self.code = code
        super().__init__(message)


class OrientationInputError(OrientationError, ValueError):
    """Malformed caller input (wrong shape, missing required field, bad unit)."""

    code = "orientation_input_error"


class OrientationStateError(OrientationError, ValueError):
    """State object used with the wrong device / after an invalid reset."""

    code = "orientation_state_error"


class ReviewPolicyError(OrientationError, ValueError):
    """A review policy / gain report is structurally invalid."""

    code = "review_policy_invalid"
