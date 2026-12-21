"""Error and result types produced by contract validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable


@dataclass(frozen=True)
class Violation:
    """One machine-readable contract violation.

    ``path`` uses a JSONPath-like dotted path rooted at the supplied record.
    For collection checks it starts with ``records[i]``.  Error codes are
    stable within contract major version 1; the human message may be improved.
    """

    code: str
    path: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "path": self.path, "message": self.message}


class ContractViolation(ValueError):
    """Raised when a caller asks validation/deserialization to fail fast."""

    def __init__(
        self,
        violations: Iterable[Violation] | Violation,
        *,
        message: str | None = None,
        record_type: str | None = None,
    ) -> None:
        if isinstance(violations, Violation):
            items = (violations,)
        else:
            items = tuple(violations)
        self.violations = items
        self.record_type = record_type
        detail = "; ".join(f"{item.code} at {item.path}: {item.message}" for item in items)
        super().__init__(message or detail or "contract violation")

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_type": self.record_type,
            "errors": [item.to_dict() for item in self.violations],
        }


@dataclass(frozen=True)
class ValidationResult:
    """Result returned by ``validate_record`` and ``validate_records``.

    The result is truthy only when valid.  Callers that prefer exceptions may
    pass ``raise_on_error=True`` or call ``raise_for_errors``.
    """

    valid: bool
    record_type: str | None = None
    errors: tuple[Violation, ...] = field(default_factory=tuple)
    checked_records: int = 0

    def __bool__(self) -> bool:
        return self.valid

    def raise_for_errors(self) -> None:
        if not self.valid:
            raise ContractViolation(self.errors, record_type=self.record_type)

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "record_type": self.record_type,
            "checked_records": self.checked_records,
            "errors": [item.to_dict() for item in self.errors],
        }


@dataclass(frozen=True)
class CompatibilityResult:
    """Result of comparing a model manifest with a required feature contract."""

    compatible: bool
    issues: tuple[Violation, ...] = field(default_factory=tuple)

    def __bool__(self) -> bool:
        return self.compatible

    def to_dict(self) -> dict[str, Any]:
        return {
            "compatible": self.compatible,
            "issues": [item.to_dict() for item in self.issues],
        }


def make_violation(code: str, path: str, message: str) -> Violation:
    return Violation(code=code, path=path, message=message)

