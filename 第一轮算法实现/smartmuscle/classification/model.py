"""A10 classifier training, local model cards and exact compatibility checks."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping

import numpy as np
from sklearn.ensemble import RandomForestClassifier

from .errors import FeatureInputError, ModelArtifactError, ModelCompatibilityError
from .specs import CLASSES, MODULE_VERSION, FeatureSpec, get_feature_spec
from .types import ClassifierModel, FeatureTable, FeatureVector

# Task-frozen historical classifier settings.  Do not tune them on held-out data.
RF_PARAMETERS: dict[str, Any] = {
    "n_estimators": 100,
    "max_features": "sqrt",
    "min_samples_leaf": 2,
    "random_state": 20261130,
    "class_weight": "balanced_subsample",
    "n_jobs": 4,
}


def _as_subject_list(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    try:
        result = tuple(str(item) for item in value)
    except TypeError as exc:
        raise FeatureInputError("invalid_fold", "fold subjects must be a string or iterable of strings") from exc
    if len(set(result)) != len(result) or not result:
        raise FeatureInputError("invalid_fold", "fold subjects must be unique and non-empty")
    return result


def _resolve_fold(fold: Any, all_subjects: tuple[str, ...]) -> tuple[tuple[str, ...], tuple[str, ...] | None, str]:
    """Accept a train-subject list or an A03-style held-out fold mapping."""

    known = set(all_subjects)
    if isinstance(fold, Mapping):
        fold_id = str(fold.get("fold_id") or fold.get("fold_index") or "custom")
        explicit_train = fold.get("train_subjects")
        test_raw = fold.get("test_subjects", fold.get("held_out_subjects"))
        held_out = fold.get("held_out_subject")
        test: tuple[str, ...] | None = None
        if test_raw is not None and len(test_raw) > 0:
            test = _as_subject_list(test_raw)
        elif held_out is not None:
            test = (str(held_out),)
        if explicit_train is not None:
            train = _as_subject_list(explicit_train)
        elif test is not None:
            train = tuple(sorted(known - set(test)))
        else:
            raise FeatureInputError("fold_missing_subjects", "fold mapping needs train_subjects or held-out subject(s)")
        if test is not None and set(train) & set(test):
            raise FeatureInputError("fold_leakage", "train_subjects and test subjects overlap")
        return train, test, fold_id
    train = _as_subject_list(fold)
    return train, None, "custom"


def _row_subject_label(row: Mapping[str, Any], index: int) -> tuple[str, str]:
    subject = row.get("subject")
    label = row.get("label", row.get("exercise"))
    if subject is None or label is None:
        raise FeatureInputError("feature_row_missing_metadata", f"row {index} needs subject and label/exercise")
    return str(subject), str(label)


def _coerce_feature_table(features: Any, profile: str) -> FeatureTable:
    if isinstance(features, FeatureTable):
        if features.spec.profile != profile:
            raise FeatureInputError(
                "feature_profile_mismatch",
                f"FeatureTable is {features.spec.profile}, requested {profile}",
            )
        return features
    if isinstance(features, (str, bytes, Mapping)):
        raise FeatureInputError("feature_table_required", "features must be a FeatureTable or sequence of rows")
    try:
        rows = list(features)
    except TypeError as exc:
        raise FeatureInputError("feature_table_required", "features must be a FeatureTable or sequence of rows") from exc
    if not rows:
        raise FeatureInputError("empty_feature_table", "no training rows were supplied")
    spec = get_feature_spec(profile)
    values: list[list[float]] = []
    subjects: list[str] = []
    labels: list[str] = []
    ids: list[str] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise FeatureInputError("feature_row_invalid", f"row {index} is not a mapping")
        subject, label = _row_subject_label(row, index)
        if label not in CLASSES:
            raise FeatureInputError("unknown_label", f"row {index} label {label!r} is not one of {CLASSES}")
        raw = row.get("features", row.get("vector", row.get("values")))
        if isinstance(raw, FeatureVector):
            if raw.spec.profile != profile:
                raise FeatureInputError("feature_profile_mismatch", f"row {index} is {raw.spec.profile}, requested {profile}")
            vector = list(raw.values)
        elif isinstance(raw, Mapping):
            missing = [name for name in spec.names if name not in raw]
            extra = [name for name in raw if name not in spec.names]
            if missing or extra:
                raise FeatureInputError(
                    "feature_order_mismatch" if not (missing or extra) else "feature_missing_or_extra",
                    f"row {index} feature columns do not match {profile}: missing={missing}, extra={extra}",
                )
            vector = [float(raw[name]) for name in spec.names]
        else:
            try:
                vector = [float(item) for item in raw]
            except (TypeError, ValueError) as exc:
                raise FeatureInputError("feature_row_invalid", f"row {index} has no numeric feature vector") from exc
            if len(vector) != len(spec.names):
                raise FeatureInputError(
                    "feature_length_mismatch",
                    f"row {index} has {len(vector)} features, {profile} expects {len(spec.names)}",
                )
        values.append(vector)
        subjects.append(subject)
        labels.append(label)
        ids.append(str(row.get("row_id", row.get("id", index))))
    return FeatureTable(
        spec=spec,
        values=np.asarray(values, dtype=np.float64),
        subjects=tuple(subjects),
        labels=tuple(labels),
        row_ids=tuple(ids),
    )


def train_classifier(
    fold: Any,
    features: Any,
    *,
    profile: str = "BP",
    n_jobs: int | None = None,
) -> ClassifierModel:
    """Fit one random forest for one fold using only that fold's training rows.

    Parameters
    ----------
    fold:
        Either an iterable of training subject ids, or an A03-style mapping
        with ``train_subjects`` or ``held_out_subject``/``test_subjects``.
        Held-out subjects never enter ``fit``; overlap raises
        ``FeatureInputError('fold_leakage')``.  ``fold_id``/``fold_index`` is
        retained in model metadata.
    features:
        :class:`FeatureTable` for ``profile`` or a sequence of mappings with
        ``subject``, ``label`` (or ``exercise``) and ordered ``features``.  A
        FeatureVector row must have the requested profile; a named mapping
        must contain exactly the canonical feature names (no implicit order
        repair).  Labels are used here only as training targets.
    profile:
        ``B``, ``S``, ``P``, ``BP``, ``SP``, ``L``, ``LR`` or the batch-5
        whole-session ``EMG_FLEX_WS`` feature contract.  A caller must pass a
        ``features`` table produced by the delivered A07 provider for the
        latter; training on historical L/LR/table values with this profile is
        blocked by the exact FeatureTable/profile check.
    n_jobs:
        Optional runtime override for the RF fit; the stored random seed and
        all other hyperparameters remain task-frozen.

    Returns
    -------
    ClassifierModel:
        Fitted estimator with exact :class:`FeatureSpec`, class-column order,
        fold subject ids and hyperparameters in ``training_metadata``.  No
        model is written to disk and no global state is mutated.

    Raises
    ------
    FeatureInputError:
        Missing metadata, wrong profile/order, unknown label, empty or class-
        deficient fold, or train/test subject overlap.
    """

    if profile not in {"B", "S", "P", "BP", "SP", "L", "LR", "EMG_FLEX_WS"}:
        raise FeatureInputError("unsupported_training_profile", f"cannot train profile {profile!r} in this A10 version")
    table = _coerce_feature_table(features, profile)
    all_subjects = tuple(sorted(set(table.subjects)))
    train_subjects, test_subjects, fold_id = _resolve_fold(fold, all_subjects)
    train_mask = np.asarray([subject in set(train_subjects) for subject in table.subjects], dtype=bool)
    if not train_mask.any():
        raise FeatureInputError("empty_training_fold", "no feature rows belong to this fold's training subjects")
    y = np.asarray(table.labels, dtype=object)[train_mask]
    present = set(map(str, y))
    if present != set(CLASSES):
        missing = sorted(set(CLASSES) - present)
        raise FeatureInputError("training_classes_missing", f"training fold lacks classes {missing}")
    params = dict(RF_PARAMETERS)
    if n_jobs is not None:
        params["n_jobs"] = int(n_jobs)
    estimator = RandomForestClassifier(**params)
    estimator.fit(table.values[train_mask], y)
    classes = tuple(str(item) for item in estimator.classes_)
    metadata: dict[str, Any] = {
        "fold_id": fold_id,
        "train_subject_ids": sorted(train_subjects),
        "test_subject_ids": sorted(test_subjects) if test_subjects is not None else None,
        "train_example_count": int(train_mask.sum()),
        "feature_profile": profile,
        "random_forest": {key: value for key, value in params.items() if key != "n_jobs"},
        "n_jobs_used": int(params["n_jobs"]),
    }
    return ClassifierModel(
        model_id=f"a10_{profile.lower()}_{fold_id.lower()}",
        model_version="1.0.0",
        spec=table.spec,
        classes=classes,
        estimator=estimator,
        applicable_path="unspecified",
        training_metadata=metadata,
    )


def model_weights_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_model_id_part(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-")
    return cleaned or "model"


def a01_model_manifest(
    model: ClassifierModel,
    *,
    manifest_id: str | None = None,
    revision: int = 1,
    notes: str = "",
) -> dict[str, Any]:
    """Build an A01 ``model_manifest`` mapping for an MDF-bearing model.

    IMU-only definitions have no MDF profile and intentionally raise: the A01
    enum has no "not applicable" value, so inventing a profile would be a
    false compatibility claim.  Historical L/LR models carry history_bin256;
    a future batch-5 whole-session model would carry welch_v04.
    """

    if model.spec.mdf_profile is None:
        raise ModelCompatibilityError(
            (),
            message="IMU-only feature definitions have no MDF profile and cannot be represented as A01 model_manifest without inventing one",
        )
    identifier = manifest_id or f"manifest-{canonical_model_id_part(model.model_id)}"
    manifest: dict[str, Any] = {
        "schema_version": "1.0.0",
        "record_type": "model_manifest",
        "id": identifier,
        "revision": int(revision),
        "model_id": model.model_id,
        "model_version": model.model_version,
        "model_kind": "repetition_classifier",
        "runtime": model.runtime,
        "feature_id": model.spec.feature_id,
        "feature_version": model.spec.feature_version,
        "feature_scope": model.spec.feature_scope,
        "mdf_profile": model.spec.mdf_profile,
        "branch": model.spec.branch,
        "sampling_rate_hz": model.spec.sampling_rate_hz,
        "window_type": model.spec.window_type,
        "window_samples": model.spec.window_samples,
        "overlap_samples": model.spec.overlap_samples,
        "band_hz": list(model.spec.band_hz) if model.spec.band_hz is not None else [],
        "algorithm_version": model.spec.algorithm_version,
        "output_classes": list(model.classes),
    }
    if model.weights_sha256:
        manifest["weights_sha256"] = model.weights_sha256
    text = "A10 source model. " + (notes.strip() if notes else "")
    manifest["notes"] = text.strip()
    return manifest


def save_classifier_model(model: ClassifierModel, directory: str | Path, *, extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Write ``model.joblib`` and ``card.json`` inside ``directory``.

    Existing files in the caller-owned artifact directory are replaced.  The
    digest and exact feature order/units are included in the card; the
    historical MDF-bearing branch also gets a validated A01 model_manifest
    mapping.  This helper writes only local, trusted artifacts.
    """

    import joblib

    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    weights_path = target / "model.joblib"
    joblib.dump(model.estimator, weights_path, compress=3)
    digest = model_weights_sha256(weights_path)
    card: dict[str, Any] = {
        "schema_version": "a10.model_card.v1",
        "module_version": MODULE_VERSION,
        "model_id": model.model_id,
        "model_version": model.model_version,
        "mode": model.spec.profile,
        "classes": list(model.classes),
        "estimator": f"{type(model.estimator).__module__}.{type(model.estimator).__qualname__}",
        "feature_spec": model.spec.card_dict(),
        "weights_file": "model.joblib",
        "weights_sha256": digest,
        "applicable_path": model.applicable_path,
        "runtime": model.runtime,
        "training": dict(model.training_metadata),
    }
    if model.spec.mdf_profile is not None:
        with_digest = ClassifierModel(**{**model.__dict__, "weights_sha256": digest})
        if model.spec.profile in {"L", "LR"}:
            notes = "Historical given-segment source model, not a deployment whole-session backup."
        elif model.spec.profile == "EMG_FLEX_WS":
            notes = (
                "Frozen batch-5 deployment backup source model; A07-B5-R1 whole_session_features "
                "(welch_v04, whole_session) and model version 2.0.0."
            )
        else:
            notes = ""
        card["a01_model_manifest"] = a01_model_manifest(with_digest, notes=notes)
    if extra:
        for key, value in extra.items():
            if key in card:
                raise ValueError(f"extra metadata would overwrite card field {key!r}")
            card[key] = value
    card_path = target / "card.json"
    card_path.write_text(json.dumps(card, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return card


def load_classifier_model(card_path: str | Path, *, verify_digest: bool = True) -> ClassifierModel:
    """Load one trusted local A10 model card and its weights.

    Only JSON metadata and joblib files inside this project's A10 artifact area
    are expected.  The SHA-256 and exact canonical feature definition are
    checked before returning the model; changed class order, weight bytes or
    metadata cause :class:`ModelArtifactError`.
    """

    import joblib

    card_file = Path(card_path)
    try:
        card = json.loads(card_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ModelArtifactError("model_card_unreadable", f"cannot read {card_file}") from exc
    if not isinstance(card, Mapping) or card.get("schema_version") != "a10.model_card.v1":
        raise ModelArtifactError("model_card_schema_unsupported", "expected a10.model_card.v1")
    try:
        profile = str(card["mode"])
        canonical_spec = get_feature_spec(profile)
        raw_spec = card["feature_spec"]
        reconstructed = FeatureSpec(
            profile=profile,
            feature_id=str(raw_spec["feature_id"]),
            feature_version=str(raw_spec["feature_version"]),
            feature_scope=str(raw_spec["feature_scope"]),
            mdf_profile=raw_spec.get("mdf_profile"),
            branch=str(raw_spec["branch"]),
            sampling_rate_hz=float(raw_spec["sampling_rate_hz"]),
            window_type=str(raw_spec["window_type"]),
            window_samples=int(raw_spec["window_samples"]),
            overlap_samples=int(raw_spec["overlap_samples"]),
            band_hz=tuple(float(v) for v in raw_spec["band_hz"]) if raw_spec.get("band_hz") is not None else None,
            algorithm_version=str(raw_spec["algorithm_version"]),
            names=tuple(str(v) for v in raw_spec["names"]),
            units=tuple(str(v) for v in raw_spec["units"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ModelArtifactError("model_card_feature_spec_invalid", "card feature_spec is incomplete") from exc
    if reconstructed != canonical_spec:
        raise ModelArtifactError(
            "model_card_feature_spec_mismatch",
            f"card features do not equal the canonical {profile} definition",
        )
    weights_path = card_file.parent / str(card.get("weights_file", "model.joblib"))
    if not weights_path.is_file():
        raise ModelArtifactError("model_weights_missing", f"weights not found: {weights_path}")
    digest = model_weights_sha256(weights_path)
    if verify_digest and digest != card.get("weights_sha256"):
        raise ModelArtifactError("model_weights_sha256_mismatch", "weights digest differs from card")
    try:
        estimator = joblib.load(weights_path)
    except Exception as exc:  # joblib surfaces several unpickle exceptions
        raise ModelArtifactError("model_weights_unreadable", f"cannot load {weights_path}: {exc}") from exc
    classes = tuple(str(item) for item in card.get("classes", []))
    try:
        model = ClassifierModel(
            model_id=str(card["model_id"]),
            model_version=str(card["model_version"]),
            spec=canonical_spec,
            classes=classes,
            estimator=estimator,
            applicable_path=str(card.get("applicable_path", "unspecified")),
            runtime=str(card.get("runtime", "python_reference")),
            training_metadata=dict(card.get("training", {})),
            weights_sha256=digest,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ModelArtifactError("model_card_invalid", f"invalid model metadata: {exc}") from exc
    return model


__all__ = [
    "RF_PARAMETERS",
    "a01_model_manifest",
    "load_classifier_model",
    "save_classifier_model",
    "train_classifier",
]
