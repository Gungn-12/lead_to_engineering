"""Synthetic A10 fixtures; no historical labels are used by these fakes."""

from __future__ import annotations

from typing import Any, Iterable

import numpy as np

from smartmuscle.classification import (
    CLASSES,
    ClassifierModel,
    get_feature_spec,
)


class FixedProbabilityEstimator:
    """Small stand-in estimator with explicitly declared probability column order."""

    def __init__(self, classes: tuple[str, ...], probabilities: Iterable[float]):
        self.classes_ = np.asarray(tuple(classes), dtype=object)
        self._probabilities = np.asarray(tuple(probabilities), dtype=float)
        self.seen_shapes: list[tuple[int, ...]] = []

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        X = np.asarray(X, dtype=float)
        self.seen_shapes.append(tuple(X.shape))
        return np.tile(self._probabilities, (len(X), 1))


def probabilities_for(chosen: str, classes: tuple[str, ...] = CLASSES, high: float = 0.8) -> tuple[float, ...]:
    """Put ``high`` on the chosen label, in the supplied class-column order."""

    rest = (1.0 - high) / (len(classes) - 1)
    return tuple(high if cls == chosen else rest for cls in classes)


def make_model(
    profile: str,
    *,
    chosen: str = "curl",
    classes: tuple[str, ...] = CLASSES,
    model_id: str | None = None,
    probabilities: Iterable[float] | None = None,
) -> ClassifierModel:
    probs = tuple(probabilities) if probabilities is not None else probabilities_for(chosen, classes)
    estimator = FixedProbabilityEstimator(classes, probs)
    return ClassifierModel(
        model_id=model_id or f"fake-{profile.lower()}-{chosen}",
        model_version="1.0.0",
        spec=get_feature_spec(profile),
        classes=classes,
        estimator=estimator,
        applicable_path="unit_test_fixture",
    )


def synthetic_signals(*, imu_axes: int = 9, n_imu: int = 800, n_flex: int = 400) -> dict[str, Any]:
    """Zero-origin native-grid signals covering 8 s.

    IMU: 100 Hz; EMG: 500 Hz (10 samples per 20 ms box); FLEX: 50 Hz.  Values
    are deterministic synthetic numbers and carry no activity label.
    """

    rng = np.random.default_rng(20261130)
    imu = rng.normal(size=(n_imu, imu_axes)).astype(float)
    imu[:, :3] += np.array([1.0, -2.0, 9.8])[:imu_axes]
    # EMG RMS per 20 ms box is a smooth positive sequence; alternating sign
    # makes the raw signed waveform and exercises squared-mean RMS.
    rms = np.linspace(10.0, 40.0, n_flex)
    emg = np.repeat(np.sqrt(rms), 10) * np.tile(np.array([1.0, -1.0]), len(rms) * 5)
    phase = np.clip((np.arange(n_flex) - 250.0) / max(n_flex - 251.0, 1.0), 0.0, 1.0)
    # Flat first 250-sample resting baseline, then a rise-and-release hump.  The
    # loading/release diagnostics have a peak away from both window edges.
    flex = 1000.0 + 500.0 * np.sin(np.pi * phase) + 10.0 * phase * np.sin(np.arange(n_flex) / 15.0)
    return {
        "imu": imu,
        "emg": emg,
        "flex": flex,
        "historical_given_stats": {
            "rms_uv": 42.0,
            "mdf_hz": 112.5,
            "mdf_profile": "history_bin256",
            "feature_scope": "rep",
        },
    }


def given_rep() -> dict[str, float]:
    return {"start_ms": 5000.0, "end_ms": 5400.0}


def a07_mapping(
    *,
    values: Iterable[float] | None = None,
    profile: str = "EMG_FLEX_WS",
    **overrides: Any,
) -> dict[str, Any]:
    spec = get_feature_spec(profile)
    mapping = spec.card_dict()
    mapping["profile"] = profile
    mapping["values"] = list(values) if values is not None else [0.1] * len(spec.names)
    mapping["diagnostics"] = {"source": "synthetic_a07_injection_unit_fixture"}
    mapping.update(overrides)
    return mapping

