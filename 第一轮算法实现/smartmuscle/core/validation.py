"""Structural and cross-record validation for the SmartMuscle v1 contract.

Two layers are deliberately separate:

* ``validate_record`` checks one record against the versioned JSON Schema and
  its local cross-field rules (units, intervals, null/reason, lineage shape).
* ``validate_records`` additionally checks reference existence, typed foreign
  keys, revision ordering, replacement-tree symmetry/cycles, active interval
  containment/overlap and coverage/watermark arithmetic.

No signal-processing algorithm is implemented here.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from typing import Any, Iterable, Iterator, Mapping, Sequence

from jsonschema import Draft202012Validator

from .enums import FeatureScope, MdfProfile
from .errors import ContractViolation, ValidationResult, Violation, make_violation
from .schema import JSON_SCHEMA_DIALECT, load_contract_schema, record_definition_name
from .timing import coverage_right_ms


RECORD_TYPES: tuple[str, ...] = tuple(
    sorted(
        {
            "exercise",
            "variant",
            "session",
            "set",
            "user_goal",
            "repetition",
            "phase",
            "rest_interval",
            "prediction",
            "device",
            "binding_segment",
            "clock_segment",
            "signal_stream",
            "signal_slice",
            "gap",
            "calibration",
            "coverage_boundary",
            "watermark",
            "capability",
            "quality_flag",
            "candidate",
            "evidence",
            "metric",
            "reference_snapshot",
            "feedback",
            "revision_event",
            "measurement",
            "support_window",
            "bilateral_group",
            "model_manifest",
        }
    )
)

# Typed single-valued references.  None means "any existing record".
REFERENCE_FIELDS: dict[str, str | None] = {
    "session_id": "session",
    "set_id": "set",
    "exercise_id": "exercise",
    "variant_id": "variant",
    "rep_id": "repetition",
    "phase_id": "phase",
    "after_rep_id": "repetition",
    "before_rep_id": "repetition",
    "device_id": "device",
    "binding_segment_id": "binding_segment",
    "clock_segment_id": "clock_segment",
    "stream_id": "signal_stream",
    "calibration_id": "calibration",
    "support_window_id": "support_window",
    "model_manifest_id": "model_manifest",
    "reference_snapshot_id": "reference_snapshot",
    "supersedes_clock_segment_id": "clock_segment",
    "supersedes_feedback_id": "feedback",
}

ARRAY_REFERENCE_FIELDS: dict[str, str | None] = {
    "goal_ids": "user_goal",
    "evidence_ids": "evidence",
    "coverage_ids": "coverage_boundary",
    "required_stream_ids": "signal_stream",
    "measurement_ids": "measurement",
    "basis_evidence_ids": "evidence",
    "affected_ids": None,
    "subject_ids": None,
    # source_ids is checked only with require_sources; see validate_records.
    "supersedes": None,
    "replaced_by": None,
}

_SCHEMA = load_contract_schema()
_VALIDATORS: dict[str, Draft202012Validator] = {}


def _validator(record_type: str) -> Draft202012Validator:
    validator = _VALIDATORS.get(record_type)
    if validator is None:
        name = record_definition_name(record_type)
        wrapper = {
            "$schema": JSON_SCHEMA_DIALECT,
            "$defs": _SCHEMA["$defs"],
            "$ref": f"#/$defs/{name}",
        }
        validator = Draft202012Validator(wrapper)
        _VALIDATORS[record_type] = validator
    return validator


def _path_join(path: str, key: str | int) -> str:
    if isinstance(key, int):
        return f"{path}[{key}]"
    if key.isidentifier():
        return f"{path}.{key}"
    return f"{path}[{key!r}]"


def _schema_path(path: Sequence[str | int]) -> str:
    result = "$"
    for part in path:
        result = _path_join(result, part)
    return result


def _walk_numbers(value: Any, path: str = "$") -> Iterator[tuple[str, Any]]:
    if isinstance(value, Mapping):
        for key, child in value.items():
            if not isinstance(key, str):
                continue
            yield from _walk_numbers(child, _path_join(path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk_numbers(child, _path_join(path, index))
    elif isinstance(value, float):
        yield path, value


def _numeric(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite_violations(record: Any) -> list[Violation]:
    errors: list[Violation] = []
    for path, value in _walk_numbers(record):
        if not math.isfinite(value):
            errors.append(
                make_violation(
                    "NON_FINITE_NUMBER",
                    path,
                    f"numeric value {value!r} is not finite; JSON must use finite numbers only",
                )
            )
    return errors


def _schema_violations(record: Mapping[str, Any], record_type: str) -> list[Violation]:
    errors: list[Violation] = []
    for error in _validator(record_type).iter_errors(record):
        path = _schema_path(list(error.absolute_path))
        code = "SCHEMA_" + str(error.validator).upper()
        errors.append(make_violation(code, path, error.message))
    return errors


def _dedupe_sort(errors: Iterable[Violation]) -> tuple[Violation, ...]:
    seen: set[tuple[str, str, str]] = set()
    unique: list[Violation] = []
    for item in errors:
        key = (item.code, item.path, item.message)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    unique.sort(key=lambda item: (item.path, item.code, item.message))
    return tuple(unique)


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _missing_reason(record: Mapping[str, Any], path: str = "$", explanation: str = "a missing/unavailable value requires a non-empty reason") -> Violation | None:
    if not _nonempty(record.get("reason")):
        return make_violation("MISSING_REASON", _path_join(path, "reason"), explanation)
    return None


def _check_value_status(record: Mapping[str, Any], path: str = "$") -> list[Violation]:
    """Check null/reason/status coherence for metric-like records."""

    errors: list[Violation] = []
    if "status" not in record:
        return errors
    status = record.get("status")
    value_present = "value" in record and record.get("value") is not None
    if status == "available":
        if not value_present:
            errors.append(
                make_violation(
                    "AVAILABLE_WITHOUT_VALUE",
                    _path_join(path, "value"),
                    "status='available' requires a finite numeric value",
                )
            )
    else:
        if value_present:
            errors.append(
                make_violation(
                    "VALUE_PRESENT_WHILE_UNAVAILABLE",
                    _path_join(path, "value"),
                    "status in {unavailable,pending} requires value=null",
                )
            )
        reason_error = _missing_reason(record, path)
        if reason_error:
            errors.append(reason_error)
    return errors


def _profile_parameter_errors(record: Mapping[str, Any], path: str = "$") -> list[Violation]:
    """Check fixed MDF profile parameters carried by a manifest/feature spec."""

    errors: list[Violation] = []
    profile = record.get("mdf_profile")
    if profile not in {member.value for member in MdfProfile}:
        return errors

    def mismatch(field: str, expected: Any, actual: Any) -> None:
        errors.append(
            make_violation(
                "PROFILE_PARAMETER_MISMATCH",
                _path_join(path, field),
                f"{profile} requires {field}={expected!r}, got {actual!r}",
            )
        )

    band = record.get("band_hz")
    if profile == MdfProfile.WELCH_V04.value:
        expected = {
            "sampling_rate_hz": 500,
            "window_type": "hann_periodic",
            "window_samples": 256,
            "overlap_samples": 128,
            "algorithm_version": "welch_v04",
        }
        for field, expected_value in expected.items():
            if record.get(field) != expected_value:
                mismatch(field, expected_value, record.get(field))
        if band != [20, 210] and band != (20, 210):
            mismatch("band_hz", [20, 210], band)
    elif profile == MdfProfile.HISTORY_BIN256.value:
        expected = {
            "sampling_rate_hz": 500,
            "window_type": "hann",
            "window_samples": 256,
            "overlap_samples": 128,
            "algorithm_version": "history_bin256",
        }
        for field, expected_value in expected.items():
            if record.get(field) != expected_value:
                mismatch(field, expected_value, record.get(field))
        if band != [20, 210] and band != (20, 210):
            mismatch("band_hz", [20, 210], band)
    elif profile == MdfProfile.APP_LEGACY.value:
        if record.get("window_type") != "hann_periodic":
            mismatch("window_type", "hann_periodic", record.get("window_type"))
        if record.get("algorithm_version") != "app_legacy":
            mismatch("algorithm_version", "app_legacy", record.get("algorithm_version"))
        window = record.get("window_samples")
        if not isinstance(window, int) or window < 64 or window > 512 or (window & (window - 1)) != 0:
            errors.append(
                make_violation(
                    "PROFILE_PARAMETER_MISMATCH",
                    _path_join(path, "window_samples"),
                    "app_legacy window_samples must be a power of two in [64,512] for a concrete input",
                )
            )
        elif record.get("overlap_samples") != window // 2:
            mismatch("overlap_samples", window // 2, record.get("overlap_samples"))
        fs = record.get("sampling_rate_hz")
        if _numeric(fs) and fs > 0 and isinstance(band, (list, tuple)) and len(band) == 2:
            expected_high = min(450.0, 0.45 * float(fs))
            if abs(float(band[0]) - 20.0) > 1e-9 or abs(float(band[1]) - expected_high) > 1e-9:
                mismatch("band_hz", [20, expected_high], band)
    return errors


def _semantic_violations(record: Mapping[str, Any], record_type: str) -> list[Violation]:
    errors: list[Violation] = []
    path = "$"

    # Common timeline ordering: occurrence -> visible -> committed revision.
    event_time = record.get("event_time_ms")
    available = record.get("available_at_ms")
    revision_time = record.get("revision_time_ms")
    if _numeric(event_time) and _numeric(available) and available < event_time:
        errors.append(
            make_violation(
                "AVAILABLE_BEFORE_EVENT",
                _path_join(path, "available_at_ms"),
                f"available_at_ms={available} is before event_time_ms={event_time}",
            )
        )
    if _numeric(available) and _numeric(revision_time) and revision_time < available:
        errors.append(
            make_violation(
                "REVISION_BEFORE_AVAILABLE",
                _path_join(path, "revision_time_ms"),
                f"revision_time_ms={revision_time} is before available_at_ms={available}",
            )
        )

    # All half-open intervals in the record must have positive duration.
    for node_path, node in _walk_record_dicts(record):
        if "start_ms" in node and "end_ms" in node:
            start, end = node.get("start_ms"), node.get("end_ms")
            if _numeric(start) and _numeric(end) and not (end > start):
                errors.append(
                    make_violation(
                        "INVALID_INTERVAL",
                        _path_join(node_path, "end_ms"),
                        f"half-open interval requires end_ms > start_ms, got [{start}, {end})",
                    )
                )
        if "started_at_ms" in node and node.get("ended_at_ms") is not None:
            start, end = node.get("started_at_ms"), node.get("ended_at_ms")
            if _numeric(start) and _numeric(end) and not (end > start):
                errors.append(
                    make_violation(
                        "INVALID_INTERVAL",
                        _path_join(node_path, "ended_at_ms"),
                        f"active interval requires ended_at_ms > started_at_ms, got [{start}, {end})",
                    )
                )
        if "valid_from_ms" in node and node.get("valid_to_ms") is not None:
            start, end = node.get("valid_from_ms"), node.get("valid_to_ms")
            if _numeric(start) and _numeric(end) and not (end > start):
                errors.append(
                    make_violation(
                        "INVALID_INTERVAL",
                        _path_join(node_path, "valid_to_ms"),
                        f"validity interval requires valid_to_ms > valid_from_ms, got [{start}, {end})",
                    )
                )

    # Value/status/null/reason coherence for metric-like shapes.
    if record_type in {"metric", "prediction", "measurement"}:
        errors.extend(_check_value_status(record, path))
    if record_type == "reference_snapshot":
        for index, entry in enumerate(record.get("entries", []) if isinstance(record.get("entries"), list) else []):
            if isinstance(entry, Mapping):
                errors.extend(_check_value_status(entry, _path_join(_path_join(path, "entries"), index)))
        as_of = record.get("as_of_ms")
        if _numeric(as_of) and _numeric(event_time) and as_of > event_time:
            errors.append(
                make_violation(
                    "SNAPSHOT_AS_OF_AFTER_EVENT",
                    "$.as_of_ms",
                    "reference snapshot cannot be as-of later than its own event_time_ms",
                )
            )
    if record_type == "metric":
        uncertainty = record.get("uncertainty")
        if isinstance(uncertainty, Mapping):
            lower, upper, value = uncertainty.get("lower"), uncertainty.get("upper"), record.get("value")
            if _numeric(lower) and _numeric(upper):
                if lower > upper:
                    errors.append(
                        make_violation(
                            "INVALID_UNCERTAINTY",
                            "$.uncertainty",
                            "uncertainty.lower must be <= uncertainty.upper",
                        )
                    )
                elif _numeric(value) and not (lower <= value <= upper):
                    errors.append(
                        make_violation(
                            "UNCERTAINTY_EXCLUDES_VALUE",
                            "$.uncertainty",
                            "uncertainty interval must contain the reported value when value is present",
                        )
                    )
    if record_type == "prediction":
        target_type = record.get("target_type")
        if target_type == "window":
            if not isinstance(record.get("window"), Mapping):
                errors.append(
                    make_violation(
                        "TARGET_REQUIRED",
                        "$.window",
                        "target_type='window' requires an explicit window object",
                    )
                )
        elif target_type in {"session", "set", "rep", "phase", "measurement"}:
            if not _nonempty(record.get("target_id")):
                errors.append(
                    make_violation(
                        "TARGET_REQUIRED",
                        "$.target_id",
                        f"target_type={target_type!r} requires target_id",
                    )
                )

    if record_type == "evidence":
        status = record.get("status")
        if status in {"unavailable", "pending"}:
            reason_error = _missing_reason(record, path)
            if reason_error:
                errors.append(reason_error)
        feature_spec = record.get("feature_spec")
        if record.get("kind") == "whole_session_emg_features":
            if not isinstance(feature_spec, Mapping):
                errors.append(
                    make_violation(
                        "FEATURE_SPEC_REQUIRED",
                        "$.feature_spec",
                        "whole_session_emg_features requires the full feature/MDF specification",
                    )
                )
            elif feature_spec.get("feature_scope") != FeatureScope.WHOLE_SESSION.value:
                errors.append(
                    make_violation(
                        "FEATURE_SCOPE_MISMATCH",
                        "$.feature_spec.feature_scope",
                        "whole_session_emg_features must declare feature_scope='whole_session'",
                    )
                )
        if isinstance(feature_spec, Mapping):
            errors.extend(_profile_parameter_errors(feature_spec, "$.feature_spec"))

    if record_type == "repetition":
        status = record.get("status")
        countable = record.get("countable")
        if countable is True and (status != "confirmed" or record.get("replaced_by")):
            errors.append(
                make_violation(
                    "COUNTABLE_RULE",
                    "$.countable",
                    "only a confirmed, non-replaced repetition may be countable",
                )
            )
        if status in {"superseded", "retracted"} and countable is True:
            errors.append(
                make_violation(
                    "COUNTABLE_RULE",
                    "$.countable",
                    "a superseded/retracted repetition must not be countable",
                )
            )
    if record_type == "candidate":
        status = record.get("status")
        countable = record.get("countable")
        if countable is True and (status != "confirmed" or record.get("replaced_by")):
            errors.append(
                make_violation(
                    "COUNTABLE_RULE",
                    "$.countable",
                    "only a confirmed, non-replaced candidate may be countable",
                )
            )
        if status in {"superseded", "rejected"} and countable is True:
            errors.append(
                make_violation(
                    "COUNTABLE_RULE",
                    "$.countable",
                    "a superseded/rejected candidate must not be countable",
                )
            )
    if record_type in {"repetition", "candidate"} and record.get("replaced_by"):
        if record.get("status") not in {"superseded", "retracted"}:
            errors.append(
                make_violation(
                    "REPLACED_BY_RULE",
                    "$.status",
                    "a record with replaced_by must be superseded or retracted",
                )
            )
        if record.get("countable") is True:
            errors.append(
                make_violation(
                    "REPLACED_BY_RULE",
                    "$.countable",
                    "a replaced parent is invalid and must have countable=false",
                )
            )
    if record_type in {"repetition", "candidate", "phase"}:
        for field in ("supersedes", "replaced_by"):
            identifiers = record.get(field, [])
            if isinstance(identifiers, list) and record.get("id") in identifiers:
                errors.append(
                    make_violation(
                        "LINEAGE_SELF_REFERENCE",
                        f"$.{field}",
                        "a record cannot supersede or be replaced by itself",
                    )
                )
    if record_type == "phase" and record.get("status") == "pending":
        reason_error = _missing_reason(record, path, "pending phase requires a reason")
        if reason_error:
            errors.append(reason_error)
    if record_type == "rest_interval":
        if record.get("status") == "confirmed":
            if record.get("end_ms") is None or not _nonempty(record.get("before_rep_id")):
                errors.append(
                    make_violation(
                        "REST_INTERVAL_INCOMPLETE",
                        "$",
                        "confirmed rest interval requires end_ms and before_rep_id",
                    )
                )
    if record_type == "user_goal":
        comparator = record.get("comparator")
        if comparator in {"gte", "lte", "eq"} and not _numeric(record.get("target_value")):
            errors.append(
                make_violation("INVALID_GOAL", "$.target_value", f"comparator={comparator!r} requires target_value")
            )
        if comparator == "range":
            low, high = record.get("target_low"), record.get("target_high")
            if not (_numeric(low) and _numeric(high)):
                errors.append(
                    make_violation("INVALID_GOAL", "$", "comparator='range' requires target_low and target_high")
                )
            elif low > high:
                errors.append(make_violation("INVALID_GOAL", "$.target_low", "target_low must be <= target_high"))
    if record_type == "capability":
        if record.get("status") in {"unsupported", "unverified", "degraded"}:
            reason_error = _missing_reason(record, path)
            if reason_error:
                errors.append(reason_error)
    if record_type == "support_window":
        if record.get("status") in {"unavailable", "pending"}:
            reason_error = _missing_reason(record, path)
            if reason_error:
                errors.append(reason_error)
    if record_type == "signal_slice":
        start, end = record.get("start_sample_index"), record.get("end_sample_index")
        if _numeric(start) and _numeric(end) and not (end > start):
            errors.append(
                make_violation(
                    "INVALID_SAMPLE_SLICE",
                    "$.end_sample_index",
                    "end_sample_index must be greater than start_sample_index",
                )
            )
        if _numeric(available) and _numeric(record.get("end_ms")) and available < record["end_ms"]:
            errors.append(
                make_violation(
                    "AVAILABLE_BEFORE_INTERVAL_END",
                    "$.available_at_ms",
                    "a signal slice cannot be visible before the end of its claimed interval",
                )
            )
    if record_type == "gap":
        start, end = record.get("start_sample_index"), record.get("end_sample_index")
        if _numeric(start) and _numeric(end) and not (end > start):
            errors.append(
                make_violation(
                    "INVALID_GAP",
                    "$.end_sample_index",
                    "gap end_sample_index must be greater than start_sample_index",
                )
            )
    if record_type == "revision_event":
        from_revision, to_revision = record.get("from_revision"), record.get("to_revision")
        if _numeric(from_revision) and _numeric(to_revision) and not (to_revision > from_revision):
            errors.append(
                make_violation(
                    "INVALID_REVISION_EVENT",
                    "$.to_revision",
                    "to_revision must be greater than from_revision",
                )
            )
        if record.get("change_kind") == "created" and from_revision not in {0, None}:
            errors.append(
                make_violation(
                    "INVALID_REVISION_EVENT",
                    "$.from_revision",
                    "a created revision event starts from revision 0",
                )
            )
        if record.get("target_id") == record.get("id"):
            errors.append(
                make_violation(
                    "REVISION_SELF_TARGET",
                    "$.target_id",
                    "a revision event cannot target itself",
                )
            )
        target_type = record.get("target_record_type")
        if isinstance(target_type, str) and target_type not in RECORD_TYPES:
            errors.append(
                make_violation(
                    "UNKNOWN_RECORD_TYPE",
                    "$.target_record_type",
                    f"target_record_type {target_type!r} is not a v1 record_type",
                )
            )
    if record_type == "bilateral_group":
        members = record.get("member_ids")
        roles = record.get("member_roles")
        if isinstance(members, list) and isinstance(roles, Mapping):
            if set(roles.keys()) != set(members):
                errors.append(
                    make_violation(
                        "BILATERAL_ROLE_MISMATCH",
                        "$.member_roles",
                        "member_roles keys must equal member_ids exactly",
                    )
                )
            if sorted(roles.values()) != ["left", "right"]:
                errors.append(
                    make_violation(
                        "BILATERAL_ROLE_MISMATCH",
                        "$.member_roles",
                        "member_roles must assign exactly one left and one right member",
                    )
                )
        status = record.get("status")
        counts = record.get("counts_as_single_event")
        if status == "confirmed" and counts is not True:
            errors.append(
                make_violation(
                    "BILATERAL_COUNT_RULE",
                    "$.counts_as_single_event",
                    "a confirmed bilateral group must count as one event",
                )
            )
        if status != "confirmed" and counts is True:
            errors.append(
                make_violation(
                    "BILATERAL_COUNT_RULE",
                    "$.counts_as_single_event",
                    "only a confirmed bilateral group may count as one event",
                )
            )
    if record_type == "model_manifest":
        overlap, window = record.get("overlap_samples"), record.get("window_samples")
        if _numeric(overlap) and _numeric(window) and not (0 <= overlap < window):
            errors.append(
                make_violation(
                    "INVALID_WINDOW",
                    "$.overlap_samples",
                    "overlap_samples must satisfy 0 <= overlap_samples < window_samples",
                )
            )
        band = record.get("band_hz")
        if isinstance(band, list) and len(band) == 2 and _numeric(band[0]) and _numeric(band[1]):
            if not (band[0] < band[1]):
                errors.append(
                    make_violation("INVALID_BAND", "$.band_hz", "band_hz must be [low_hz, high_hz] with low < high")
                )
        errors.extend(_profile_parameter_errors(record, path))
    if record_type == "feedback" and record.get("supersedes_feedback_id") == record.get("id"):
        errors.append(make_violation("FEEDBACK_SELF_REFERENCE", "$.supersedes_feedback_id", "feedback cannot supersede itself"))
    return errors


def _walk_record_dicts(value: Any, path: str = "$") -> Iterator[tuple[str, Mapping[str, Any]]]:
    if isinstance(value, Mapping):
        yield path, value
        for key, child in value.items():
            if isinstance(key, str):
                yield from _walk_record_dicts(child, _path_join(path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk_record_dicts(child, _path_join(path, index))


def validate_record(
    record: Mapping[str, Any] | Any,
    *,
    record_type: str | None = None,
    raise_on_error: bool = False,
) -> ValidationResult:
    """Validate one record against v1 JSON Schema plus local semantics.

    Parameters
    ----------
    record:
        JSON-like mapping for one record.  A JSON string is not accepted here;
        call ``from_json`` for text input.
    record_type:
        Optional assertion of the expected ``record_type``.  If omitted, the
        record's own field selects the schema.
    raise_on_error:
        If true, raise ``ContractViolation`` instead of returning an invalid
        result.

    Units/times are the schema's declared units: ``_ms`` session milliseconds,
    ``_us`` decimal-string device microseconds, ``_hz`` hertz, metric ``unit``
    is an enum.  This function performs no cross-record reference lookup; use
    ``validate_records`` for that.  It never mutates its input.
    """

    if not isinstance(record, Mapping):
        violations = [
            make_violation(
                "RECORD_NOT_OBJECT",
                "$",
                f"record must be a JSON object, got {type(record).__name__}",
            )
        ]
        result = ValidationResult(False, record_type, tuple(violations), 1)
        if raise_on_error:
            raise ContractViolation(result.errors, record_type=record_type)
        return result

    actual_type = record.get("record_type")
    selected_type = record_type or (actual_type if isinstance(actual_type, str) else None)
    errors: list[Violation] = []

    if record_type is not None and actual_type != record_type:
        errors.append(
            make_violation(
                "RECORD_TYPE_MISMATCH",
                "$.record_type",
                f"expected record_type={record_type!r}, got {actual_type!r}",
            )
        )
    if selected_type is None:
        errors.append(make_violation("UNKNOWN_RECORD_TYPE", "$.record_type", "record_type is missing or not a string"))
    elif selected_type not in RECORD_TYPES:
        errors.append(
            make_violation(
                "UNKNOWN_RECORD_TYPE",
                "$.record_type",
                f"unknown record_type {selected_type!r}; v1 has {len(RECORD_TYPES)} record types",
            )
        )

    errors.extend(_finite_violations(record))
    if selected_type in RECORD_TYPES:
        errors.extend(_schema_violations(record, selected_type))
        # Run semantic rules only when the structural scan had a usable mapping;
        # extra errors on missing fields are avoided by the guards inside them.
        errors.extend(_semantic_violations(record, selected_type))

    result = ValidationResult(
        valid=not errors,
        record_type=selected_type if isinstance(selected_type, str) else None,
        errors=_dedupe_sort(errors),
        checked_records=1,
    )
    if raise_on_error and not result.valid:
        raise ContractViolation(result.errors, record_type=result.record_type)
    return result


def _prefixed(errors: Iterable[Violation], index: int) -> list[Violation]:
    prefix = f"$[{index}]"
    result: list[Violation] = []
    for item in errors:
        if item.path == "$":
            path = prefix
        elif item.path.startswith("$"):
            path = prefix + item.path[1:]
        else:
            path = f"{prefix}.{item.path}"
        result.append(make_violation(item.code, path, item.message))
    return result


def _iter_reference_checks(record: Mapping[str, Any]) -> Iterator[tuple[str, str, str | None]]:
    """Yield (path, target_id, expected_record_type) for top-level/nested refs."""

    for field, expected in REFERENCE_FIELDS.items():
        value = record.get(field)
        if isinstance(value, str) and value:
            yield f"$.{field}", value, expected
    for field, expected in ARRAY_REFERENCE_FIELDS.items():
        values = record.get(field)
        if isinstance(values, list):
            for index, value in enumerate(values):
                if isinstance(value, str) and value:
                    yield f"$.{field}[{index}]", value, expected
    scope = record.get("scope")
    if isinstance(scope, Mapping):
        for field, expected in {
            "session_id": "session",
            "set_id": "set",
            "rep_id": "repetition",
            "phase_id": "phase",
            "measurement_id": "measurement",
            "support_window_id": "support_window",
        }.items():
            value = scope.get(field)
            if isinstance(value, str) and value:
                yield f"$.scope.{field}", value, expected
    # Polymorphic target refs.
    if record.get("record_type") == "capability":
        target_type = record.get("target_type")
        target_id = record.get("target_id")
        if target_type in {"device", "binding_segment", "measurement"} and isinstance(target_id, str):
            yield "$.target_id", target_id, target_type
    if record.get("record_type") == "prediction":
        target_type = record.get("target_type")
        target_id = record.get("target_id")
        if target_type in {"session", "set", "rep", "phase", "measurement"} and isinstance(target_id, str):
            yield "$.target_id", target_id, {"rep": "repetition"}.get(target_type, target_type)


def _latest_records(records: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    latest: dict[str, Mapping[str, Any]] = {}
    for record in records:
        if not isinstance(record, Mapping):
            continue
        identifier = record.get("id")
        revision = record.get("revision")
        if not isinstance(identifier, str) or not isinstance(revision, int) or isinstance(revision, bool):
            continue
        previous = latest.get(identifier)
        if previous is None or revision > previous.get("revision", 0):
            latest[identifier] = record
    return latest


def _add(errors: list[Violation], code: str, path: str, message: str) -> None:
    errors.append(make_violation(code, path, message))


def _same_number(a: Any, b: Any, tolerance: float = 1e-6) -> bool:
    return _numeric(a) and _numeric(b) and abs(float(a) - float(b)) <= tolerance


def _approx_interval(outer_start: Any, outer_end: Any, inner_start: Any, inner_end: Any, tolerance: float = 1e-6) -> bool:
    if not all(_numeric(x) for x in (outer_start, outer_end, inner_start, inner_end)):
        return True
    return float(outer_start) <= float(inner_start) + tolerance and float(inner_end) <= float(outer_end) + tolerance


def validate_records(
    records: Iterable[Mapping[str, Any]],
    *,
    require_references: bool = True,
    require_sources: bool = False,
    raise_on_error: bool = False,
) -> ValidationResult:
    """Validate a record collection.

    Parameters
    ----------
    records:
        Iterable of record mappings.  A list/tuple is materialized once.
    require_references:
        Require every typed foreign key and lineage/member reference to exist
        in the supplied collection.  Disable only for a deliberately partial
        working set; the default is to enforce the archive contract.
    require_sources:
        Also require ``source_ids`` entries to exist as records.  Default is
        false because provenance may name raw packet/chunk tokens that are not
        themselves contract records.  Setting true validates a fully linked
        evidence archive.
    raise_on_error:
        Raise ``ContractViolation`` on any error.

    Paths in errors start with ``$[i]`` for the input's zero-based index.
    """

    items = list(records)
    errors: list[Violation] = []
    for index, record in enumerate(items):
        result = validate_record(record)
        errors.extend(_prefixed(result.errors, index))

    mappings = [record for record in items if isinstance(record, Mapping)]
    by_id: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for record in mappings:
        identifier = record.get("id")
        if isinstance(identifier, str):
            by_id[identifier].append(record)

    type_by_id: dict[str, set[str]] = {}
    for identifier, versions in by_id.items():
        types = {v.get("record_type") for v in versions if isinstance(v.get("record_type"), str)}
        type_by_id[identifier] = types
        if len(types) > 1:
            _add(
                errors,
                "STABLE_ID_TYPE_CONFLICT",
                f"$.id[{identifier!r}]",
                f"id {identifier!r} is used by multiple record types: {sorted(types)}",
            )

    if require_references:
        for index, record in enumerate(items):
            if not isinstance(record, Mapping):
                continue
            for field_path, target_id, expected in _iter_reference_checks(record):
                path = f"$[{index}]" + field_path[1:]
                if target_id not in by_id:
                    _add(errors, "REFERENCE_NOT_FOUND", path, f"referenced id {target_id!r} is not in this collection")
                    continue
                if expected is not None and expected not in type_by_id.get(target_id, set()):
                    actual = sorted(type_by_id.get(target_id, set()))
                    _add(
                        errors,
                        "REFERENCE_TYPE_MISMATCH",
                        path,
                        f"expected {expected!r} for id {target_id!r}, got {actual}",
                    )
            if require_sources:
                for source_index, source_id in enumerate(record.get("source_ids", []) if isinstance(record.get("source_ids"), list) else []):
                    if isinstance(source_id, str) and source_id not in by_id:
                        _add(
                            errors,
                            "SOURCE_NOT_FOUND",
                            f"$[{index}].source_ids[{source_index}]",
                            f"source id {source_id!r} is not in this collection",
                        )

    latest = _latest_records(mappings)

    # Revision order / conflicting duplicate revision payloads.
    _check_revisions(items, errors)

    # Replacement lineage and bilateral/other references using latest versions.
    _check_lineage(items, latest, errors, require_references=require_references)
    _check_active_intervals(latest, errors)
    _check_cross_record_semantics(items, latest, by_id, errors, require_references=require_references)

    result = ValidationResult(
        valid=not errors,
        record_type=None,
        errors=_dedupe_sort(errors),
        checked_records=len(items),
    )
    if raise_on_error and not result.valid:
        raise ContractViolation(result.errors)
    return result


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _check_revisions(items: Sequence[Any], errors: list[Violation]) -> None:
    versions: dict[str, list[tuple[int, Any, int]]] = defaultdict(list)
    for index, record in enumerate(items):
        if not isinstance(record, Mapping):
            continue
        identifier = record.get("id")
        revision = record.get("revision")
        if isinstance(identifier, str) and isinstance(revision, int) and not isinstance(revision, bool):
            versions[identifier].append((revision, record, index))
    for identifier, entries in versions.items():
        by_revision: dict[int, tuple[Mapping[str, Any], int]] = {}
        for revision, record, index in entries:
            previous = by_revision.get(revision)
            if previous is None:
                by_revision[revision] = (record, index)
            else:
                if _canonical(previous[0]) != _canonical(record):
                    _add(
                        errors,
                        "REVISION_CONFLICT",
                        f"$[{index}]",
                        f"id {identifier!r} revision {revision} has conflicting payloads at indices {previous[1]} and {index}",
                    )
        ordered = sorted(by_revision.items())
        for position in range(1, len(ordered)):
            old_revision, (old_record, _) = ordered[position - 1]
            new_revision, (new_record, new_index) = ordered[position]
            if new_revision <= old_revision:
                _add(
                    errors,
                    "REVISION_ORDER",
                    f"$[{new_index}].revision",
                    f"id {identifier!r} revision numbers must be strictly increasing",
                )
            old_time, new_time = old_record.get("revision_time_ms"), new_record.get("revision_time_ms")
            if _numeric(old_time) and _numeric(new_time) and new_time <= old_time:
                _add(
                    errors,
                    "REVISION_ORDER",
                    f"$[{new_index}].revision_time_ms",
                    f"id {identifier!r} revision {new_revision} must be committed after revision {old_revision}",
                )


def _check_lineage(
    items: Sequence[Any],
    latest: dict[str, Mapping[str, Any]],
    errors: list[Violation],
    *,
    require_references: bool,
) -> None:
    """Check supersedes/replaced_by symmetry, acyclicity and time order."""

    edges: dict[str, set[str]] = defaultdict(set)
    for identifier, record in latest.items():
        for field in ("supersedes", "replaced_by"):
            values = record.get(field, [])
            if not isinstance(values, list):
                continue
            for target in values:
                if not isinstance(target, str):
                    continue
                if target not in latest:
                    if require_references:
                        _add(
                            errors,
                            "REFERENCE_NOT_FOUND",
                            f"$.{field}[{values.index(target)}]",
                            f"lineage target {target!r} (from {identifier!r}) is not in this collection",
                        )
                    continue
                other = latest[target]
                if field == "supersedes":
                    if identifier not in other.get("replaced_by", []):
                        _add(
                            errors,
                            "LINEAGE_SYMMETRY",
                            "$.replaced_by",
                            f"{identifier!r} supersedes {target!r} but {target!r}.replaced_by does not include {identifier!r}",
                        )
                else:
                    if identifier not in other.get("supersedes", []):
                        _add(
                            errors,
                            "LINEAGE_SYMMETRY",
                            "$.supersedes",
                            f"{identifier!r} is replaced_by {target!r} but {target!r}.supersedes does not include {identifier!r}",
                        )
                if field == "supersedes":
                    # Direction is newer -> older; a valid replacement pair
                    # therefore has one edge, never a two-node cycle.  The
                    # inverse replaced_by field is checked for symmetry above.
                    edges[identifier].add(target)
                    old_time = _safe_number(other.get("revision_time_ms"))
                    new_time = _safe_number(record.get("revision_time_ms"))
                    if old_time is not None and new_time is not None and new_time < old_time:
                        _add(
                            errors,
                            "LINEAGE_REVISION_ORDER",
                            "$.revision_time_ms",
                            f"{identifier!r} supersedes {target!r} but was committed earlier",
                        )

    # Directed cycle check on the union graph catches malformed cycles in
    # supersedes/replaced_by; DFS is deterministic.
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> list[str] | None:
        visiting.add(node)
        for neighbour in sorted(edges.get(node, ())):
            if neighbour in visiting:
                return [node, neighbour]
            if neighbour not in visited:
                found = visit(neighbour)
                if found:
                    return [node, *found]
        visiting.remove(node)
        visited.add(node)
        return None

    for node in sorted(edges):
        if node not in visited:
            cycle = visit(node)
            if cycle:
                _add(
                    errors,
                    "LINEAGE_CYCLE",
                    "$.supersedes",
                    "replacement/supersedes graph contains a cycle: " + " -> ".join(cycle),
                )
                break


def _safe_number(value: Any) -> float | None:
    if _numeric(value) and math.isfinite(float(value)):
        return float(value)
    return None


def _interval_bounds(record: Mapping[str, Any]) -> tuple[float | None, float | None]:
    if "start_ms" in record:
        start = _safe_number(record.get("start_ms"))
        end = _safe_number(record.get("end_ms"))
        return start, end
    if "started_at_ms" in record:
        start = _safe_number(record.get("started_at_ms"))
        end = _safe_number(record.get("ended_at_ms"))
        return start, end
    if "valid_from_ms" in record:
        start = _safe_number(record.get("valid_from_ms"))
        end = _safe_number(record.get("valid_to_ms"))
        return start, end
    return None, None


def _check_active_intervals(latest: dict[str, Mapping[str, Any]], errors: list[Violation]) -> None:
    # Binding segments on one device cannot overlap, including open segments.
    bindings: dict[str, list[tuple[float, float | None, str]]] = defaultdict(list)
    for identifier, record in latest.items():
        if record.get("record_type") == "binding_segment":
            start, end = _interval_bounds(record)
            if start is not None:
                bindings[str(record.get("device_id"))].append((start, end, identifier))
    for device_id, spans in bindings.items():
        spans.sort()
        for position in range(1, len(spans)):
            prev_start, prev_end, prev_id = spans[position - 1]
            next_start, _next_end, next_id = spans[position]
            if prev_end is None or next_start < prev_end - 1e-9:
                _add(
                    errors,
                    "BINDING_INTERVAL_OVERLAP",
                    "$",
                    f"binding segments {prev_id!r} and {next_id!r} overlap for device {device_id!r}; a new binding must start at/after the prior end",
                )
    # Clock segments on one device/session may not overlap and sequences unique.
    clocks: dict[tuple[str, str], list[tuple[float, float | None, str, int]]] = defaultdict(list)
    for identifier, record in latest.items():
        if record.get("record_type") == "clock_segment":
            start, end = _interval_bounds(record)
            sequence = record.get("sequence")
            if start is not None and isinstance(sequence, int) and not isinstance(sequence, bool):
                clocks[(str(record.get("session_id")), str(record.get("device_id")))].append(
                    (start, end, identifier, sequence)
                )
    for key, spans in clocks.items():
        spans.sort()
        seen_sequences: set[int] = set()
        for start, end, identifier, sequence in spans:
            if sequence in seen_sequences:
                _add(
                    errors,
                    "CLOCK_SEQUENCE_CONFLICT",
                    "$",
                    f"clock sequence {sequence} is duplicated for device {key[1]!r} in session {key[0]!r}",
                )
            seen_sequences.add(sequence)
        for position in range(1, len(spans)):
            _ps, prev_end, prev_id, _ = spans[position - 1]
            next_start, _, next_id, _ = spans[position]
            if prev_end is None or next_start < prev_end - 1e-9:
                _add(
                    errors,
                    "CLOCK_INTERVAL_OVERLAP",
                    "$",
                    f"clock segments {prev_id!r} and {next_id!r} overlap for device {key[1]!r} in session {key[0]!r}",
                )
    # Containment in the business hierarchy.  This is intentionally only for
    # the latest revision of each id; history may retain an invalid parent.
    for identifier, record in latest.items():
        rtype = record.get("record_type")
        if rtype == "set":
            parent = latest.get(record.get("session_id"))
            if parent is not None and parent.get("record_type") == "session":
                _check_containment(record, parent, errors, f"set {identifier!r} in session")
        elif rtype == "repetition":
            parent = latest.get(record.get("set_id"))
            if parent is not None and parent.get("record_type") == "set":
                _check_containment(record, parent, errors, f"repetition {identifier!r} in set")
        elif rtype == "phase":
            parent = latest.get(record.get("rep_id"))
            if parent is not None and parent.get("record_type") == "repetition":
                _check_containment(record, parent, errors, f"phase {identifier!r} in repetition")


def _check_containment(
    child: Mapping[str, Any],
    parent: Mapping[str, Any],
    errors: list[Violation],
    label: str,
) -> None:
    child_start, child_end = _interval_bounds(child)
    parent_start, parent_end = _interval_bounds(parent)
    if child_start is None or parent_start is None:
        return
    tol = 1e-6
    if child_start < parent_start - tol:
        _add(errors, "INTERVAL_CONTAINMENT", "$", f"{label}: child starts before parent interval")
    if parent_end is not None and child_end is not None and child_end > parent_end + tol:
        _add(errors, "INTERVAL_CONTAINMENT", "$", f"{label}: child ends after parent interval")
    if parent_end is not None and child_start >= parent_end - tol and (child_end or child_start) > parent_end:
        _add(errors, "INTERVAL_CONTAINMENT", "$", f"{label}: child lies at/after a closed parent interval")


def _check_cross_record_semantics(
    items: Sequence[Any],
    latest: dict[str, Mapping[str, Any]],
    by_id: dict[str, list[Mapping[str, Any]]],
    errors: list[Violation],
    *,
    require_references: bool,
) -> None:
    # Device binding, stream and clock consistency.
    for identifier, record in latest.items():
        rtype = record.get("record_type")
        if rtype == "signal_stream":
            binding = latest.get(record.get("binding_segment_id"))
            clock = latest.get(record.get("clock_segment_id"))
            device_id = record.get("device_id")
            if isinstance(binding, Mapping):
                if binding.get("device_id") != device_id or binding.get("session_id") != record.get("session_id"):
                    _add(
                        errors,
                        "STREAM_BINDING_MISMATCH",
                        "$.binding_segment_id",
                        f"signal_stream {identifier!r} device/session does not match its binding",
                    )
            if isinstance(clock, Mapping):
                if clock.get("device_id") != device_id or clock.get("session_id") != record.get("session_id"):
                    _add(
                        errors,
                        "STREAM_CLOCK_MISMATCH",
                        "$.clock_segment_id",
                        f"signal_stream {identifier!r} device/session does not match its clock segment",
                    )
        if rtype in {"signal_slice", "gap"}:
            stream = latest.get(record.get("stream_id"))
            if isinstance(stream, Mapping) and stream.get("clock_segment_id") != record.get("clock_segment_id"):
                _add(
                    errors,
                    "CROSS_CLOCK_STITCH",
                    "$.clock_segment_id",
                    f"{rtype} {identifier!r} claims clock {record.get('clock_segment_id')!r} but stream uses {stream.get('clock_segment_id')!r}; stitching across clock segments is forbidden",
                )
        if rtype == "calibration":
            binding = latest.get(record.get("binding_segment_id"))
            if isinstance(binding, Mapping):
                if binding.get("device_id") != record.get("device_id") or binding.get("session_id") != record.get("session_id"):
                    _add(
                        errors,
                        "CALIBRATION_BINDING_MISMATCH",
                        "$",
                        f"calibration {identifier!r} does not match device/session of its binding",
                    )
        if rtype == "coverage_boundary":
            _check_coverage_boundary(record, latest, errors)
        if rtype == "watermark":
            _check_watermark(record, latest, errors)
        if rtype == "bilateral_group":
            _check_bilateral(record, latest, errors)
        if rtype == "revision_event":
            target = latest.get(record.get("target_id"))
            if isinstance(target, Mapping) and target.get("record_type") != record.get("target_record_type"):
                _add(
                    errors,
                    "REFERENCE_TYPE_MISMATCH",
                    "$.target_record_type",
                    f"target_id {record.get('target_id')!r} is {target.get('record_type')!r}, not {record.get('target_record_type')!r}",
                )
        if rtype == "rest_interval":
            _check_rest_interval(record, latest, errors)

    # Existing confirmed bilateral groups cannot reuse a member (no double count).
    member_groups: dict[str, list[str]] = defaultdict(list)
    group_keys: dict[str, list[str]] = defaultdict(list)
    for identifier, record in latest.items():
        if record.get("record_type") != "bilateral_group" or record.get("status") != "confirmed":
            continue
        for member in record.get("member_ids", []) if isinstance(record.get("member_ids"), list) else []:
            if isinstance(member, str):
                member_groups[member].append(identifier)
        key = record.get("group_event_id")
        if isinstance(key, str):
            group_keys[key].append(identifier)
    for member, groups in member_groups.items():
        if len(groups) > 1:
            _add(
                errors,
                "BILATERAL_MEMBER_CONFLICT",
                "$.member_ids",
                f"member {member!r} is used by multiple confirmed bilateral groups: {sorted(groups)}",
            )
    for key, groups in group_keys.items():
        if len(groups) > 1:
            _add(
                errors,
                "BILATERAL_GROUP_KEY_CONFLICT",
                "$.group_event_id",
                f"group_event_id {key!r} is used by multiple confirmed groups: {sorted(groups)}",
            )


def _check_coverage_boundary(record: Mapping[str, Any], latest: dict[str, Mapping[str, Any]], errors: list[Violation]) -> None:
    stream = latest.get(record.get("stream_id"))
    clock = latest.get(record.get("clock_segment_id"))
    if not isinstance(stream, Mapping):
        return
    if stream.get("clock_segment_id") != record.get("clock_segment_id"):
        _add(
            errors,
            "CROSS_CLOCK_STITCH",
            "$.clock_segment_id",
            f"coverage boundary for stream {record.get('stream_id')!r} uses clock {record.get('clock_segment_id')!r}; stream uses {stream.get('clock_segment_id')!r}",
        )
    if not isinstance(clock, Mapping):
        return
    try:
        expected = coverage_right_ms(
            stream,
            clock,
            first_sample_index=record["first_sample_index"],
            sample_count=record["sample_count"],
        )
    except (KeyError, ValueError, TypeError) as exc:
        _add(errors, "COVERAGE_NOT_COMPUTABLE", "$.coverage_right_ms", f"cannot compute coverage boundary: {exc}")
        return
    if not _same_number(record.get("coverage_right_ms"), expected, 1e-6):
        _add(
            errors,
            "COVERAGE_RIGHT_MISMATCH",
            "$.coverage_right_ms",
            f"coverage_right_ms={record.get('coverage_right_ms')} does not equal the coverage convention {expected} ms (N samples, right edge, mapped after device-time arithmetic)",
        )
    if _numeric(record.get("available_at_ms")) and _numeric(record.get("coverage_right_ms")):
        if record["available_at_ms"] + 1e-6 < record["coverage_right_ms"]:
            _add(
                errors,
                "AVAILABLE_BEFORE_COVERAGE",
                "$.available_at_ms",
                "available_at_ms cannot precede the covered right boundary",
            )


def _check_watermark(record: Mapping[str, Any], latest: dict[str, Mapping[str, Any]], errors: list[Violation]) -> None:
    required_ids = record.get("required_stream_ids", [])
    coverage_ids = record.get("coverage_ids", [])
    if not isinstance(required_ids, list) or not isinstance(coverage_ids, list):
        return
    coverages: list[Mapping[str, Any]] = []
    for coverage_id in coverage_ids:
        coverage = latest.get(coverage_id)
        if isinstance(coverage, Mapping) and coverage.get("record_type") == "coverage_boundary":
            coverages.append(coverage)
    if len(coverages) != len(coverage_ids):
        return  # missing reference is reported elsewhere
    coverage_streams: list[str] = []
    for coverage in coverages:
        stream_id = coverage.get("stream_id")
        if isinstance(stream_id, str):
            coverage_streams.append(stream_id)
        stream = latest.get(stream_id)
        if isinstance(stream, Mapping) and stream.get("session_id") != record.get("session_id"):
            _add(
                errors,
                "WATERMARK_SESSION_MISMATCH",
                "$.coverage_ids",
                f"coverage {coverage.get('id')!r} belongs to session {stream.get('session_id')!r}, not {record.get('session_id')!r}",
            )
    if sorted(coverage_streams) != sorted(required_ids) or len(set(coverage_streams)) != len(coverage_streams):
        _add(
            errors,
            "WATERMARK_COVERAGE_MISMATCH",
            "$.coverage_ids",
            "coverage_ids must contain exactly one coverage boundary for every required_stream_id",
        )
    rights = [coverage.get("coverage_right_ms") for coverage in coverages]
    if rights and all(_numeric(r) for r in rights):
        expected = min(rights)
        if not _same_number(record.get("watermark_ms"), expected, 1e-6):
            _add(
                errors,
                "WATERMARK_VALUE_MISMATCH",
                "$.watermark_ms",
                f"watermark_ms must equal min(coverage_right_ms)={expected}; got {record.get('watermark_ms')}",
            )
    availability = [coverage.get("available_at_ms") for coverage in coverages]
    if availability and all(_numeric(a) for a in availability) and _numeric(record.get("available_at_ms")):
        expected_available = max(availability)
        if record["available_at_ms"] + 1e-6 < expected_available:
            _add(
                errors,
                "WATERMARK_TIME_MISMATCH",
                "$.available_at_ms",
                f"watermark cannot become visible before its latest required coverage ({expected_available})",
            )


def _check_bilateral(record: Mapping[str, Any], latest: dict[str, Mapping[str, Any]], errors: list[Violation]) -> None:
    members = record.get("member_ids", [])
    roles = record.get("member_roles", {})
    if not isinstance(members, list) or not isinstance(roles, Mapping):
        return
    member_records: list[Mapping[str, Any]] = []
    for member in members:
        member_record = latest.get(member)
        if not isinstance(member_record, Mapping):
            return
        if member_record.get("record_type") not in {"candidate", "repetition"}:
            _add(
                errors,
                "BILATERAL_MEMBER_TYPE",
                "$.member_ids",
                f"bilateral member {member!r} must be a candidate or repetition, got {member_record.get('record_type')!r}",
            )
            continue
        member_records.append(member_record)
        expected_side = roles.get(member)
        if member_record.get("side") != expected_side:
            _add(
                errors,
                "BILATERAL_ROLE_MISMATCH",
                "$.member_roles",
                f"member {member!r} has side {member_record.get('side')!r} but member_roles says {expected_side!r}",
            )
    if len(member_records) == 2:
        starts = [_safe_number(m.get("start_ms")) for m in member_records]
        ends = [_safe_number(m.get("end_ms")) for m in member_records]
        if all(v is not None for v in starts + ends):
            if not _same_number(record.get("start_ms"), min(starts), 1e-6) or not _same_number(
                record.get("end_ms"), max(ends), 1e-6
            ):
                _add(
                    errors,
                    "BILATERAL_ENVELOPE_MISMATCH",
                    "$",
                    "bilateral parent envelope must be min(member starts)..max(member ends); member boundaries remain authoritative",
                )


def _check_rest_interval(record: Mapping[str, Any], latest: dict[str, Mapping[str, Any]], errors: list[Violation]) -> None:
    after = latest.get(record.get("after_rep_id"))
    before = latest.get(record.get("before_rep_id")) if record.get("before_rep_id") else None
    if isinstance(after, Mapping) and _numeric(after.get("end_ms")) and _numeric(record.get("start_ms")):
        if record["start_ms"] < after["end_ms"] - 1e-6:
            _add(
                errors,
                "REST_INTERVAL_ORDER",
                "$.start_ms",
                "rest interval starts before the preceding repetition ends",
            )
    if isinstance(before, Mapping) and _numeric(before.get("start_ms")) and _numeric(record.get("end_ms")):
        if record["end_ms"] > before["start_ms"] + 1e-6:
            _add(
                errors,
                "REST_INTERVAL_ORDER",
                "$.end_ms",
                "rest interval ends after the following repetition starts",
            )
    if isinstance(before, Mapping) and _numeric(before.get("start_ms")) and _numeric(record.get("start_ms")):
        if record["start_ms"] > before["start_ms"] + 1e-6:
            _add(errors, "REST_INTERVAL_ORDER", "$.start_ms", "rest interval starts after the following repetition starts")


__all__ = [
    "ARRAY_REFERENCE_FIELDS",
    "RECORD_TYPES",
    "REFERENCE_FIELDS",
    "validate_record",
    "validate_records",
]
