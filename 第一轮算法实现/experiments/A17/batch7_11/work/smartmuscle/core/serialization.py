"""Strict JSON serialization for contract v1 records."""

from __future__ import annotations

import json
from typing import Any, Mapping

from .errors import ContractViolation, make_violation
from .validation import validate_record


class _NonFiniteConstant(ValueError):
    pass


def _reject_constant(token: str) -> Any:
    raise _NonFiniteConstant(f"non-finite JSON constant {token}")


def to_json(
    record: Mapping[str, Any],
    *,
    indent: int | None = None,
    sort_keys: bool = False,
    validate: bool = True,
) -> str:
    """Serialize one record to strict JSON.

    With the default ``validate=True`` the record first passes
    ``validate_record`` and any violation raises ``ContractViolation``.
    ``allow_nan=False`` is always passed to the encoder.  Integers and numeric
    enum members retain their wire value; device-microsecond fields stay
    decimal strings (see VERSIONING.md for the JS-safe representation).
    """

    if validate:
        result = validate_record(record, raise_on_error=True)
        if not result.valid:  # pragma: no cover - raise_on_error covers this
            raise ContractViolation(result.errors)
    return json.dumps(
        record,
        ensure_ascii=False,
        allow_nan=False,
        indent=indent,
        sort_keys=sort_keys,
        separators=None if indent is not None else (",", ":"),
    )


def from_json(
    payload: str | bytes | bytearray,
    *,
    expected_type: str | None = None,
    validate: bool = True,
) -> dict[str, Any]:
    """Parse strict JSON into a record mapping.

    ``NaN``/``Infinity`` tokens are rejected during parsing even when
    ``validate=False``; overflowed numeric literals such as ``1e400`` become
    infinity and are rejected by the finite-number scan in ``validate_record``.
    ``expected_type`` asserts the record's ``record_type``.  Invalid input
    raises ``ContractViolation``; no partial or repaired record is returned.
    """

    try:
        parsed = json.loads(payload, parse_constant=_reject_constant)
    except _NonFiniteConstant as exc:
        raise ContractViolation(
            make_violation("NON_FINITE_NUMBER", "$", str(exc)),
            message=f"non-finite JSON number is not allowed: {exc}",
        ) from exc
    except (json.JSONDecodeError, ValueError) as exc:
        raise ContractViolation(
            make_violation("INVALID_JSON", "$", str(exc)),
            message=f"invalid contract JSON: {exc}",
        ) from exc
    if not isinstance(parsed, dict):
        raise ContractViolation(
            make_violation("RECORD_NOT_OBJECT", "$", "a contract JSON text must decode to an object"),
            message="contract JSON must contain one object, not a list/primitive",
        )
    if validate:
        result = validate_record(parsed, record_type=expected_type, raise_on_error=True)
        if not result.valid:  # pragma: no cover
            raise ContractViolation(result.errors, record_type=result.record_type)
    elif expected_type is not None and parsed.get("record_type") != expected_type:
        raise ContractViolation(
            make_violation(
                "RECORD_TYPE_MISMATCH",
                "$.record_type",
                f"expected record_type={expected_type!r}, got {parsed.get('record_type')!r}",
            ),
            record_type=expected_type,
        )
    return parsed


__all__ = ["from_json", "to_json"]
