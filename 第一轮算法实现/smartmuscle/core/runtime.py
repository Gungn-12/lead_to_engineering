"""Formal runtime message envelope for A00 dispatch.

This envelope is a transport wrapper, deliberately **not** one of the 30
stored record_type values.  Its ``set_revision`` is a 0-based set/replay
generation; per-record ``revision`` is 1-based and remains an event-record
field.  The envelope carries the A00 dedupe key and the two causal time fields
without turning either into a coverage watermark.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator

from .errors import ContractViolation, ValidationResult, Violation, make_violation
from .schema import CONTRACT_VERSION, JSON_SCHEMA_DIALECT, MAX_SAFE_JSON_INTEGER, SCHEMA_ID


RUNTIME_ENVELOPE_VERSION = CONTRACT_VERSION
TIME_SCALES: tuple[str, ...] = ("T1", "T2", "T3", "T4")
_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$"
_SEMVER = r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$"


def build_runtime_envelope_schema() -> dict[str, Any]:
    """Build the separate JSON Schema for the runtime message envelope."""

    ms = {
        "type": "number",
        "minimum": 0,
        "maximum": MAX_SAFE_JSON_INTEGER,
    }
    string_id = {"type": "string", "minLength": 1, "pattern": _ID_PATTERN}
    nullable_id = {"type": ["string", "null"], "minLength": 1, "pattern": _ID_PATTERN}
    return {
        "$schema": JSON_SCHEMA_DIALECT,
        "$id": f"{SCHEMA_ID}:runtime-envelope",
        "title": "SmartMuscle runtime envelope v1.0.0",
        "description": (
            "Formal replacement for A00's provisional runtime envelope. "
            "`set_revision` (>=0) is a set/replay generation; it is not the "
            "1-based record revision. `available_at_ms` is the visibility "
            "boundary; it is not a coverage watermark."
        ),
        "type": "object",
        "properties": {
            "envelope_version": {"type": "string", "const": RUNTIME_ENVELOPE_VERSION},
            "message_id": {"type": "string", "minLength": 1},
            "kind": {"type": "string", "minLength": 1},
            "time_scale": {"type": "string", "enum": list(TIME_SCALES)},
            "session_id": string_id,
            "set_id": nullable_id,
            "rep_id": nullable_id,
            "set_revision": {"type": "integer", "minimum": 0},
            "event_time_ms": ms,
            "available_at_ms": ms,
            "source_ids": {
                "type": "array",
                "items": string_id,
                "uniqueItems": True,
            },
            "dedupe_key": {"type": "string", "minLength": 1},
            "task": {"type": ["string", "null"], "minLength": 1},
            "payload": {"type": "object"},
            "reference_snapshot": {"type": ["object", "null"]},
        },
        "required": [
            "envelope_version",
            "kind",
            "time_scale",
            "session_id",
            "set_revision",
            "event_time_ms",
            "available_at_ms",
            "source_ids",
            "dedupe_key",
            "payload",
        ],
        "additionalProperties": False,
    }


def runtime_envelope_schema_path() -> Path:
    return (
        Path(__file__).resolve().parents[2]
        / "contracts"
        / "v1"
        / "schema"
        / "runtime_envelope.schema.json"
    )


def write_runtime_envelope_schema(path: str | Path | None = None) -> Path:
    destination = Path(path) if path is not None else runtime_envelope_schema_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(build_runtime_envelope_schema(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return destination


def load_runtime_envelope_schema() -> dict[str, Any]:
    with runtime_envelope_schema_path().open("r", encoding="utf-8") as handle:
        return json.load(handle)


_ENVELOPE_VALIDATOR = Draft202012Validator(load_runtime_envelope_schema())


def _path_join(path: str, key: str | int) -> str:
    if isinstance(key, int):
        return f"{path}[{key}]"
    return f"{path}.{key}" if key.isidentifier() else f"{path}[{key!r}]"


def _finite_errors(value: Any, path: str = "$") -> list[Violation]:
    errors: list[Violation] = []
    if isinstance(value, Mapping):
        for key, child in value.items():
            if isinstance(key, str):
                errors.extend(_finite_errors(child, _path_join(path, key)))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            errors.extend(_finite_errors(child, _path_join(path, index)))
    elif isinstance(value, float) and not math.isfinite(value):
        errors.append(
            make_violation(
                "NON_FINITE_NUMBER",
                path,
                f"numeric value {value!r} is not finite",
            )
        )
    return errors


def _schema_errors(envelope: Mapping[str, Any]) -> list[Violation]:
    errors: list[Violation] = []
    for error in _ENVELOPE_VALIDATOR.iter_errors(envelope):
        path = "$"
        for part in error.absolute_path:
            path = _path_join(path, part)
        errors.append(
            make_violation("SCHEMA_" + str(error.validator).upper(), path, error.message)
        )
    return errors


def validate_runtime_envelope(
    envelope: Mapping[str, Any] | Any,
    *,
    expected_time_scale: str | None = None,
    raise_on_error: bool = False,
) -> ValidationResult:
    """Validate one formal A00 runtime envelope.

    The return type is ``ValidationResult`` with ``record_type`` set to the
    pseudo-type ``"runtime_envelope"``.  ``expected_time_scale`` asserts the
    entry's allowed scale (T1 for process_stream, T4 for session/set/recompute
    entry); mismatch gets ``ENVELOPE_TIME_SCALE_MISMATCH``.  ``available_at_ms``
    must not precede ``event_time_ms``.  This function does not dedupe, dispatch
    or choose a coverage watermark.
    """

    if not isinstance(envelope, Mapping):
        violation = make_violation(
            "ENVELOPE_NOT_OBJECT", "$", "runtime envelope must be a JSON object"
        )
        result = ValidationResult(False, "runtime_envelope", (violation,), 1)
        if raise_on_error:
            raise ContractViolation(result.errors, record_type="runtime_envelope")
        return result
    errors = _finite_errors(envelope)
    errors.extend(_schema_errors(envelope))
    if expected_time_scale is not None:
        if expected_time_scale not in TIME_SCALES:
            errors.append(
                make_violation(
                    "INVALID_TIME_SCALE",
                    "$",
                    f"expected_time_scale must be one of {TIME_SCALES}, got {expected_time_scale!r}",
                )
            )
        elif envelope.get("time_scale") != expected_time_scale:
            errors.append(
                make_violation(
                    "ENVELOPE_TIME_SCALE_MISMATCH",
                    "$.time_scale",
                    f"this entry requires time_scale={expected_time_scale!r}, got {envelope.get('time_scale')!r}",
                )
            )
    event_time = envelope.get("event_time_ms")
    available = envelope.get("available_at_ms")
    if (
        isinstance(event_time, (int, float))
        and not isinstance(event_time, bool)
        and isinstance(available, (int, float))
        and not isinstance(available, bool)
        and available < event_time
    ):
        errors.append(
            make_violation(
                "AVAILABLE_BEFORE_EVENT",
                "$.available_at_ms",
                f"available_at_ms={available} is before event_time_ms={event_time}",
            )
        )
    result = ValidationResult(
        valid=not errors,
        record_type="runtime_envelope",
        errors=tuple(errors),
        checked_records=1,
    )
    if raise_on_error and not result.valid:
        raise ContractViolation(result.errors, record_type="runtime_envelope")
    return result


def to_envelope_json(
    envelope: Mapping[str, Any],
    *,
    indent: int | None = None,
    validate: bool = True,
) -> str:
    if validate:
        validate_runtime_envelope(envelope, raise_on_error=True)
    return json.dumps(
        envelope,
        ensure_ascii=False,
        allow_nan=False,
        indent=indent,
        separators=None if indent is not None else (",", ":"),
    )


def envelope_from_json(
    payload: str | bytes | bytearray,
    *,
    expected_time_scale: str | None = None,
    validate: bool = True,
) -> dict[str, Any]:
    def reject(token: str) -> Any:
        raise ValueError(f"non-finite JSON constant {token}")

    try:
        parsed = json.loads(payload, parse_constant=reject)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ContractViolation(
            make_violation("INVALID_JSON", "$", str(exc)),
            message=f"invalid runtime envelope JSON: {exc}",
        ) from exc
    if validate:
        validate_runtime_envelope(
            parsed, expected_time_scale=expected_time_scale, raise_on_error=True
        )
    return parsed


__all__ = [
    "RUNTIME_ENVELOPE_VERSION",
    "TIME_SCALES",
    "build_runtime_envelope_schema",
    "envelope_from_json",
    "load_runtime_envelope_schema",
    "runtime_envelope_schema_path",
    "to_envelope_json",
    "validate_runtime_envelope",
    "write_runtime_envelope_schema",
]
