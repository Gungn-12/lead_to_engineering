"""Stable A15 input/state exceptions (all ValueError subclasses)."""

from __future__ import annotations


class CoordinationError(ValueError):
    """Base error for A15 with a machine-readable ``code``."""

    def __init__(self, message: str, *, code: str = "coordination_error") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class CoordinationInputError(CoordinationError):
    """Structurally invalid input (wrong type, non-finite, bad interval, ...)."""

    def __init__(self, message: str, *, code: str = "invalid_input") -> None:
        super().__init__(message, code=code)


class CoordinationConflictError(CoordinationError):
    """Same message/event identity replayed with a different payload."""

    def __init__(self, message: str, *, code: str = "content_conflict") -> None:
        super().__init__(message, code=code)


class CoordinationSessionError(CoordinationError):
    """A message belongs to another A09 session/set (switch with start_session)."""

    def __init__(self, message: str, *, code: str = "session_mismatch") -> None:
        super().__init__(message, code=code)


class CoordinationWatermarkError(CoordinationError):
    """A same-continuity watermark was malformed or moved backward."""

    def __init__(self, message: str, *, code: str = "watermark_error") -> None:
        super().__init__(message, code=code)
