"""Model-manifest compatibility checks for A17 and downstream evaluators."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .errors import CompatibilityResult, Violation, make_violation
from .validation import validate_record


# These are the fields that identify a feature path.  A caller such as A17
# passes the exact expected values from its bundled contract; the helper never
# guesses or silently falls back to another historical profile.
COMPATIBILITY_FIELDS: tuple[str, ...] = (
    "model_id",
    "model_version",
    "model_kind",
    "runtime",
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
)


def check_model_compatibility(
    manifest: Mapping[str, Any],
    requirement: Mapping[str, Any] | Sequence[tuple[str, Any]] | None = None,
) -> CompatibilityResult:
    """Validate a model manifest and compare it with a required feature contract.

    ``requirement`` is an explicit mapping of manifest fields to expected
    values (for example ``{"feature_version": "1.0.0", "feature_scope":
    "whole_session", "mdf_profile": "welch_v04"}``).  Every supplied key must
    exist and match exactly; lists such as ``band_hz`` compare by value.  A
    missing required field and a wrong value produce distinct stable codes.
    With ``requirement=None`` only manifest validity/profile coherence is
    checked.  No compatibility fallback is attempted; callers must reject the
    path when this result is false and record the returned issues.
    """

    validation = validate_record(manifest, record_type="model_manifest")
    if not validation.valid:
        return CompatibilityResult(False, validation.errors)
    if requirement is None:
        return CompatibilityResult(True, ())

    if isinstance(requirement, Mapping):
        pairs = list(requirement.items())
    else:
        try:
            pairs = list(requirement)
        except TypeError:
            return CompatibilityResult(
                True,
                (
                    make_violation(
                        "INVALID_COMPATIBILITY_REQUIREMENT",
                        "$",
                        "requirement must be a mapping or a sequence of (field, expected) pairs",
                    ),
                ),
            )

    issues: list[Violation] = []
    for field, expected in pairs:
        if not isinstance(field, str) or not field:
            issues.append(
                make_violation("INVALID_COMPATIBILITY_REQUIREMENT", "$", "requirement field must be a non-empty string")
            )
            continue
        actual = manifest.get(field, None)
        if field not in manifest:
            issues.append(
                make_violation(
                    "MODEL_FIELD_MISSING",
                    f"$.{field}",
                    f"manifest does not provide required compatibility field {field!r}",
                )
            )
            continue
        if actual != expected:
            issues.append(
                make_violation(
                    "MODEL_FIELD_MISMATCH",
                    f"$.{field}",
                    f"manifest {field!r}={actual!r} does not match required {expected!r}; reject this model path",
                )
            )
    return CompatibilityResult(not issues, tuple(issues))


__all__ = ["COMPATIBILITY_FIELDS", "check_model_compatibility"]
