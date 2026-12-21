"""Stateless A10 routing and the published A11 predicted-class interface.

Routing is evidence-gated, not a label lookup:

* nine axes + valid magnetometer + BP model -> ``imu9_bp`` (43 dims);
* otherwise six-axis/SP model -> ``imu6_sp`` (37 dims);
* no IMU -> A07 whole-session feature provider + future whole-session EMG+FLEX
  model -> ``emg_flex_whole_session``; absent either is an explicit refusal;
* the historical given-segment L/LR baseline is never selected by
  :func:`classify_rep` and is only reachable through its explicitly named
  offline entry :func:`classify_historical_given`.

There is no mutable state, reset hook or dedupe cache in this module.  A00 /
A09 / A11 own repeated-message handling, session switching and revision
bookkeeping.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence

import numpy as np

from .errors import FeatureInputError, ModelCompatibilityError
from .features import extract_features, has_signal, imu_column_count
from .specs import CLASSES, FeatureSpec
from .types import ClassificationResult, ClassifierModel, FeatureVector, SignalAvailability

PATH_IMU9 = "imu9_bp"
PATH_IMU6 = "imu6_sp"
PATH_WHOLESESSION = "emg_flex_whole_session"
PATH_GIVEN_HISTORICAL = "emg_flex_given_historical"

_MODEL_KEYS = ("B", "BP", "SP", "EMG_FLEX_WS")


def _availability_get(availability: Any, key: str) -> Any:
    if availability is None:
        return None
    if isinstance(availability, Mapping):
        return availability.get(key)
    return getattr(availability, key, None)


def _coerce_bool(value: Any, key: str) -> bool | None:
    if value is None:
        return None
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)) and int(value) in (0, 1):
        return bool(value)
    raise FeatureInputError("invalid_availability", f"availability.{key} must be boolean/None, got {value!r}")


def _normalise_availability(availability: Any, signals: Any) -> tuple[dict[str, bool], list[str]]:
    """Read capability gates. Missing gates are conservative; IMU presence may be inferred."""

    if availability is not None and not isinstance(availability, (Mapping, SignalAvailability)):
        # Also accept a plain object with the documented attributes.
        if not any(
            hasattr(availability, name)
            for name in (
                "imu_available",
                "mag_valid",
                "emg_available",
                "flex_available",
                "flex_calibrated",
                "emg_artifact",
            )
        ):
            raise FeatureInputError("invalid_availability", "availability must be a mapping or SignalAvailability-like object")

    def read(key: str) -> bool | None:
        return _coerce_bool(_availability_get(availability, key), key)

    imu_key = read("imu_available")
    flags: list[str] = []
    imu_available = bool(has_signal(signals, "imu")) if imu_key is None else imu_key
    if imu_key is not None and imu_key and not has_signal(signals, "imu"):
        flags.append("availability_signal_conflict")
    values = {
        "imu_available": imu_available,
        "mag_valid": bool(read("mag_valid")) if read("mag_valid") is not None else False,
        "emg_available": (bool(has_signal(signals, "emg")) if read("emg_available") is None else bool(read("emg_available"))),
        "flex_available": (bool(has_signal(signals, "flex")) if read("flex_available") is None else bool(read("flex_available"))),
        # Calibration and absence of an EMG artifact are explicit evidence,
        # never inferred merely from a channel being present.
        "flex_calibrated": bool(read("flex_calibrated")) if read("flex_calibrated") is not None else False,
        "emg_artifact": bool(read("emg_artifact")) if read("emg_artifact") is not None else False,
        "a07_whole_session_ready": bool(read("a07_whole_session_ready")) if read("a07_whole_session_ready") is not None else False,
    }
    return values, flags


def _lookup_model(models: Any, key: str) -> tuple[ClassifierModel | None, str | None]:
    """Return (model, error_reason). A wrong container never silently falls back."""

    if models is None:
        return None, None
    if isinstance(models, ClassifierModel):
        if models.spec.profile == key:
            return models, None
        return None, None
    if isinstance(models, Mapping):
        if key not in models or models.get(key) is None:
            return None, None
        candidate = models.get(key)
        if not isinstance(candidate, ClassifierModel):
            return None, f"model_registry_invalid:{key}"
        return candidate, None
    return None, "model_registry_invalid"


def _unavailable(
    path: str | None,
    reason: str,
    *,
    flags: Sequence[str] = (),
    review: Mapping[str, Any] | None = None,
    diagnostics: Mapping[str, Any] | None = None,
) -> ClassificationResult:
    return ClassificationResult(
        status="unavailable",
        predicted_class=None,
        probabilities={},
        path=path,
        conflict_flags=tuple(flags),
        reason=reason,
        review=review,
        diagnostics=dict(diagnostics or {}),
    )


def _review_field(review: Any, key: str, default: Any = None) -> Any:
    if isinstance(review, Mapping):
        return review.get(key, default)
    return getattr(review, key, default)


def _review_bool(review: Any, key: str) -> bool | None:
    value = _review_field(review, key)
    return value if isinstance(value, (bool, np.bool_)) else None


def _review_info(review: Any) -> tuple[dict[str, Any] | None, str | None]:
    """Normalise A06 PoseReview evidence; never apply its recommendation.

    Batch 5 reads the fields A06 added for integration (``class_conflict``,
    ``pose_class``, ``override_enabled`` and the gate report) in addition to
    the batch-4 advisory ``recommended_class`` shape.  A06's actual historical
    gain report is negative (0/20 folds positive), and independent acceptance
    has not occurred, so A10 records the evidence and keeps the primary class
    regardless of a caller-supplied override-enabled claim; ``applied`` stays
    False.  This is also the contract A06's existing A10 integration test
    expects.
    """

    if review is None:
        return None, None
    label = _review_field(review, "recommended_class")
    if label is None:
        label = _review_field(review, "reviewed_class")
    if label is None:
        label = _review_field(review, "predicted_class")
    if label is None:
        label = _review_field(review, "class_label")
    status = _review_field(review, "status")
    pose_class = _review_field(review, "pose_class")
    info: dict[str, Any] = {
        "supplied": True,
        "status": None if status is None else str(status),
        "reason": _review_field(review, "reason"),
        "source": str(_review_field(review, "source", "a06_pose_review")),
        "initial_class": _review_field(review, "initial_class"),
        "recommended_class": str(label) if label is not None else None,
        "pose_class": None if pose_class is None else str(pose_class),
        "eligible": _review_bool(review, "eligible"),
        "class_conflict": _review_bool(review, "class_conflict"),
        "override_enabled": _review_bool(review, "override_enabled"),
        "policy_version": _review_field(review, "policy_version"),
        "review_version": _review_field(review, "review_version"),
        "algorithm_version": _review_field(review, "algorithm_version"),
        "config_version": _review_field(review, "config_version"),
        "gain_report": _review_field(review, "gain_report"),
        "evidence": _review_field(review, "evidence"),
        "applied": False,
        "policy": "batch5_a06_evidence_read_only_primary_class_retained",
    }
    confidence = _review_field(review, "confidence")
    if confidence is not None:
        try:
            info["confidence"] = float(confidence)
        except (TypeError, ValueError):
            pass
    if label is None:
        # A06 legitimately returns recommended_class=None for an unavailable
        # initial classification with status not_applicable/unavailable.
        if str(status) in {"not_applicable", "unavailable"}:
            return info, None
        return info, "a06_review_invalid"
    if str(label) not in CLASSES:
        return info, "a06_review_invalid"
    return info, None


def apply_a06_review(result: ClassificationResult, review: Any) -> ClassificationResult:
    """Attach A06 evidence to an existing A10 verdict without changing its class.

    This is the pure adapter used by :func:`classify_rep` for the A06
    ``review_class`` output (or its ``to_dict()``).  Batch 5 preserves the
    primary class even if a caller claims ``override_enabled=True`` because
    A06's delivered historical same-fold report is negative and no independent
    positive-gain rule exists.  For a real A06 negative candidate,
    ``class_conflict`` is surfaced as ``a06_review_conflict`` even when
    ``recommended_class`` equals the initial class (A06's fail-closed shape);
    a custom mapping with a different valid recommended class is also treated
    as conflict evidence for backward compatibility.

    ``probabilities``, ``confidence``, ``primary_predicted_class`` and the
    route/model provenance remain those of the primary A10 classifier.
    Reapplying this helper to a result replaces only its A06 fields/flags; it
    does not stack duplicate flags.  ``review=None`` is the identity.
    """

    if review is None:
        return result
    info, review_issue = _review_info(review)
    retained_flags = tuple(flag for flag in result.conflict_flags if not flag.startswith("a06_"))
    flags: list[str] = list(retained_flags)
    if review_issue:
        flags.append(review_issue)
    primary = result.primary_predicted_class if result.primary_predicted_class is not None else result.predicted_class
    if result.status == "available" and primary is not None and info is not None:
        recommended = info.get("recommended_class")
        pose_class = info.get("pose_class")
        conflict = (
            info.get("class_conflict") is True
            or (recommended in CLASSES and recommended != primary)
            or (pose_class in CLASSES and pose_class != primary)
        )
        info["conflict"] = bool(conflict)
        info["primary_predicted_class"] = primary
        info["override_application"] = (
            "not_applied_batch5_primary_retained_negative_a06_evidence_and_no_independent_acceptance"
        )
        if conflict:
            flags.append("a06_review_conflict")
        # Even an override_enabled claim is evidence only: actual A06 reports
        # 0/20 positive folds; A10 owns and keeps the primary final class.
        info["applied"] = False
    elif info is not None:
        info["applied"] = False
        info["override_application"] = "not_applicable_primary_unavailable"
    return ClassificationResult(
        **{
            **result.__dict__,
            "predicted_class": primary if result.status == "available" else None,
            "primary_predicted_class": primary if result.status == "available" else None,
            "conflict_flags": tuple(dict.fromkeys(flags)),
            "review": info,
            "review_applied": False,
        }
    )


def _predict(model: ClassifierModel, features: FeatureVector, path: str, review: Any = None) -> ClassificationResult:
    flags: list[str] = []
    diagnostics: dict[str, Any] = {"feature": features.diagnostics}
    try:
        probabilities = model.predict_proba(features)
    except ModelCompatibilityError as exc:
        return apply_a06_review(
            _unavailable(
                path,
                exc.code,
                diagnostics={**diagnostics, "compatibility_issues": [issue.to_dict() for issue in exc.issues]},
            ),
            review,
        )
    except FeatureInputError as exc:
        return apply_a06_review(_unavailable(path, exc.code, diagnostics=diagnostics), review)
    # Use the model's class-column order for deterministic first-on-tie choice.
    predicted = max(model.classes, key=lambda label: probabilities[label])
    confidence = float(probabilities[predicted])
    ordered_values = sorted((float(probabilities[label]) for label in model.classes), reverse=True)
    if len(ordered_values) > 1 and abs(ordered_values[0] - ordered_values[1]) <= 1e-12:
        flags.append("top_probability_tie")
    diagnostics["class_margin"] = float(ordered_values[0] - ordered_values[1]) if len(ordered_values) > 1 else None
    base = ClassificationResult(
        status="available",
        predicted_class=predicted,
        probabilities=probabilities,
        path=path,
        conflict_flags=tuple(flags),
        confidence=confidence,
        class_order=model.classes,
        feature_version=model.spec.feature_version,
        model_id=model.model_id,
        model_version=model.model_version,
        primary_predicted_class=predicted,
        diagnostics=diagnostics,
    )
    return apply_a06_review(base, review)


def _feature_vector_from_provider_result(result: Any) -> FeatureVector:
    """Accept an injected A07 result without inventing missing provenance."""

    if isinstance(result, FeatureVector):
        return result
    if not isinstance(result, Mapping):
        raise FeatureInputError("a07_feature_result_invalid", "A07 provider must return FeatureVector or a mapping")
    required = (
        "feature_id",
        "feature_version",
        "feature_scope",
        "mdf_profile",
        "branch",
        "sampling_rate_hz",
        "window_type",
        "window_samples",
        "overlap_samples",
        "band_hz",
        "algorithm_version",
        "names",
        "units",
        "values",
    )
    missing = [key for key in required if key not in result]
    if missing:
        raise FeatureInputError(
            "a07_feature_contract_incomplete",
            f"A07 whole-session result lacks {missing}",
        )
    band = result["band_hz"]
    if band is not None:
        try:
            band_tuple: tuple[float, float] | None = tuple(float(item) for item in band)  # type: ignore[assignment]
        except (TypeError, ValueError) as exc:
            raise FeatureInputError("a07_feature_contract_invalid", "band_hz must be null or two numbers") from exc
        if len(band_tuple) != 2:
            raise FeatureInputError("a07_feature_contract_invalid", "band_hz must have two endpoints")
    else:
        band_tuple = None
    profile = str(result.get("profile", "EMG_FLEX_WS"))
    try:
        spec = FeatureSpec(
            profile=profile,
            feature_id=str(result["feature_id"]),
            feature_version=str(result["feature_version"]),
            feature_scope=str(result["feature_scope"]),
            mdf_profile=None if result["mdf_profile"] is None else str(result["mdf_profile"]),
            branch=str(result["branch"]),
            sampling_rate_hz=float(result["sampling_rate_hz"]),
            window_type=str(result["window_type"]),
            window_samples=int(result["window_samples"]),
            overlap_samples=int(result["overlap_samples"]),
            band_hz=band_tuple,
            algorithm_version=str(result["algorithm_version"]),
            names=tuple(str(item) for item in result["names"]),
            units=tuple(str(item) for item in result["units"]),
        )
        if len(spec.units) != len(spec.names):
            raise FeatureInputError("a07_feature_contract_invalid", "A07 names and units lengths differ")
        return FeatureVector(spec=spec, values=tuple(result["values"]), diagnostics=result.get("diagnostics", {}))
    except (TypeError, ValueError) as exc:
        if isinstance(exc, FeatureInputError):
            raise
        raise FeatureInputError("a07_feature_contract_invalid", f"invalid A07 feature metadata: {exc}") from exc


def default_a07_feature_provider(rep: Any, signals: Any) -> dict[str, Any]:
    """Call the delivered A07-B5-R1 whole-session 14-d reference provider.

    The import is lazy so A10's IMU-only path has no import-time dependency on
    A07 and remains usable independently.  A missing A07 module becomes the
    stable ``a07_whole_session_features_unavailable`` feature refusal, which
    :func:`classify_rep` turns into an unavailable result (never a history
    fallback).  A07's own data-domain refusals already raise A10
    ``FeatureInputError`` and pass through unchanged.
    """

    try:
        from smartmuscle.emg_features import whole_session_features
    except Exception as exc:  # missing optional upstream must fail closed
        raise FeatureInputError(
            "a07_whole_session_features_unavailable",
            f"smartmuscle.emg_features.whole_session_features is unavailable: {exc}",
        ) from exc
    return whole_session_features(rep, signals)


def _backup_route(
    rep: Any,
    signals: Any,
    avail: Mapping[str, bool],
    models: Any,
    a07_feature_provider: Callable[[Any, Any], Any] | None,
    review: Any,
) -> ClassificationResult:
    if not avail["emg_available"] or not has_signal(signals, "emg"):
        return _unavailable(PATH_WHOLESESSION, "emg_signal_unavailable")
    if not avail["flex_available"] or not has_signal(signals, "flex"):
        return _unavailable(PATH_WHOLESESSION, "flex_signal_unavailable")
    if avail["emg_artifact"]:
        return _unavailable(PATH_WHOLESESSION, "emg_artifact")
    if not avail["flex_calibrated"]:
        return _unavailable(PATH_WHOLESESSION, "flex_uncalibrated")

    model, model_error = _lookup_model(models, "EMG_FLEX_WS")
    if model_error:
        return _unavailable(PATH_WHOLESESSION, model_error)
    if model is None:
        return _unavailable(PATH_WHOLESESSION, "deployment_backup_model_unavailable")
    if model.spec.profile != "EMG_FLEX_WS":
        return _unavailable(PATH_WHOLESESSION, "model_profile_mismatch")
    provider = default_a07_feature_provider if a07_feature_provider is None else a07_feature_provider
    if not callable(provider):
        return _unavailable(PATH_WHOLESESSION, "a07_feature_provider_invalid")
    try:
        features = _feature_vector_from_provider_result(provider(rep, signals))
    except FeatureInputError as exc:
        return _unavailable(PATH_WHOLESESSION, exc.code, diagnostics=exc.details)
    except ModelCompatibilityError as exc:
        return _unavailable(PATH_WHOLESESSION, exc.code, diagnostics={**exc.details})
    result = _predict(model, features, PATH_WHOLESESSION, review)
    if result.diagnostics is not None:
        result = ClassificationResult(
            **{
                **result.__dict__,
                "diagnostics": {
                    **result.diagnostics,
                    "a07_provider": (
                        "injected" if a07_feature_provider is not None
                        else "smartmuscle.emg_features.whole_session_features"
                    ),
                },
            }
        )
    return result


def classify_rep(
    rep: Any,
    signals: Any,
    availability: Any,
    models: Any,
    *,
    review: Any = None,
    a07_feature_provider: Callable[[Any, Any], Any] | None = None,
) -> ClassificationResult:
    """Route one rep to a classifier and return label/probabilities/path/flags.

    Parameters
    ----------
    rep:
        Repetition mapping/object with ``start_ms < end_ms`` on the session
        timeline (ms).  For B/BP/SP, labels, exercise names, session ids and
        plan-boundary fields are never inspected.
    signals:
        Native-grid full-session arrays (see :func:`extract_features`).  With
        no IMU, both aligned EMG and FLEX channels must be present for the
        reserved backup route.
    availability:
        Mapping/``SignalAvailability``: ``imu_available`` (inferred from
        signal presence if absent), ``mag_valid`` (default false),
        ``emg_available``, ``flex_available``, ``flex_calibrated`` (explicit
        true required only for the no-IMU route), ``emg_artifact``.  Other
        A05 quality checks remain upstream; an explicit artifact blocks the
        EMG-containing backup path.  No flag is inferred as valid merely from
        channel presence except channel presence itself.
    models:
        Mapping keyed by profile: ``BP``, ``SP``, optional historical
        comparison ``B``, and the reserved deployment backup key
        ``EMG_FLEX_WS``.  A single ``ClassifierModel`` is also accepted when its
        profile matches the selected route.  Missing selected model gives an
        explicit unavailable verdict; there is no silent fallback to the
        historical L/LR baseline.  With no IMU, the delivered A07-B5-R1
        ``whole_session_features`` provider is the default when no explicit
        provider is given.
    review:
        Optional A06 ``review_class`` output (PoseReview or mapping).  Batch 5
        consumes A06's ``class_conflict``/``pose_class``/``override_enabled``
        evidence, flags a conflicting pose class (including A06's fail-closed
        form where ``recommended_class == primary``), but retains the primary
        A10 class: the delivered A06 same-fold report is negative (0/20
        positive folds) and no independent positive-gain acceptance exists.
        ``review['applied']`` is always False.
    a07_feature_provider:
        Optional callable ``(rep, signals) -> FeatureVector | mapping`` for the
        whole-session EMG+FLEX route.  When omitted, A10-B5-R1 lazily uses the
        delivered A07 ``whole_session_features`` reference provider; an
        explicit callable can replace it for tests/isolated execution.  It
        must return all feature provenance fields, scope ``whole_session``,
        ``mdf_profile='welch_v04'`` and the canonical 14-d names/units.  A
        missing model/provider or invalid provenance is unavailable (never
        historical-LR fallback).

    Returns
    -------
    ClassificationResult:
        ``predicted_class`` (str|None), label-keyed ``probabilities`` plus
        ``confidence``, selected/attempted ``path``, ``conflict_flags`` and
        ``status/reason``.  Data-quality and compatibility failures become
        unavailable results with a stable reason (never a guessed class).
        Repeated calls are pure and identical; this module has no reset state.
        Malformed availability/fold-level programmer errors raise
        :class:`FeatureInputError`.
    """

    avail, flags = _normalise_availability(availability, signals)
    base_flags = tuple(flags)
    if not avail["imu_available"]:
        return _backup_route(rep, signals, avail, models, a07_feature_provider, review)
    if not has_signal(signals, "imu"):
        return _unavailable("imu", "imu_signal_missing", flags=base_flags)
    try:
        axes = imu_column_count(signals)
    except FeatureInputError as exc:
        return _unavailable("imu", exc.code, flags=base_flags, diagnostics=exc.details)
    if axes == 9 and avail["mag_valid"]:
        model, model_error = _lookup_model(models, "BP")
        if model_error:
            return _unavailable(PATH_IMU9, model_error, flags=base_flags)
        if model is not None:
            if model.spec.profile != "BP":
                return _unavailable(PATH_IMU9, "model_profile_mismatch", flags=base_flags)
            return _predict_with_extraction(model, rep, signals, "BP", PATH_IMU9, review, base_flags)
    if axes == 6 and avail["mag_valid"]:
        base_flags = (*base_flags, "mag_valid_without_magnetic_axes")
    model, model_error = _lookup_model(models, "SP")
    if model_error:
        return _unavailable(PATH_IMU6, model_error, flags=base_flags)
    if model is None:
        return _unavailable(PATH_IMU6, "imu_model_unavailable", flags=base_flags)
    if model.spec.profile != "SP":
        return _unavailable(PATH_IMU6, "model_profile_mismatch", flags=base_flags)
    return _predict_with_extraction(model, rep, signals, "SP", PATH_IMU6, review, base_flags)


def _predict_with_extraction(
    model: ClassifierModel,
    rep: Any,
    signals: Any,
    profile: str,
    path: str,
    review: Any,
    flags: tuple[str, ...],
) -> ClassificationResult:
    try:
        features = extract_features(rep, signals, profile)
    except FeatureInputError as exc:
        return _unavailable(path, exc.code, flags=flags, diagnostics=exc.details)
    result = _predict(model, features, path, review)
    if result.conflict_flags[: len(flags)] != flags and flags:
        # prepend route flags while preserving prediction/review flags.
        result = ClassificationResult(**{**result.__dict__, "conflict_flags": (*flags, *result.conflict_flags)})
    return result


def classify_historical_given(
    rep: Any,
    signals: Any,
    models: Any,
    *,
    profile: str = "LR",
) -> ClassificationResult:
    """Explicitly offline historical-given-segment baseline entry (not A11 routing).

    Only ``profile='L'`` (6-d) or ``'LR'`` (14-d) is valid.  ``signals`` must
    include raw EMG/FLEX and ``historical_given_stats`` (RMS/MDF from the
    historical table with ``mdf_profile='history_bin256'``).  A newer MDF
    profile or whole-session feature vector is refused by extraction/model
    compatibility.  The returned path is ``emg_flex_given_historical`` and is
    never used by :func:`classify_rep`.
    """

    if profile not in {"L", "LR"}:
        raise FeatureInputError("unsupported_historical_profile", "historical baseline accepts only L or LR")
    model, model_error = _lookup_model(models, profile)
    if model_error:
        return _unavailable(PATH_GIVEN_HISTORICAL, model_error)
    if model is None:
        return _unavailable(PATH_GIVEN_HISTORICAL, "historical_model_unavailable")
    if model.spec.profile != profile:
        return _unavailable(PATH_GIVEN_HISTORICAL, "model_profile_mismatch")
    try:
        features = extract_features(rep, signals, profile)
    except FeatureInputError as exc:
        return _unavailable(PATH_GIVEN_HISTORICAL, exc.code, diagnostics=exc.details)
    return _predict(model, features, PATH_GIVEN_HISTORICAL)


def classify_for_a11(
    rep: Any,
    signals: Any,
    availability: Any,
    models: Any,
    *,
    review: Any = None,
    a07_feature_provider: Callable[[Any, Any], Any] | None = None,
) -> dict[str, Any]:
    """Published plain-dictionary category interface for A11.

    A11 receives only the optional prior string in ``predicted_class`` plus its
    provenance/status.  It must treat ``None`` as no category evidence and must
    not read plan labels, held-out file paths or historical prediction files.
    """

    return classify_rep(
        rep,
        signals,
        availability,
        models,
        review=review,
        a07_feature_provider=a07_feature_provider,
    ).for_a11()


__all__ = [
    "PATH_GIVEN_HISTORICAL",
    "PATH_IMU6",
    "PATH_IMU9",
    "PATH_WHOLESESSION",
    "apply_a06_review",
    "classify_for_a11",
    "classify_historical_given",
    "classify_rep",
    "default_a07_feature_provider",
]
