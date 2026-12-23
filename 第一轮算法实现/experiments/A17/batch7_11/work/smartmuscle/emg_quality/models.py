"""Versioned given-segment quality model fitting and persistence."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import hashlib
import json
import math
import platform
import re

import numpy as np

from .constants import (
    BASELINE_PARAMS,
    FEATURE_NAMES_9,
    FEATURE_UNITS_9,
    FEATURE_VERSION,
    MODEL_VERSION,
)
from .features import FeatureVector


def _sha256_json(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


CONFIG_SHA256 = _sha256_json(BASELINE_PARAMS)


@dataclass(frozen=True)
class TrainingFold:
    """In-memory training fold passed to ``fit_quality``.

    ``features`` is an N-by-9 array in the frozen historical column order;
    columns beyond the requested prefix are allowed to be None for the smaller
    models.  ``labels`` is the saved reference artifact flag (1 positive).
    The row ids are audit metadata; no subject or path is required by the
    estimator itself.
    """

    fold_id: str
    features: Sequence[Sequence[float | None]]
    labels: Sequence[int | bool]
    train_row_ids: Sequence[str] = ()
    boundary_source: str = "given"
    held_out_row_ids: Sequence[str] = ()
    prediction_row_ids: Sequence[str] = ()
    data_version: str = "A03/loso_splits_v1"
    training_id: str | None = None


@dataclass(frozen=True)
class QualityModel:
    """A fitted Random Forest plus the provenance needed for a safe refusal."""

    model_id: str
    model_version: str
    feature_set: int
    feature_names: tuple[str, ...]
    feature_units: tuple[str, ...]
    threshold: float
    random_seed: int
    boundary_source: str
    status: str
    reason: str | None
    estimator: Any = field(default=None, repr=False, compare=False)
    training_id: str | None = None
    training_positive_count: int = 0
    training_negative_count: int = 0
    training_rows: int = 0
    held_out_row_ids: tuple[str, ...] = ()
    feature_version: str = FEATURE_VERSION
    config_sha256: str = CONFIG_SHA256
    data_version: str = "A03/loso_splits_v1"
    n_jobs: int = 1

    @property
    def ready(self) -> bool:
        return self.status == "ready" and self.estimator is not None

    def applicable_path(self) -> dict[str, object]:
        if self.boundary_source == "given":
            return {
                "name": "offline_given_segment_research_only",
                "allowed": "explicitly given/reference-bounded offline research and T2/T4 review",
                "streaming_eligible": False,
                "auto_segment_eligible_without_refit": False,
                "note": "Uses whole-segment demeaning and a global peak window; must never be used as a T1 causal model or on A09 auto boundaries without the fourth-batch recheck.",
            }
        return {
            "name": "a09_auto_segment_historical_backtest_only",
            "allowed": "fourth-batch offline A05 recheck on A09 saved-prediction automatic segments with separately fitted auto models",
            "streaming_eligible": False,
            "auto_segment_eligible_without_refit": True,
            "historical_saved_prediction_boundaries_only": True,
            "production_deployed": False,
            "note": "Eligible only for the separately fitted a09_auto boundary family that passed the fourth-batch recheck; not a T1/streaming or independent-device claim.",
        }

    def predict_probability(self, selected_features: Sequence[float] | FeatureVector) -> float | None:
        """Return P(contact artifact) in [0,1], or None on a refusal."""

        if not self.ready:
            return None
        if isinstance(selected_features, FeatureVector):
            row = selected_features.selected(self.feature_set)
        else:
            row = tuple(float(v) for v in selected_features)
            if len(row) < self.feature_set:
                return None
        if row is None or len(row) < self.feature_set:
            return None
        if not all(math.isfinite(v) for v in row[: self.feature_set]):
            return None
        try:
            p = float(self.estimator.predict_proba(np.asarray([row[: self.feature_set]], dtype=float))[0, 1])
        except (ValueError, IndexError, AttributeError):
            return None
        return p if math.isfinite(p) and 0.0 <= p <= 1.0 else None

    def metadata(self) -> dict[str, Any]:
        """JSON-safe model card (no estimator bytes)."""

        return {
            "schema_version": "a05.quality_model_card.v1",
            "module_version": "A05-B3-R1",
            "contract_version": "1.0.0",
            "model_id": self.model_id,
            "model_version": self.model_version,
            "model_kind": "quality_model",
            "feature_set": self.feature_set,
            "feature_id": "a05_given_segment_artifact",
            "feature_version": self.feature_version,
            "feature_scope": "rep",
            "feature_columns": list(self.feature_names),
            "feature_units": list(self.feature_units),
            "threshold": self.threshold,
            "threshold_source": "task-frozen fixed 0.5; not tuned on test folds",
            "random_seed": self.random_seed,
            "boundary_source": self.boundary_source,
            "applicable_path": self.applicable_path(),
            "status": self.status,
            "reason": self.reason,
            "training_id": self.training_id,
            "training_rows": self.training_rows,
            "training_positive_count": self.training_positive_count,
            "training_negative_count": self.training_negative_count,
            "held_out_row_ids": list(self.held_out_row_ids),
            "data_version": self.data_version,
            "config_sha256": self.config_sha256,
            "estimator": {
                "class": "sklearn.ensemble.RandomForestClassifier",
                "parameters": {
                    "n_estimators": int(BASELINE_PARAMS["n_estimators"]),
                    "min_samples_leaf": int(BASELINE_PARAMS["min_samples_leaf"]),
                    "class_weight": BASELINE_PARAMS["class_weight"],
                    "random_state": int(BASELINE_PARAMS["random_state"]),
                    "n_jobs": self.n_jobs,
                },
                "fitted": self.ready,
            },
            "dependencies": _dependency_versions(),
        }


def _dependency_versions() -> dict[str, str]:
    versions: dict[str, str] = {"python": platform.python_version()}
    try:
        import importlib.metadata as md

        for name in ("numpy", "scipy", "scikit-learn", "joblib", "jsonschema", "pytest"):
            try:
                versions[name] = md.version(name)
            except md.PackageNotFoundError:
                versions[name] = "absent"
    except Exception:  # pragma: no cover - only metadata reporting
        pass
    return versions


def _get_field(fold: Any, *names: str, default: Any = None) -> Any:
    if isinstance(fold, Mapping):
        for name in names:
            if name in fold:
                return fold[name]
        return default
    for name in names:
        if hasattr(fold, name):
            return getattr(fold, name)
    return default


def _safe_identifier(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.:-]+", "-", str(text)).strip("-") or "fold"


def _unavailable_model(
    *,
    feature_set: int,
    boundary_source: str,
    fold_id: str,
    reason: str,
    training_id: str | None,
    n_rows: int,
    positives: int,
    negatives: int,
    held_out: tuple[str, ...],
    data_version: str,
) -> QualityModel:
    return QualityModel(
        model_id=f"A05-{_safe_identifier(boundary_source)}-{_safe_identifier(fold_id)}-d{feature_set:02d}-{MODEL_VERSION}",
        model_version=MODEL_VERSION,
        feature_set=feature_set,
        feature_names=FEATURE_NAMES_9[:feature_set],
        feature_units=FEATURE_UNITS_9[:feature_set],
        threshold=float(BASELINE_PARAMS["threshold"]),
        random_seed=int(BASELINE_PARAMS["random_state"]),
        boundary_source=boundary_source,
        status="unavailable",
        reason=reason,
        estimator=None,
        training_id=training_id,
        training_positive_count=positives,
        training_negative_count=negatives,
        training_rows=n_rows,
        held_out_row_ids=held_out,
        data_version=data_version,
    )


def fit_quality(fold: TrainingFold | Mapping[str, Any], feature_set: int) -> QualityModel:
    """Fit one 80-tree, seed-20261219 given-segment quality model.

    Parameters
    ----------
    fold:
        ``TrainingFold`` or mapping with ``fold_id``, ``features`` (N×9,
        nullable), ``labels`` (0/1 saved artifact flags), optional boundaries
        and audit ids.  The passed rows are *training rows only*; the caller,
        not this fitter, owns the leave-one-subject-out exclusion.
    feature_set:
        One of 2, 6 or 9.  The selected columns are the exact frozen prefix.

    Returns
    -------
    QualityModel
        ``status='ready'`` with an estimator, or ``status='unavailable'`` with
        a reason.  A training fold without either class is refused explicitly
        instead of forcing a meaningless probability.
    """

    try:
        fs = int(feature_set)
    except (TypeError, ValueError) as exc:
        raise ValueError("feature_set must be 2, 6 or 9") from exc
    if fs not in (2, 6, 9):
        raise ValueError("feature_set must be 2, 6 or 9")

    if not isinstance(fold, Mapping) and not isinstance(fold, TrainingFold):
        raise TypeError("fold must be TrainingFold or a mapping")
    fold_id = str(_get_field(fold, "fold_id", default="fold-unknown"))
    boundary_source = str(_get_field(fold, "boundary_source", default="given"))
    if boundary_source not in {"given", "a09_auto"}:
        raise ValueError("boundary_source must be 'given' or 'a09_auto'")
    raw_features = _get_field(fold, "features", "train_features", default=())
    raw_labels = _get_field(fold, "labels", "train_labels", default=())
    labels_list = list(raw_labels)
    try:
        X = np.asarray([list(row) for row in raw_features], dtype=float)
    except (TypeError, ValueError):
        X = np.empty((0, 0), dtype=float)
    y = np.asarray(labels_list)
    if X.ndim != 2 or X.shape[1] != 9:
        raise ValueError(f"fold features must have shape (N, 9), got {X.shape}")
    if y.ndim != 1 or len(y) != X.shape[0]:
        raise ValueError("fold labels must be a one-dimensional vector matching features")
    if not all(v in (0, 1, False, True) for v in labels_list):
        raise ValueError("fold labels must contain only 0/1 (bool is accepted)")
    y = y.astype(np.int64)
    n = int(X.shape[0])
    positives = int(y.sum()) if n else 0
    negatives = n - positives
    held = tuple(str(v) for v in _get_field(fold, "held_out_row_ids", default=()))
    training_id = _get_field(fold, "training_id", default=None)
    data_version = str(_get_field(fold, "data_version", default="A03/loso_splits_v1"))

    if n == 0:
        return _unavailable_model(feature_set=fs, boundary_source=boundary_source, fold_id=fold_id,
                                  reason="empty_training_fold", training_id=training_id, n_rows=0,
                                  positives=0, negatives=0, held_out=held, data_version=data_version)
    if positives == 0:
        return _unavailable_model(feature_set=fs, boundary_source=boundary_source, fold_id=fold_id,
                                  reason="no_positive_class_in_training_fold", training_id=training_id,
                                  n_rows=n, positives=0, negatives=negatives, held_out=held, data_version=data_version)
    if negatives == 0:
        return _unavailable_model(feature_set=fs, boundary_source=boundary_source, fold_id=fold_id,
                                  reason="no_negative_class_in_training_fold", training_id=training_id,
                                  n_rows=n, positives=positives, negatives=0, held_out=held, data_version=data_version)
    selected = X[:, :fs]
    if not np.isfinite(selected).all():
        return _unavailable_model(feature_set=fs, boundary_source=boundary_source, fold_id=fold_id,
                                  reason="missing_or_nonfinite_training_features", training_id=training_id,
                                  n_rows=n, positives=positives, negatives=negatives, held_out=held,
                                  data_version=data_version)

    from sklearn.ensemble import RandomForestClassifier

    estimator = RandomForestClassifier(
        n_estimators=int(BASELINE_PARAMS["n_estimators"]),
        min_samples_leaf=int(BASELINE_PARAMS["min_samples_leaf"]),
        class_weight=str(BASELINE_PARAMS["class_weight"]),
        random_state=int(BASELINE_PARAMS["random_state"]),
        n_jobs=1,
    )
    estimator.fit(selected, y)
    if training_id is None:
        training_id = f"A05-{boundary_source}-{fold_id}-d{fs:02d}-{MODEL_VERSION}"
    return QualityModel(
        model_id=f"A05-{_safe_identifier(boundary_source)}-{_safe_identifier(fold_id)}-d{fs:02d}-{MODEL_VERSION}",
        model_version=MODEL_VERSION,
        feature_set=fs,
        feature_names=FEATURE_NAMES_9[:fs],
        feature_units=FEATURE_UNITS_9[:fs],
        threshold=float(BASELINE_PARAMS["threshold"]),
        random_seed=int(BASELINE_PARAMS["random_state"]),
        boundary_source=boundary_source,
        status="ready",
        reason=None,
        estimator=estimator,
        training_id=str(training_id),
        training_positive_count=positives,
        training_negative_count=negatives,
        training_rows=n,
        held_out_row_ids=held,
        data_version=data_version,
    )


def _card_from_model(model: QualityModel) -> dict[str, Any]:
    return model.metadata()


def save_quality_model(model: QualityModel, directory: str | Path) -> tuple[Path, Path]:
    """Persist one model under an explicit directory; return (model, card)."""

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    model_path = directory / "model.joblib"
    card_path = directory / "model_card.json"
    if model.ready:
        import joblib

        joblib.dump(model.estimator, model_path, compress=3)
    else:
        if model_path.exists():
            model_path.unlink()
    card_path.write_text(json.dumps(_card_from_model(model), ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    return model_path, card_path


def load_quality_model(
    directory: str | Path,
    *,
    model_filename: str = "model.joblib",
    card_filename: str = "model_card.json",
) -> QualityModel:
    """Load a local trusted A05 model directory.

    Given-segment models use the default ``model.joblib``/``model_card.json``.
    The fourth-batch automatic-boundary artifacts deliberately use
    ``model.bin``/``auto_model_card.json`` inside ``models/A05/auto_segment``
    so the earlier A18 batch-3 inventory of given-segment ``*.joblib`` files
    remains a truthful historical count.  Both names refer to the same trusted
    joblib estimator and the same model-card schema.
    """

    directory = Path(directory)
    card = json.loads((directory / card_filename).read_text(encoding="utf-8"))
    if card.get("schema_version") != "a05.quality_model_card.v1":
        raise ValueError("not an A05 quality_model_card.v1 artifact")
    fs = int(card["feature_set"])
    if tuple(card.get("feature_columns", ())) != FEATURE_NAMES_9[:fs]:
        raise ValueError("model card feature column order does not match A05 frozen order")
    if tuple(card.get("feature_units", ())) != FEATURE_UNITS_9[:fs]:
        raise ValueError("model card feature units do not match A05 frozen units")
    estimator = None
    if card.get("status") == "ready":
        import joblib

        estimator = joblib.load(directory / model_filename)
    return QualityModel(
        model_id=str(card["model_id"]),
        model_version=str(card["model_version"]),
        feature_set=fs,
        feature_names=tuple(card["feature_columns"]),
        feature_units=tuple(card["feature_units"]),
        threshold=float(card["threshold"]),
        random_seed=int(card["random_seed"]),
        boundary_source=str(card["boundary_source"]),
        status=str(card["status"]),
        reason=card.get("reason"),
        estimator=estimator,
        training_id=card.get("training_id"),
        training_positive_count=int(card.get("training_positive_count", 0)),
        training_negative_count=int(card.get("training_negative_count", 0)),
        training_rows=int(card.get("training_rows", 0)),
        held_out_row_ids=tuple(card.get("held_out_row_ids", ())),
        feature_version=str(card.get("feature_version", FEATURE_VERSION)),
        config_sha256=str(card.get("config_sha256", CONFIG_SHA256)),
        data_version=str(card.get("data_version", "A03/loso_splits_v1")),
    )


__all__ = [
    "CONFIG_SHA256",
    "QualityModel",
    "TrainingFold",
    "fit_quality",
    "load_quality_model",
    "save_quality_model",
]
