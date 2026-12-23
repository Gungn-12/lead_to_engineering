"""Stable error types for the A10 classifier boundary.

The classification functions are pure.  Errors below describe malformed
inputs, feature-contract mismatches and invalid local model artifacts; normal
availability refusals are returned as ``ClassificationResult`` objects instead
of being raised.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


class ClassificationError(ValueError):
    """Base error carrying a stable machine-readable ``code``."""

    def __init__(self, code: str, message: str, *, details: Mapping[str, Any] | None = None):
        self.code = str(code)
        self.message = str(message)
        self.details = dict(details or {})
        super().__init__(f"{self.code}: {self.message}")


class FeatureInputError(ClassificationError):
    """Malformed rep/signals metadata or an unavailable/invalid feature input."""


class ModelArtifactError(ClassificationError):
    """A saved A10 model card, weight file or digest is invalid."""


@dataclass(frozen=True)
class CompatibilityIssue:
    """One exact feature/model contract difference."""

    field: str
    expected: Any
    actual: Any
    code: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "expected": self.expected,
            "actual": self.actual,
            "code": self.code,
        }


class ModelCompatibilityError(ClassificationError):
    """A feature vector does not match the model's declared feature contract."""

    def __init__(
        self,
        issues: tuple[CompatibilityIssue, ...] | list[CompatibilityIssue],
        *,
        message: str = "feature vector is not compatible with this model",
    ):
        self.issues = tuple(issues)
        if self.issues:
            code = f"model_feature_contract_mismatch:{self.issues[0].field}"
        else:
            code = "model_feature_contract_mismatch"
        super().__init__(code, message, details={"issues": [item.to_dict() for item in self.issues]})
