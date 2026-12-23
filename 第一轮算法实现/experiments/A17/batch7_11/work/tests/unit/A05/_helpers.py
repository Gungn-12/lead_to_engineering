"""Small synthetic fixtures shared by A05's unit tests."""
from __future__ import annotations

import numpy as np

from smartmuscle.emg_quality import (
    CONFIG_SHA256,
    FEATURE_NAMES_9,
    FEATURE_UNITS_9,
    FEATURE_VERSION,
    MODEL_VERSION,
    QualityModel,
)


class FixedProbabilityEstimator:
    """A minimal sklearn-like test double; not a trained or production model."""

    def __init__(self, probability: float):
        self.probability = float(probability)
        self.seen_shapes: list[tuple[int, int]] = []

    def predict_proba(self, x):
        a = np.asarray(x, dtype=float)
        self.seen_shapes.append(tuple(a.shape))
        p = self.probability
        return np.tile(np.asarray([[1.0 - p, p]], dtype=float), (len(a), 1))


def fixed_model(
    probability: float,
    *,
    feature_set: int = 6,
    boundary_source: str = "given",
    threshold: float = 0.5,
    model_id: str | None = None,
    status: str = "ready",
) -> QualityModel:
    estimator = FixedProbabilityEstimator(probability) if status == "ready" else None
    return QualityModel(
        model_id=model_id or f"test-fixed-d{feature_set}",
        model_version=MODEL_VERSION,
        feature_set=feature_set,
        feature_names=FEATURE_NAMES_9[:feature_set],
        feature_units=FEATURE_UNITS_9[:feature_set],
        threshold=threshold,
        random_seed=20261219,
        boundary_source=boundary_source,
        status=status,
        reason=None if status == "ready" else "test_unavailable_model",
        estimator=estimator,
        training_id="synthetic-test-not-for-training",
        training_positive_count=1,
        training_negative_count=1,
        training_rows=2,
        feature_version=FEATURE_VERSION,
        config_sha256=CONFIG_SHA256,
    )


def synthetic_fold(*, n_per_class: int = 24, fs_missing: tuple[int, ...] = (), no_positive: bool = False, no_negative: bool = False):
    """Return a mapping fold with finite 9D features and both classes."""

    rng = np.random.default_rng(12345)
    rows: list[list[float]] = []
    labels: list[int] = []
    for label in ([1] if not no_positive else []) + ([0] if not no_negative else []):
        for _ in range(n_per_class):
            row = [
                float(rng.uniform(20, 50) + label * 10),
                float(rng.uniform(20, 50) + label * 10),
                float(rng.uniform(1.2, 3.5)),
                float(rng.uniform(0.00, 0.2) + label * 0.5),
                float(rng.uniform(0.00, 0.1) + label * 0.2),
                float(rng.uniform(0.0, 0.1) + label * 0.3),
                float(rng.uniform(0.05, 0.3) + label),
                float(rng.uniform(1000, 9000) + label * 5000),
                float(rng.uniform(5000, 50000) + label * 20000),
            ]
            for index in fs_missing:
                row[index] = None
            rows.append(row)
            labels.append(label)
    ids = [f"row-{i:04d}" for i in range(len(rows))]
    return {
        "fold_id": "synthetic-fold",
        "features": rows,
        "labels": labels,
        "train_row_ids": ids,
        "held_out_row_ids": ["heldout-1"],
        "boundary_source": "given",
        "training_id": "synthetic-train",
    }


def raw_without_flex(*, emg: np.ndarray | None = None) -> dict:
    """Valid 9D-able EMG/accel but FLEX absent (do not zero-fill)."""

    if emg is None:
        t = np.arange(120, dtype=float) * 2.0
        emg = 50.0 * np.sin(2.0 * np.pi * 10.0 * t / 1000.0) + 5.0
    # 21 accel rows cover t=0..200 ms; the 20 rows at [t-100,t+100) are kept.
    accel = np.zeros((21, 3), dtype=float)
    accel[:, 0] = np.arange(21, dtype=float) * 0.25
    return {"emg": np.asarray(emg, dtype=float), "accel": accel}


def all_finite_json_tree(value) -> bool:
    import json
    json.dumps(value, allow_nan=False)
    return True
