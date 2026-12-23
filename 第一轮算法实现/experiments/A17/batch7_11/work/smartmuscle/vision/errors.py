"""Stable A13 input errors.

All public A13 entries raise :class:`VisionInputError` for malformed input.
Missing/occluded evidence is *not* an error: it is returned as an explicit
``None`` value with a reason code on the trajectory / ROM result.
"""

from __future__ import annotations


class VisionInputError(ValueError):
    """Malformed A13 input; ``code`` is the stable machine-readable token."""

    def __init__(self, code: str, message: str | None = None) -> None:
        self.code = code
        self.message = message or code
        super().__init__(f"{code}: {self.message}")

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.code}: {self.message}"


__all__ = ["VisionInputError"]
