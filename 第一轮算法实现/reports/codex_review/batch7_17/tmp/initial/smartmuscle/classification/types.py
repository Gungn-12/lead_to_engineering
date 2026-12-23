"""Typed values crossing the A10 feature, model and A11 boundaries."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping

import numpy as np

from .errors import CompatibilityIssue, FeatureInputError, ModelCompatibilityError
from .specs import CLASSES, FeatureSpec


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


@dataclass(frozen=True)
class FeatureVector:
    """Exact ordered feature values plus the definition needed to verify them.

    ``values`` never contains labels, file paths or plan boundaries.  A vector
    from two different definitions is never silently re-ordered or repaired.
    """

    spec: FeatureSpec
    values: tuple[float, ...]
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        raw = tuple(self.values)
        if len(raw) != len(self.spec.names):
            raise FeatureInputError(
                "feature_length_mismatch",
                f"{self.spec.profile} expects {len(self.spec.names)} values, got {len(raw)}",
            )
        converted: list[float] = []
        for index, value in enumerate(raw):
            if isinstance(value, bool):
                raise FeatureInputError("feature_not_numeric", f"feature {index} is boolean")
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise FeatureInputError("feature_not_numeric", f"feature {index} is not numeric") from exc
            if not math.isfinite(number):
                raise FeatureInputError("feature_not_finite", f"feature {index} is not finite")
            converted.append(number)
        object.__setattr__(self, "values", tuple(converted))
        object.__setattr__(self, "diagnostics", dict(self.diagnostics))

    @property
    def names(self) -> tuple[str, ...]:
        return self.spec.names

    @property
    def units(self) -> tuple[str, ...]:
        return self.spec.units

    @property
    def profile(self) -> str:
        return self.spec.profile

    def as_array(self) -> np.ndarray:
        return np.asarray(self.values, dtype=np.float64)

    def value_map(self) -> dict[str, float]:
        return dict(zip(self.spec.names, self.values, strict=True))

    def to_dict(self) -> dict[str, Any]:
        result = self.spec.card_dict()
        result["values"] = list(self.values)
        result["diagnostics"] = _jsonable(self.diagnostics)
        return result


@dataclass(frozen=True)
class FeatureTable:
    """Training/evaluation table in one canonical column order."""

    spec: FeatureSpec
    values: np.ndarray
    subjects: tuple[str, ...]
    labels: tuple[str, ...]
    row_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        values = np.asarray(self.values, dtype=np.float64)
        if values.ndim != 2:
            raise FeatureInputError("feature_table_not_2d", "feature table values must be 2-dimensional")
        if values.shape[1] != len(self.spec.names):
            raise FeatureInputError(
                "feature_length_mismatch",
                f"{self.spec.profile} expects {len(self.spec.names)} columns, got {values.shape[1]}",
            )
        if values.shape[0] != len(self.subjects) or values.shape[0] != len(self.labels):
            raise FeatureInputError("feature_table_length_mismatch", "values, subjects and labels differ in length")
        if self.row_ids and len(self.row_ids) != values.shape[0]:
            raise FeatureInputError("feature_table_length_mismatch", "row_ids differ in length")
        if not np.isfinite(values).all():
            raise FeatureInputError("feature_not_finite", "feature table contains non-finite values")
        object.__setattr__(self, "values", values)
        object.__setattr__(self, "subjects", tuple(str(item) for item in self.subjects))
        object.__setattr__(self, "labels", tuple(str(item) for item in self.labels))
        object.__setattr__(self, "row_ids", tuple(str(item) for item in self.row_ids))

    def __len__(self) -> int:
        return int(self.values.shape[0])


@dataclass(frozen=True)
class ClassifierModel:
    """A fitted classifier plus the exact feature contract it requires.

    ``classes`` is the column order of ``estimator.predict_proba``.  Consumers
    must never assume that the canonical five-class order is the probability
    column order; label-to-value association is checked against ``classes``.
    """

    model_id: str
    model_version: str
    spec: FeatureSpec
    classes: tuple[str, ...]
    estimator: Any = field(repr=False, compare=False)
    applicable_path: str = "unspecified"
    runtime: str = "python_reference"
    training_metadata: Mapping[str, Any] = field(default_factory=dict)
    weights_sha256: str | None = None

    def __post_init__(self) -> None:
        if len(self.spec.names) != len(self.spec.units) or len(set(self.spec.names)) != len(self.spec.names):
            raise ValueError("invalid FeatureSpec names/units")
        classes = tuple(str(item) for item in self.classes)
        if len(classes) != len(CLASSES) or set(classes) != set(CLASSES) or len(set(classes)) != len(classes):
            raise ValueError(f"model classes must be a permutation of {CLASSES!r}, got {classes!r}")
        if not hasattr(self.estimator, "predict_proba"):
            raise TypeError("classifier estimator must expose predict_proba")
        estimator_classes = getattr(self.estimator, "classes_", None)
        if estimator_classes is not None:
            actual = tuple(str(item) for item in estimator_classes)
            if actual != classes:
                raise ModelCompatibilityError(
                    (CompatibilityIssue("classes", classes, actual, "estimator_classes_mismatch"),),
                    message="model classes do not equal estimator.classes_ column order",
                )
        object.__setattr__(self, "classes", classes)
        object.__setattr__(self, "training_metadata", dict(self.training_metadata))

    def predict_proba(self, features: FeatureVector) -> dict[str, float]:
        """Return label-keyed probabilities in this model's column order.

        A plain row/list is not accepted: feature order and provenance must be
        carried by :class:`FeatureVector`.  Contract mismatches raise
        :class:`ModelCompatibilityError`; malformed probability output raises
        :class:`FeatureInputError`.
        """

        if not isinstance(features, FeatureVector):
            raise FeatureInputError("feature_vector_required", "pass a FeatureVector, not an unlabeled array")
        issues = compatibility_issues(self, features)
        if issues:
            raise ModelCompatibilityError(issues)
        matrix = np.asarray(
            self.estimator.predict_proba(features.as_array().reshape(1, -1)),
            dtype=np.float64,
        )
        if matrix.shape != (1, len(self.classes)):
            raise FeatureInputError(
                "model_output_shape_mismatch",
                f"expected probabilities (1, {len(self.classes)}), got {matrix.shape}",
            )
        row = matrix[0]
        if not np.isfinite(row).all() or (row < 0).any() or (row > 1).any():
            raise FeatureInputError("invalid_model_probabilities", "probabilities must be finite and in [0,1]")
        if abs(float(row.sum()) - 1.0) > 1e-6:
            raise FeatureInputError("probabilities_do_not_sum_to_one", f"probability sum is {float(row.sum())}")
        # Preserve the model's class-column order: no canonical-order guess.
        return {label: float(row[index]) for index, label in enumerate(self.classes)}


_COMPATIBILITY_FIELDS: tuple[str, ...] = (
    "mdf_profile",
    "feature_scope",
    "feature_id",
    "feature_version",
    "algorithm_version",
    "branch",
    "sampling_rate_hz",
    "window_type",
    "window_samples",
    "overlap_samples",
    "band_hz",
)


def _normalise_comparable(value: Any) -> Any:
    if isinstance(value, tuple):
        return list(value)
    return value


def compatibility_issues(model: ClassifierModel, features: FeatureVector) -> tuple[CompatibilityIssue, ...]:
    """List every exact feature-contract mismatch (never attempts repair)."""

    issues: list[CompatibilityIssue] = []
    expected_spec = model.spec
    actual_spec = features.spec
    for field_name in _COMPATIBILITY_FIELDS:
        expected = _normalise_comparable(getattr(expected_spec, field_name))
        actual = _normalise_comparable(getattr(actual_spec, field_name))
        if expected != actual:
            issues.append(CompatibilityIssue(field_name, expected, actual, "feature_contract_mismatch"))
    if actual_spec.names != expected_spec.names:
        missing = [name for name in expected_spec.names if name not in actual_spec.names]
        extra = [name for name in actual_spec.names if name not in expected_spec.names]
        if missing or extra or len(actual_spec.names) != len(expected_spec.names):
            if missing:
                issues.append(CompatibilityIssue("names.missing", missing, actual_spec.names, "feature_missing"))
            if extra:
                issues.append(CompatibilityIssue("names.extra", expected_spec.names, extra, "feature_extra"))
            if not missing and not extra:
                issues.append(
                    CompatibilityIssue("names.order", list(expected_spec.names), list(actual_spec.names), "feature_order_mismatch")
                )
        else:
            issues.append(
                CompatibilityIssue("names.order", list(expected_spec.names), list(actual_spec.names), "feature_order_mismatch")
            )
    if actual_spec.units != expected_spec.units:
        issues.append(CompatibilityIssue("units", expected_spec.units, actual_spec.units, "feature_units_mismatch"))
    return tuple(issues)


def ensure_compatible(model: ClassifierModel, features: FeatureVector) -> None:
    issues = compatibility_issues(model, features)
    if issues:
        raise ModelCompatibilityError(issues)


@dataclass(frozen=True)
class ClassificationResult:
    """Pure classification verdict for A11 and callers that need diagnostics.

    ``path`` records the selected/attempted route.  A non-``None`` ``reason``
    with ``status='unavailable'`` means the path was refused; ``predicted_class``
    is then ``None`` and must not be replaced by a guessed class.
    """

    status: str
    predicted_class: str | None
    probabilities: Mapping[str, float] = field(default_factory=dict)
    path: str | None = None
    conflict_flags: tuple[str, ...] = ()
    reason: str | None = None
    confidence: float | None = None
    class_order: tuple[str, ...] = ()
    feature_version: str | None = None
    model_id: str | None = None
    model_version: str | None = None
    review: Mapping[str, Any] | None = None
    # Batch-5 provenance: the class before any optional A06 review evidence,
    # and whether A10 actually changed the class because of that review.
    # With the frozen A06 evidence (negative gain), these always equal
    # predicted_class / False respectively.
    primary_predicted_class: str | None = None
    review_applied: bool = False
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status not in {"available", "unavailable"}:
            raise ValueError("status must be 'available' or 'unavailable'")
        if self.status == "available" and self.predicted_class is None:
            raise ValueError("available result requires predicted_class")
        if self.status == "unavailable" and self.predicted_class is not None:
            raise ValueError("unavailable result must not carry predicted_class")
        if self.status == "available" and self.primary_predicted_class is None:
            object.__setattr__(self, "primary_predicted_class", self.predicted_class)
        if self.status == "unavailable":
            object.__setattr__(self, "primary_predicted_class", None)
            object.__setattr__(self, "review_applied", False)
        object.__setattr__(self, "probabilities", dict(self.probabilities))
        object.__setattr__(self, "conflict_flags", tuple(self.conflict_flags))
        object.__setattr__(self, "class_order", tuple(self.class_order))
        object.__setattr__(self, "diagnostics", dict(self.diagnostics))

    @property
    def rejected(self) -> bool:
        return self.status == "unavailable"

    @property
    def conflict(self) -> bool:
        return bool(self.conflict_flags)

    @property
    def category(self) -> str | None:
        """Alias used in prose for the predicted action class."""

        return self.predicted_class

    def for_a11(self) -> dict[str, Any]:
        """Plain, JSON-safe handoff payload for A11.

        A11 must consume only ``predicted_class`` as its optional class prior
        and must preserve ``None`` / ``status='unavailable'``; it must not open
        historical files or use file-path labels.  ``conflict_flags`` never
        changes a phase result by itself.
        """

        return {
            "predicted_class": self.predicted_class,
            "confidence": self.confidence,
            "status": self.status,
            "path": self.path,
            "conflict": self.conflict,
            "conflict_flags": list(self.conflict_flags),
            "reason": self.reason,
            "class_order": list(self.class_order),
            "feature_version": self.feature_version,
            "model_version": self.model_version,
            "primary_predicted_class": self.primary_predicted_class,
            "review_applied": self.review_applied,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "predicted_class": self.predicted_class,
            "probabilities": {key: float(value) for key, value in self.probabilities.items()},
            "path": self.path,
            "conflict_flags": list(self.conflict_flags),
            "conflict": self.conflict,
            "rejected": self.rejected,
            "reason": self.reason,
            "confidence": self.confidence,
            "class_order": list(self.class_order),
            "feature_version": self.feature_version,
            "model_id": self.model_id,
            "model_version": self.model_version,
            "review": _jsonable(self.review),
            "primary_predicted_class": self.primary_predicted_class,
            "review_applied": self.review_applied,
            "diagnostics": _jsonable(self.diagnostics),
        }


@dataclass(frozen=True)
class SignalAvailability:
    """Explicit capability evidence for one classification request.

    Defaults are conservative: magnetometer validity, FLEX calibration and A07
    readiness are not assumed.  ``classify_rep`` also accepts a mapping with
    these field names.
    """

    imu_available: bool = True
    mag_valid: bool = False
    emg_available: bool = True
    flex_available: bool = True
    flex_calibrated: bool = False
    emg_artifact: bool = False
    a07_whole_session_ready: bool = False

    def to_dict(self) -> dict[str, bool]:
        return {
            "imu_available": bool(self.imu_available),
            "mag_valid": bool(self.mag_valid),
            "emg_available": bool(self.emg_available),
            "flex_available": bool(self.flex_available),
            "flex_calibrated": bool(self.flex_calibrated),
            "emg_artifact": bool(self.emg_artifact),
            "a07_whole_session_ready": bool(self.a07_whole_session_ready),
        }


__all__ = [
    "ClassifierModel",
    "ClassificationResult",
    "FeatureTable",
    "FeatureVector",
    "SignalAvailability",
    "compatibility_issues",
    "ensure_compatible",
]
