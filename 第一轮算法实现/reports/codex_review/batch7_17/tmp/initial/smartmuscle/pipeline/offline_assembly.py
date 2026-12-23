"""Explicit, offline-only A00 assembly for one no-scale session.

This is intentionally separate from the default ``bootstrap`` pipeline and
from the read-only ``candidate_assembly`` declaration.  It registers real
ModuleBinding adapters for a *partial* chain that is executable on saved,
single-session, single-side, continuous-clock (or explicitly verified positive
jump) data:

    A02 load -> A08 causal detection -> A09 repetition ledger -> A10 classify
             -> A11 phase candidates/resolution

The chain stops at A11.  A04/A05/A06/A13/A14/A15/A16/A17 remain blocked and
their reasons are preserved in the configuration/result.  Nothing here is a
production dispatcher, a JS takeover, an external prompt sender or an A19
adapter.  Existing ``build_pipeline()`` and ``candidate_assembly`` stay
unchanged (including candidate.ready=False/dispatch_enabled=False).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from functools import lru_cache
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .config import PROJECT_ROOT, RuntimeConfig
from .diagnostics import DiagnosticsReport, build_diagnostics
from .errors import SmartMuscleError
from .models import EvidenceKind, InvocationContext, ModuleBinding, ModuleSpec, TimeScale
from .registry import Registry

OFFLINE_ASSEMBLY_SCHEMA_VERSION = "a00.offline_assembly_config.v1"
DEFAULT_OFFLINE_ASSEMBLY_CONFIG = PROJECT_ROOT / "configs" / "runtime" / "no_scale_offline.v1.json"

OFFLINE_STAGE_ORDER = (
    "a00.offline.a02_input",
    "a00.offline.a08_detection",
    "a00.offline.a09_events",
    "a00.offline.a10_classification",
    "a00.offline.a11_phase",
)


class OfflineAssemblyError(SmartMuscleError):
    """A candidate offline run violates the explicit single-session boundary."""


class OfflineInputError(OfflineAssemblyError):
    """Input clock/source/order was rejected before touching downstream state."""


def _mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise OfflineAssemblyError(f"{label} must be a mapping")
    return value


def _validate_offline_config(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise OfflineAssemblyError("offline assembly config must be an object")
    if raw.get("schema_version") != OFFLINE_ASSEMBLY_SCHEMA_VERSION:
        raise OfflineAssemblyError("unsupported offline assembly config schema_version")
    if raw.get("contract_version") != "1.0.0":
        raise OfflineAssemblyError("offline assembly config must target contract 1.0.0")
    for key in ("offline_only",):
        if raw.get(key) is not True:
            raise OfflineAssemblyError(f"offline assembly config requires {key}=true")
    for key in ("production_dispatch", "production_takeover", "external_prompt_delivery",
                "audio_output", "app_write", "a19_included"):
        if raw.get(key) is not False:
            raise OfflineAssemblyError(f"offline assembly config requires {key}=false")
    if raw.get("single_session_only") is not True:
        raise OfflineAssemblyError("offline assembly config requires single_session_only=true")
    if raw.get("pairing_mode") != "single_side_only":
        raise OfflineAssemblyError("offline assembly config only permits single_side_only")
    if raw.get("side") not in ("left", "right"):
        raise OfflineAssemblyError("offline assembly config side must be left or right")
    clock = _mapping(raw.get("clock"), "clock")
    if not clock.get("allow_continuous"):
        raise OfflineAssemblyError("offline assembly requires allow_continuous clock")
    tasks = _mapping(raw.get("runtime_tasks"), "runtime_tasks")
    if tasks.get("schema_version") != "runtime.v1":
        raise OfflineAssemblyError("runtime_tasks must use runtime.v1")
    # Validate task config with the unchanged runtime parser before any dispatch.
    RuntimeConfig.from_mapping(tasks)
    for key in ("detector", "classification", "phase", "blocked_nodes"):
        if key not in raw:
            raise OfflineAssemblyError(f"offline assembly config is missing {key}")
    return dict(raw)



def load_offline_assembly_config(
    path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Load the explicit offline-only config and reject production scope."""

    source = DEFAULT_OFFLINE_ASSEMBLY_CONFIG if path is None else Path(path)
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise OfflineAssemblyError(f"cannot load offline assembly config {source}: {exc}") from exc
    return _validate_offline_config(raw)


_SESSION_ENTRY_FIELDS = (
    "session_id", "subject", "exercise", "emg_file", "imu_file", "flex_file",
    "raw_emg", "raw_imu", "raw_flex", "device_reencoded", "replay",
)


@lru_cache(maxsize=1)
def _trusted_manifest_entries() -> tuple[Any, ...]:
    # A03's manifest is the trusted source-list of business ids and source
    # bindings.  It is imported lazily so pipeline import does not touch data.
    import datasets
    return tuple(datasets.build_manifest().sessions)


def _manifest_reference() -> dict[str, Any]:
    import datasets
    manifest = datasets.build_manifest()
    return {"source": "datasets.build_manifest()", "module_version": manifest.module_version,
            "manifest_digest": manifest.manifest_digest, "source_sha256": manifest.source_sha256}


def _trusted_manifest_entry(session_id: Any) -> Any | None:
    if not isinstance(session_id, str):
        return None
    return next((item for item in _trusted_manifest_entries()
                 if getattr(item, "session_id", None) == session_id), None)


def _resolved_path(value: Any) -> str | None:
    return None if value is None else str(Path(str(value)).resolve())


def validate_manifest_entry(entry: Any) -> dict[str, Any]:
    """Bind the caller entry to the trusted manifest and its actual paths.

    Both the relative manifest fields and the *resolved* session source paths
    are checked.  A replacement sessions_dir (even with same-named copied
    SIM01 CSV files) or a symlink resolving to another session is rejected.
    The loader subsequently uses only the canonical manifest entry's source.
    """

    canonical = _trusted_manifest_entry(getattr(entry, "session_id", None))
    if canonical is None:
        raise OfflineInputError("A03 business session_id is not in the trusted manifest")
    mismatches = [name for name in _SESSION_ENTRY_FIELDS
                  if getattr(entry, name, None) != getattr(canonical, name, None)]
    if mismatches:
        raise OfflineInputError(
            "A03 manifest binding mismatch: " + ", ".join(mismatches)
            + "; refusing before A02/A08/A09 state"
        )
    try:
        entry_source = entry.session_source()
        canonical_source = canonical.session_source()
    except Exception as exc:  # defensive: bad caller object/path resolution is input error
        raise OfflineInputError(f"A03 source path resolution failed: {exc}") from exc
    path_mismatches = []
    for key in ("raw_emg", "raw_imu", "raw_flex", "device_reencoded", "replay"):
        if _resolved_path(getattr(entry_source, key, None)) != _resolved_path(
            getattr(canonical_source, key, None)
        ):
            path_mismatches.append(key)
    for key in ("sessions_dir", "data_root"):
        if _resolved_path(getattr(entry, key, None)) != _resolved_path(getattr(canonical, key, None)):
            path_mismatches.append(key)
    if path_mismatches:
        raise OfflineInputError(
            "A03 manifest binding mismatch: resolved_source_paths("
            + ", ".join(path_mismatches)
            + "); refusing before A02/A08/A09 state"
        )
    paths = [Path(str(getattr(canonical_source, name))) for name in ("raw_emg", "raw_imu", "raw_flex")]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise OfflineInputError("trusted manifest source file missing: " + ", ".join(missing))
    alias = f"{canonical.subject}:{canonical.exercise}"
    return {
        "session_id": canonical.session_id, "subject": canonical.subject,
        "exercise": canonical.exercise, "expected_a02_alias": alias,
        "source_paths": [str(path) for path in paths],
        "resolved_source_paths": {
            "raw_emg": str(canonical_source.raw_emg), "raw_imu": str(canonical_source.raw_imu),
            "raw_flex": str(canonical_source.raw_flex),
            "sessions_dir": _resolved_path(canonical.sessions_dir),
            "data_root": _resolved_path(canonical.data_root),
        },
        "trusted_load_source": "canonical datasets.build_manifest() entry",
        "manifest": _manifest_reference(),
    }


def _finite_number(value: Any) -> float | None:
    """Convert to a finite float without letting NaN comparisons/div-zero leak."""

    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _clock_array(stream: Any, channel: str) -> list[float]:
    raw = getattr(stream, "t_session_ms", None)
    if raw is None:
        raise OfflineInputError(f"{channel}: stream has no t_session_ms")
    try:
        return [float(x) for x in raw]
    except (TypeError, ValueError, OverflowError) as exc:
        raise OfflineInputError(
            f"{channel}: t_session_ms contains a non-numeric/missing value"
        ) from exc


def validate_offline_clock(
    streams: Mapping[str, Any],
    *,
    allow_verified_positive_jump: bool = False,
    verified_positive_jumps_ms: Iterable[float] = (),
) -> dict[str, Any]:
    """Check one continuous segment (or explicitly declared positive jumps).

    A negative delta (rollback/overlap) or an undeclared positive gap is
    rejected before any downstream state exists.  The returned summary keeps
    the actual nominal period and first/last sample times.
    """

    allowed = sorted({float(x) for x in verified_positive_jumps_ms})
    channels: dict[str, Any] = {}
    mode = "continuous"
    for channel in sorted(streams):
        stream = streams[channel]
        times = _clock_array(stream, channel)
        if len(times) < 2:
            raise OfflineInputError(f"{channel}: too few samples for clock validation")
        if not all(math.isfinite(value) for value in times):
            raise OfflineInputError(f"{channel}: non-finite sample time")
        raw_rate = getattr(stream, "sample_rate_hz", None)
        try:
            rate = float(raw_rate)
        except (TypeError, ValueError, OverflowError) as exc:
            raise OfflineInputError(
                f"{channel}: sample_rate_hz {raw_rate!r} is not a finite positive number"
            ) from exc
        if not math.isfinite(rate) or rate <= 0.0:
            raise OfflineInputError(
                f"{channel}: sample_rate_hz {raw_rate!r} is not a finite positive number"
            )
        dt_nominal = 1000.0 / rate
        deltas = [round(times[i + 1] - times[i], 9) for i in range(len(times) - 1)]
        if any(dt <= 0.0 for dt in deltas):
            raise OfflineInputError(f"{channel}: non-positive_time_step / rollback_or_overlap")
        # Validate *every* step, not just the large one: a declared 100 ms
        # jump must not hide a trailing 1 ms short step at 100 Hz.
        jump_details = []
        for i, dt in enumerate(deltas):
            if abs(dt - dt_nominal) <= 1e-6:
                continue
            if dt > dt_nominal:
                if not allow_verified_positive_jump:
                    raise OfflineInputError(f"{channel}: positive jump not allowed")
                if not any(abs(dt - value) <= 1e-6 for value in allowed):
                    raise OfflineInputError(
                        f"{channel}: positive jump {dt} ms lacks an explicit verification marker"
                    )
                jump_details.append({"before_ms": times[i], "after_ms": times[i + 1], "delta_ms": dt})
                mode = "verified_positive_jump"
            else:
                raise OfflineInputError(
                    f"{channel}: irregular grid step {dt} ms at index {i+1}; short step rejected"
                )
        channels[channel] = {
            "n_samples": len(times),
            "sample_rate_hz": rate,
            "nominal_dt_ms": dt_nominal,
            "first_ms": times[0],
            "last_ms": times[-1],
            "n_positive_jumps": len(jump_details),
            "positive_jumps": jump_details,
        }
    return {"mode": mode, "channels": channels, "verified_positive_jumps_ms": allowed}


def assess_magnetic_validity(
    imu_stream: Any, *, start_ms: float | None = None, end_ms: float | None = None,
) -> dict[str, Any]:
    """Return traceable per-action magnetometer evidence for A10 BP/SP routing.

    With ``start_ms/end_ms`` the window mirrors A10's actual IMU slice
    ``ceil(start_ms/10):ceil(end_ms/10)`` (end exclusive) and verifies the
    actual ``t_session_ms`` rows match that half-open window.  Every sample in
    the window must be finite and non-zero in all three magnetometer axes; a
    whole-session nonzero somewhere else cannot authorize a local action.
    Without a window, the same evidence is computed for the full stream (used
    by the explicit whole-session diagnostic/test only).
    """

    values = np.asarray(getattr(imu_stream, "values", ()), dtype=float)
    names = tuple(getattr(imu_stream, "axis_names", ()) or ())
    stream_id = str(getattr(imu_stream, "stream_id", "") or "")
    n = int(values.shape[0]) if values.ndim == 2 else 0
    axes_ok = (values.ndim == 2 and values.shape[1] >= 9
               and names[-3:] == ("mx_uT", "my_uT", "mz_uT"))
    whole = start_ms is None and end_ms is None
    evidence: dict[str, Any] = {
        "source_stream_id": stream_id, "axis_names": list(names),
        "axis_count": int(values.shape[1]) if values.ndim == 2 else None,
        "axis_labels_ok": bool(axes_ok), "valid": False, "reason": None,
        "window_scope": "whole_session_control" if whole else "action_actual_window",
        "window": {"start_ms": start_ms, "end_ms": end_ms, "a10_row_range": None,
                   "first_sample_ms": None, "last_sample_ms": None, "time_grid_matches": None},
        "sample_rows": 0,
    }
    if not axes_ok or values.ndim != 2 or values.shape[1] < 9:
        evidence["reason"] = "magnetic_axes_or_labels_missing"
        return evidence
    if not whole and (start_ms is None or end_ms is None):
        evidence["reason"] = "incomplete_action_window"
        return evidence
    if whole:
        lo, hi = 0, n
    else:
        try:
            a, b = float(start_ms), float(end_ms)
        except (TypeError, ValueError):
            evidence["reason"] = "invalid_action_window"
            return evidence
        if not (math.isfinite(a) and math.isfinite(b) and 0 <= a < b):
            evidence["reason"] = "invalid_action_window"
            return evidence
        lo = int(math.ceil(a / 10.0))  # mirrors A10 features.extract_features IMU slice
        hi = int(math.ceil(b / 10.0))
        if lo < 0 or hi > n or hi <= lo:
            evidence["reason"] = "action_window_out_of_bounds"
            evidence["window"]["a10_row_range"] = [lo, hi]
            return evidence
    if n == 0:
        evidence["reason"] = "empty_magnetic_window"
        return evidence
    times = np.asarray(getattr(imu_stream, "t_session_ms", ()), dtype=float)
    if len(times) != n:
        evidence["reason"] = "timestamp_length_mismatch"
        return evidence
    window_times = times[lo:hi]
    mag = values[lo:hi, 6:9].copy()
    # Compare the index slice A10 will use with a real timestamp filter.
    if whole:
        time_grid_matches = bool(np.all(np.isfinite(times)))
    else:
        time_rows = np.flatnonzero((times >= float(start_ms)) & (times < float(end_ms)))
        time_grid_matches = bool(np.array_equal(time_rows, np.arange(lo, hi)))
    evidence["window"].update({
        "a10_row_range": [int(lo), int(hi)],
        "first_sample_ms": float(window_times[0]) if len(window_times) else None,
        "last_sample_ms": float(window_times[-1]) if len(window_times) else None,
        "time_grid_matches": time_grid_matches,
    })
    evidence["sample_rows"] = int(hi - lo)
    finite = bool(np.isfinite(mag).all())
    norm = np.sqrt(np.sum(mag * mag, axis=1))
    nonzero = int(np.count_nonzero(norm > 0.0)) if finite else 0
    evidence.update({
        "finite": finite, "nonzero_norm_samples": nonzero,
        "zero_norm_samples": int((hi - lo) - nonzero),
        "norm_median_uT": float(np.median(norm)) if finite and len(norm) else None,
        "norm_max_uT": float(np.max(norm)) if finite and len(norm) else None,
        "mag_sha256": hashlib.sha256(np.ascontiguousarray(mag).tobytes()).hexdigest(),
    })
    if not stream_id:
        evidence["reason"] = "magnetic_provenance_missing"
    elif not time_grid_matches:
        evidence["reason"] = "imu_window_time_grid_mismatch"
    elif not finite:
        evidence["reason"] = "magnetic_axis_nonfinite"
    elif nonzero == 0:
        evidence["reason"] = "magnetic_axis_all_zero"
    elif nonzero != (hi - lo):
        evidence["reason"] = "magnetic_axis_zero_samples"
    else:
        evidence["valid"] = True
    return evidence


def validate_channel_alignment(loaded: Any) -> dict[str, Any]:
    """Check native rates, common origin and coverage before A08 numeric slicing.

    The CSV entry accepts only the engineering-native zero-origin grids
    EMG 500 Hz / IMU 100 Hz / FLEX 50 Hz.  Each declared rate must equal the
    native rate and the actual t_session_ms steps; coverage right/available
    times and counts must be finite and agree with the timestamps.  A NaN or
    a zero rate must become OfflineInputError, never pass a comparison or
    trigger a ZeroDivisionError.  A10's IMU slice assumes this zero-origin grid;
    an unsupported alignment is rejected rather than silently re-zeroed.
    """

    from smartmuscle.acquisition.loader import CSV_NOMINAL_FS_HZ

    streams = getattr(loaded, "streams", None) or {}
    coverage = getattr(loaded, "coverage", None) or {}
    channels: dict[str, Any] = {}
    issues: list[str] = []
    for name in ("emg", "imu", "flex"):
        expected_rate = float(CSV_NOMINAL_FS_HZ[name])
        if name not in streams:
            issues.append(f"{name}: missing stream")
            continue
        stream = streams[name]
        info: dict[str, Any] = {"expected_sample_rate_hz": expected_rate}
        channels[name] = info
        raw_rate = getattr(stream, "sample_rate_hz", None)
        try:
            rate = float(raw_rate)
        except (TypeError, ValueError, OverflowError):
            issues.append(f"{name}: sample_rate_hz {raw_rate!r} is not a finite positive number")
            rate = None
        if rate is not None and (not math.isfinite(rate) or rate <= 0.0):
            issues.append(f"{name}: sample_rate_hz {raw_rate!r} is not a finite positive number")
            rate = None
        if rate is not None and abs(rate - expected_rate) > 1e-6 * expected_rate:
            issues.append(
                f"{name}: declared sample_rate_hz {rate!r} != native {expected_rate!r} Hz"
            )
        if rate is not None and math.isfinite(rate) and rate > 0.0:
            info["sample_rate_hz"] = rate
        info["nominal_dt_ms"] = 1000.0 / expected_rate

        raw_times = getattr(stream, "t_session_ms", None)
        try:
            times = [float(x) for x in raw_times]
        except (TypeError, ValueError, OverflowError):
            issues.append(f"{name}: t_session_ms contains a non-numeric/missing value")
            continue
        sample_count = len(times)
        info["sample_count"] = sample_count
        try:
            value_count = len(stream.values)
        except (AttributeError, TypeError):
            value_count = None
        info["value_count"] = value_count
        if value_count is None or value_count != sample_count:
            issues.append(
                f"{name}: values length {value_count!r} != t_session_ms sample_count {sample_count}"
            )
        if sample_count < 2:
            issues.append(f"{name}: empty or too-few t_session_ms samples ({sample_count})")
            continue
        if not all(math.isfinite(value) for value in times):
            issues.append(f"{name}: t_session_ms contains non-finite values")
            continue
        first, last = times[0], times[-1]
        expected_dt = 1000.0 / expected_rate
        step_bad = None
        for i in range(1, sample_count):
            delta = times[i] - times[i - 1]
            if abs(delta - expected_dt) > 1e-6:
                step_bad = (i, delta)
                break
        if step_bad is not None:
            issues.append(
                f"{name}: t_session_ms actual step {step_bad[1]} ms at index {step_bad[0]} "
                f"!= native {expected_dt} ms"
            )
        derived_right = last + expected_dt if math.isfinite(last) else None
        info.update({
            "first_ms": first, "last_ms": last,
            "derived_coverage_right_ms": derived_right,
        })
        if abs(first) > 1e-6:
            issues.append(f"{name}: channel origin {first} ms is not the common zero origin")

        boundary = coverage.get(name) if isinstance(coverage, Mapping) else None
        if boundary is None:
            issues.append(f"{name}: missing coverage boundary")
            continue

        def boundary_value(key: str) -> Any:
            if isinstance(boundary, Mapping):
                return boundary.get(key)
            return getattr(boundary, key, None)

        raw_right = boundary_value("coverage_right_ms")
        raw_available = boundary_value("available_at_ms")
        raw_count = boundary_value("sample_count")
        raw_first_index = boundary_value("first_sample_index")
        cov_right = _finite_number(raw_right)
        cov_available = _finite_number(raw_available)
        cov_count_float = _finite_number(raw_count)
        cov_first_index = _finite_number(raw_first_index)
        info.update({"coverage_right_ms": raw_right, "available_at_ms": raw_available,
                     "coverage_sample_count": raw_count,
                     "coverage_first_sample_index": raw_first_index})
        if cov_right is None:
            issues.append(f"{name}: coverage_right_ms {raw_right!r} is not finite numeric")
        if cov_available is None:
            issues.append(f"{name}: available_at_ms {raw_available!r} is not finite numeric")
        if cov_count_float is None or not cov_count_float.is_integer():
            issues.append(f"{name}: coverage sample_count {raw_count!r} is not finite integer")
        elif int(cov_count_float) != sample_count:
            issues.append(f"{name}: coverage sample_count {raw_count} != actual {sample_count}")
        if cov_first_index is None or not cov_first_index.is_integer():
            issues.append(f"{name}: coverage first_sample_index {raw_first_index!r} is not finite integer")
        elif int(cov_first_index) != 0:
            issues.append(f"{name}: coverage first_sample_index {raw_first_index} != 0")

        if cov_right is None or not math.isfinite(cov_right) or not math.isfinite(derived_right):
            # The explicit non-finite issue above is the reason; do not do a
            # NaN comparison that would silently pass.
            pass
        elif abs(cov_right - derived_right) > 1e-6:
            issues.append(
                f"{name}: coverage_right {cov_right!r} != derived actual end {derived_right}"
            )
        if cov_right is not None and math.isfinite(cov_right) and cov_right <= 0.0:
            issues.append(f"{name}: coverage_right_ms {cov_right!r} is not positive")
        if (cov_available is not None and cov_right is not None
                and math.isfinite(cov_available) and math.isfinite(cov_right)
                and abs(cov_available - cov_right) > 1e-6):
            issues.append(
                f"{name}: available_at_ms {cov_available!r} != coverage_right {cov_right!r}"
            )
        if cov_right is not None and math.isfinite(cov_right) and cov_right > 0.0:
            expected_count = cov_right * expected_rate / 1000.0
            if not math.isfinite(expected_count) or int(round(expected_count)) != sample_count:
                issues.append(
                    f"{name}: sample_count {sample_count} != coverage_right*native_rate "
                    f"({expected_count!r})"
                )

    origins = {round(c["first_ms"], 6) for c in channels.values()
               if "first_ms" in c and math.isfinite(c["first_ms"])}
    rights = {round(c["derived_coverage_right_ms"], 6) for c in channels.values()
              if c.get("derived_coverage_right_ms") is not None
              and math.isfinite(c["derived_coverage_right_ms"])}
    if len(origins) > 1:
        issues.append("channel origins differ: " + str({k: v.get("first_ms") for k, v in channels.items()}))
    if len(rights) > 1:
        issues.append("channel coverage rights differ: " + str(
            {k: v.get("derived_coverage_right_ms") for k, v in channels.items()}))
    out = {
        "valid": not issues, "issues": issues,
        "ready_for_a08": not issues,
        "native_sample_rates_hz": {"emg": 500.0, "imu": 100.0, "flex": 50.0},
        "common_origin_ms": next(iter(origins)) if len(origins) == 1 else None,
        "common_coverage_right_ms": next(iter(rights)) if len(rights) == 1 else None,
        "origin_rule": "all channels must share native zero origin",
        "coverage_rule": "derived last+dt, coverage_right_ms and available_at_ms must agree across channels",
        "channels": channels,
    }
    if issues:
        raise OfflineInputError(
            "channel alignment unsupported: " + "; ".join(issues)
            + "; refusing before A08/A09 (no numeric-only re-zeroing)"
        )
    return out

def _candidate_fingerprint(candidate: Mapping[str, Any]) -> str:
    fields = (
        "candidate_id", "mode", "profile", "start_ms", "end_ms", "score",
        "status", "available_at_ms", "event_time_ms", "source_ids",
    )
    return hashlib.sha256(
        json.dumps({k: candidate.get(k) for k in fields}, sort_keys=True,
                   ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def validate_detector_candidates(
    candidates: Sequence[Mapping[str, Any]], *, session_id: str, mode: str, side: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Reject source/order ambiguity and add only the bound side/session metadata.

    Duplicate identical candidate IDs are ignored (idempotent); a same-number
    mixed-mode conflict or a different cross-session candidate is rejected
    before A09 is constructed.  This is deliberately a precheck, not a
    replacement for A09's own ownership/dedupe logic.
    """

    seen: dict[str, str] = {}
    accepted: list[dict[str, Any]] = []
    duplicates = 0
    rejected: list[dict[str, Any]] = []
    for index, candidate in enumerate(candidates):
        if not isinstance(candidate, Mapping):
            raise OfflineInputError(f"candidate[{index}] is not a mapping")
        candidate = dict(candidate)
        cid = candidate.get("candidate_id")
        if not isinstance(cid, str) or not cid:
            raise OfflineInputError(f"candidate[{index}] has no candidate_id")
        candidate_session = candidate.get("session_id")
        if candidate_session is not None and candidate_session != session_id:
            raise OfflineInputError(
                f"candidate {cid!r} belongs to another session; cross-session same ID is rejected"
            )
        candidate_mode = candidate.get("mode")
        if candidate_mode != mode:
            raise OfflineInputError(
                f"candidate {cid!r}: mixed detector mode {candidate_mode!r} (expected {mode!r})"
            )
        fingerprint = _candidate_fingerprint(candidate)
        if cid in seen:
            if seen[cid] != fingerprint:
                raise OfflineInputError(f"candidate id {cid!r}: mixed content conflict")
            duplicates += 1
            continue
        seen[cid] = fingerprint
        accepted.append(dict(candidate, session_id=session_id, side=side))
    accepted.sort(key=lambda item: (float(item["start_ms"]), float(item["end_ms"])))
    previous_end: float | None = None
    for candidate in accepted:
        start = float(candidate["start_ms"])
        end = float(candidate["end_ms"])
        if not (math.isfinite(start) and math.isfinite(end)) or end <= start:
            raise OfflineInputError(f"candidate {candidate['candidate_id']!r}: invalid interval")
        if previous_end is not None and start < previous_end:
            raise OfflineInputError(f"candidate {candidate['candidate_id']!r}: overlapping_intervals")
        previous_end = end
    return accepted, {"duplicate_ids": duplicates, "accepted_before_a09": len(accepted)}


def _summary_clock(streams: Mapping[str, Any]) -> dict[str, Any]:
    return validate_offline_clock(streams)


def _canonical_digest(payload: Any) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def _input_digest(streams: Mapping[str, Any]) -> str:
    digest = hashlib.sha256()
    for name in sorted(streams):
        stream = streams[name]
        t = np.asarray(stream.t_session_ms, dtype=np.float64)
        values = np.asarray(stream.values)
        digest.update(name.encode())
        digest.update(t.tobytes())
        digest.update(values.tobytes())
        digest.update(str(np.asarray(values).dtype).encode())
        digest.update(str(np.asarray(values).shape).encode())
    return digest.hexdigest()


def _snapshot_record(record: Mapping[str, Any]) -> dict[str, Any]:
    keys = ("id", "revision", "session_id", "set_id", "ordinal", "start_ms", "end_ms",
            "side", "status", "countable", "event_time_ms", "available_at_ms",
            "revision_time_ms", "source_ids")
    return {key: record.get(key) for key in keys}


def _phase_summary(phase: Any) -> dict[str, Any]:
    data = phase.to_dict()
    return {
        "rep_id": data.get("rep_id"), "status": data.get("status"),
        "reason": data.get("reason"), "reasons": data.get("reasons"),
        "method": data.get("method"), "confidence": data.get("confidence"),
        "turn_time_ms": data.get("turn_time_ms"),
        "four_stage_complete": data.get("four_stage_complete"),
        "source_ids": data.get("source_ids", []),
        "visible_time": {"status": "unknown", "available_at_ms": None,
                         "reason": "A11 pure phase resolution exposes no independent measured visible time"},
        "phases": [
            {
                "phase_type": item.get("phase_type"), "start_ms": item.get("start_ms"),
                "end_ms": item.get("end_ms"), "status": item.get("status"),
                "reason": item.get("reason"), "confidence": item.get("confidence"),
            }
            for item in data.get("phases", [])
        ],
    }


def _version(module: Any, *attrs: str) -> str:
    for attr in attrs:
        value = getattr(module, attr, None)
        if isinstance(value, str) and value:
            return value
    raise OfflineAssemblyError(f"cannot find version on {module.__name__}")


def build_offline_bindings() -> tuple[ModuleBinding, ...]:
    """Five real upstream adapters, in an explicit dependency chain.

    Only real upstream code is called.  Each handler does actual work; the
    orchestration in ``OfflineAssembly.run_session`` passes real outputs from
    one handler to the next.  No substitute module is registered here.
    """

    from smartmuscle import acquisition, classification, detection, emg_features, phase, repetitions

    specs = (
        ModuleSpec(
            name=OFFLINE_STAGE_ORDER[0], version=_version(acquisition, "__version__"),
            provides=("offline.input",), time_scales=(TimeScale.T4,), timeout_ms=None,
            reset_scopes=(), state_owner="A02", source_path="smartmuscle/acquisition/__init__.py",
            evidence=EvidenceKind.REAL, reads=("session_entry",), emits=("loaded_session", "clock"),
        ),
        ModuleSpec(
            name=OFFLINE_STAGE_ORDER[1], version=_version(detection, "MODULE_VERSION"),
            provides=("offline.candidates",), time_scales=(TimeScale.T4,), timeout_ms=None,
            reset_scopes=(), state_owner="A08", source_path="smartmuscle/detection/__init__.py",
            evidence=EvidenceKind.REAL, requires=("offline.input",),
            reads=("loaded_session", "detector_model"), emits=("detector_candidates",),
        ),
        ModuleSpec(
            name=OFFLINE_STAGE_ORDER[2], version=_version(repetitions, "MODULE_VERSION"),
            provides=("offline.events",), time_scales=(TimeScale.T4,), timeout_ms=None,
            reset_scopes=(), state_owner="A09", source_path="smartmuscle/repetitions/__init__.py",
            evidence=EvidenceKind.REAL, requires=("offline.candidates",),
            reads=("detector_candidates",), emits=("repetition_events", "counts"),
        ),
        ModuleSpec(
            name=OFFLINE_STAGE_ORDER[3], version=_version(classification, "MODULE_VERSION"),
            provides=("offline.classification",), time_scales=(TimeScale.T4,), timeout_ms=None,
            reset_scopes=(), state_owner="A10", source_path="smartmuscle/classification/__init__.py",
            evidence=EvidenceKind.REAL, requires=("offline.events",),
            reads=("repetition_events", "imu", "classifier_models"), emits=("classifications",),
        ),
        ModuleSpec(
            name=OFFLINE_STAGE_ORDER[4], version=_version(phase, "MODULE_VERSION"),
            provides=("offline.phases",), time_scales=(TimeScale.T4,), timeout_ms=None,
            reset_scopes=(), state_owner="A11", source_path="smartmuscle/phase/__init__.py",
            evidence=EvidenceKind.REAL, requires=("offline.events", "offline.classification"),
            reads=("repetition_events", "imu", "flex", "classifications"), emits=("phases",),
        ),
    )

    def a02(message: Mapping[str, Any], _ctx: InvocationContext) -> dict[str, Any]:
        trusted = validate_manifest_entry(message["entry"])
        canonical = _trusted_manifest_entry(message["entry"].session_id)
        if canonical is None:
            raise OfflineInputError("A03 trusted manifest entry disappeared")
        loaded = acquisition.load_session(canonical.session_source(), mode="csv")
        # A03's manifest id (sess-...) is the business/record key.  A02's
        # CSV convenience loader exposes the file-derived alias; it is valid
        # only when it equals the trusted mapping subject:exercise.
        if loaded.session_id != trusted["expected_a02_alias"]:
            raise OfflineInputError(
                "A02 loaded alias does not match trusted manifest mapping; refusing before A08/A09 state"
            )
        clock = validate_offline_clock(
            loaded.streams,
            allow_verified_positive_jump=bool(message["config"]["clock"]["allow_verified_positive_jump"]),
            verified_positive_jumps_ms=message.get("verified_positive_jumps_ms", ()),
        )
        if clock["mode"] != "continuous":
            # Segmented replay (per-segment physical time + warmup reset) is
            # not implemented yet; accepting the jump would let A08's numeric
            # array path compress the gap and count across [36000,38800).
            raise OfflineInputError(
                "positive jump validated but segmented replay is not supported; refusing before A08/A09 "
                "(no cross-gap counting/window)"
            )
        alignment = validate_channel_alignment(loaded)
        return {
            "loaded": loaded, "clock_summary": clock, "alignment_summary": alignment,
            "input_identity": {
                "dataset_session_id": message["entry"].session_id,
                "a02_loaded_session_id": loaded.session_id,
                "same": loaded.session_id == message["entry"].session_id,
                "trusted_manifest": trusted,
            },
        }

    def a08(message: Mapping[str, Any], _ctx: InvocationContext) -> dict[str, Any]:
        loaded = message["loaded"]
        model = message["detector_model"]
        cfg = message["config"]["detector"]
        streams = {name: np.asarray(stream.values) for name, stream in loaded.streams.items()}
        needed = tuple(str(cfg["mode"]).split("_"))
        prediction = detection.predict_offline(
            {**{name: streams[name] for name in needed}, "session_id": message["session_id"]}, model,
            warmup_bins=int(cfg["warmup_bins"]),
        )
        rows = [candidate.to_dict() for candidate in prediction.candidates]
        return {
            "candidate_rows_raw": rows,
            "detector_id": str(model.model_id),
            "detector_summary": {
                "model_id": str(model.model_id), "mode": str(model.mode), "profile": str(model.profile),
                "warmup_bins": int(prediction.warmup_bins),
                "n_bins": int(prediction.n_bins),
                "n_candidates": len(rows),
                "complete": bool(prediction.complete),
                "candidate_times": [
                    {"start_ms": c.start_ms, "end_ms": c.end_ms,
                     "event_time_ms": c.event_time_ms, "available_at_ms": c.available_at_ms,
                     "status": c.status, "score": c.score}
                    for c in prediction.candidates
                ],
            },
        }

    def a09(message: Mapping[str, Any], _ctx: InvocationContext) -> dict[str, Any]:
        from smartmuscle.repetitions import RepetitionLedger

        ledger = RepetitionLedger(
            session_id=message["session_id"],
            set_id=f"offline-{message['session_id']}",
            branch="historical",
        )
        result = ledger.ingest_candidates(main=message["validated_candidates"])
        return {"ledger": ledger, "ledger_result": result, "records": [e.to_record() for e in result.events]}

    def a10(message: Mapping[str, Any], _ctx: InvocationContext) -> dict[str, Any]:
        imu_stream = message["loaded"].streams["imu"]
        imu = np.asarray(imu_stream.values)
        classifications = []
        per_action = []
        for record in message["records"]:
            magnetic = assess_magnetic_validity(
                imu_stream, start_ms=float(record["start_ms"]), end_ms=float(record["end_ms"])
            )
            availability = {"imu_available": True, "mag_valid": bool(magnetic["valid"])}
            payload = dict(classification.classify_for_a11(
                record, {"imu": imu}, availability, message["classifier_models"]
            ))
            # A10 has no independent wall-clock/visible-time field.  Keep the
            # source ids and mark visibility unknown; never copy A09 time as
            # if A10 had measured it.
            payload["rep_id"] = record.get("id")
            payload["source_ids"] = list(record.get("source_ids", []))
            payload["visible_time"] = {
                "status": "unknown", "available_at_ms": None,
                "reason": "A10 pure classification exposes no measured visible time",
            }
            payload["magnetic_evidence"] = magnetic
            classifications.append(payload)
            per_action.append({"rep_id": record.get("id"), **magnetic})
        all_valid = all(item["valid"] for item in per_action)
        return {"classifications": classifications,
                "magnetic_evidence": {"mode": "per_action_actual_window", "valid": all_valid,
                                      "all_action_windows_valid": all_valid,
                                      "invalid_rep_ids": [item["rep_id"] for item in per_action
                                                          if not item["valid"]],
                                      "actions": per_action},
                "classification_availability": {"imu_available": True, "mag_valid": all_valid,
                                                "per_action": True}}

    def a11(message: Mapping[str, Any], _ctx: InvocationContext) -> dict[str, Any]:
        signals = {
            "imu": np.asarray(message["loaded"].streams["imu"].values),
            "flex": np.asarray(message["loaded"].streams["flex"].values),
        }
        resolved = []
        candidate_status = []
        for record, cls in zip(message["records"], message["classifications"]):
            candidates = phase.turn_candidates(record, signals, strategy="historical")
            result = phase.resolve_phases(record, candidates, cls["predicted_class"], None)
            candidate_status.append(str(candidates.status))
            resolved.append(result)
        return {"phase_results": resolved, "turn_candidate_statuses": candidate_status}

    return tuple(ModuleBinding(spec, handler) for spec, handler in zip(specs, (a02, a08, a09, a10, a11)))


@dataclass(slots=True)
class OfflineAssembly:
    """Explicit offline runner.  No production dispatch method is exposed."""

    config: dict[str, Any]
    registry: Registry
    runtime_config: RuntimeConfig
    bindings: tuple[ModuleBinding, ...]
    _detector_model: Any = None
    _classifier_cache: dict[str, dict[str, Any]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self._classifier_cache is None:
            self._classifier_cache = {}

    # ------------------------------------------------------------------ views
    def diagnostics(self) -> dict[str, Any]:
        diag = build_diagnostics(self.runtime_config, self.registry)
        return {
            "schema_version": "a00.offline_assembly_diagnostics.v1",
            "profile": self.config["profile"],
            "status": self.config["status"],
            "offline_only": bool(self.config["offline_only"]),
            "production_dispatch": bool(self.config["production_dispatch"]),
            "production_takeover": bool(self.config["production_takeover"]),
            "external_prompt_delivery": bool(self.config["external_prompt_delivery"]),
            "a19_included": bool(self.config["a19_included"]),
            "registered_modules": list(diag.registered_modules),
            "usable_modules": list(diag.usable_modules),
            "usable_capabilities": list(diag.usable_capabilities),
            "tasks": [task.as_dict() for task in diag.tasks],
            "task_state": diag.state,
            "blocked_nodes": [dict(item) for item in self.config["blocked_nodes"]],
            "note": "离线入口部分链；不是生产 dispatch，不开放 takeover/提示外发/音频/App 写入/A19。",
        }

    # -------------------------------------------------------------- run helpers
    def _detector(self) -> Any:
        if self._detector_model is None:
            from smartmuscle.detection import load_detector_model
            self._detector_model = load_detector_model(PROJECT_ROOT / self.config["detector"]["model_dir"])
        return self._detector_model

    def _classifier_models(self, subject: str) -> dict[str, Any]:
        if subject in self._classifier_cache:
            return self._classifier_cache[subject]
        from smartmuscle.classification import load_classifier_model
        manifest = json.loads((PROJECT_ROOT / self.config["classification"]["manifest"]).read_text())
        fold_id = self.config["classification"]["fold_prefix"] + subject
        modes = tuple(self.config["classification"]["modes"])
        entries = [e for e in manifest.get("entries", []) if e.get("fold_id") == fold_id]
        models = {}
        for mode in modes:
            entry = next((e for e in entries if e.get("mode") == mode), None)
            if entry is None:
                raise OfflineAssemblyError(f"no A10 model {mode!r} for fold {fold_id!r}")
            models[mode] = load_classifier_model(PROJECT_ROOT / entry["card"])
        self._classifier_cache[subject] = models
        return models

    def _call(self, name: str, message: Mapping[str, Any], operation: str) -> dict[str, Any]:
        binding = next(b for b in self.bindings if b.spec.name == name)
        context = InvocationContext(scale=TimeScale.T4, operation=operation,
                                    session_id=message.get("session_id") or message.get("entry").session_id)
        output = binding.handler(message, context)
        if not isinstance(output, Mapping):
            raise OfflineAssemblyError(f"offline stage {name} must return a mapping")
        return dict(output)

    def run_session(self, entry: Any, *, via: str = "offline",
                    verified_positive_jumps_ms: Iterable[float] = ()) -> dict[str, Any]:
        """Run the real, partial single-session chain and return an evidence dict.

        ``via='offline'`` is the A08 ``predict_offline`` full-session causal
        replay; ``via='chunks'`` uses real A08 ``push_samples`` per 100-ms
        chunk and flush.  Both are offline; neither is a production stream.
        """

        if via not in ("offline", "chunks"):
            raise OfflineAssemblyError("via must be 'offline' or 'chunks'")
        base = {"entry": entry, "config": self.config, "session_id": entry.session_id,
                "verified_positive_jumps_ms": tuple(float(x) for x in verified_positive_jumps_ms)}
        state: dict[str, Any] = dict(base)
        state.update(self._call(OFFLINE_STAGE_ORDER[0], state, "offline.A02_load"))
        loaded = state["loaded"]
        sample_counts = {name: int(np.asarray(s.values).shape[0]) for name, s in loaded.streams.items()}
        candidate_raw = self._run_detection(state, via)
        validated, candidate_checks = validate_detector_candidates(
            candidate_raw, session_id=entry.session_id,
            mode=self.config["detector"]["mode"], side=self.config["side"],
        )
        state["candidate_rows_raw"] = candidate_raw
        state["validated_candidates"] = validated
        state["detector_summary"] = state.get("detector_summary")
        state.update(self._call(OFFLINE_STAGE_ORDER[2], state, "offline.A09_events"))
        state["classifier_models"] = self._classifier_models(entry.subject)
        state.update(self._call(OFFLINE_STAGE_ORDER[3], state, "offline.A10_classification"))
        state.update(self._call(OFFLINE_STAGE_ORDER[4], state, "offline.A11_phase"))

        records = state["records"]
        classes = state["classifications"]
        phases = state["phase_results"]
        ledger_events = list(state["ledger_result"].events)
        event_snapshot = [
            {**_snapshot_record(record), "session_id": event.session_id}
            for record, event in zip(records, ledger_events)
        ]
        phase_snapshots = [_phase_summary(result) for result in phases]
        versions = {b.spec.name: b.spec.version for b in self.bindings}
        clock_range = [
            min(float(v["first_ms"]) for v in state["clock_summary"]["channels"].values()),
            max(float(v["last_ms"]) for v in state["clock_summary"]["channels"].values()),
        ]
        candidate_time_range = [
            min((float(c["event_time_ms"]) for c in validated), default=None),
            max((float(c["event_time_ms"]) for c in validated), default=None),
        ]
        candidate_available_range = [
            min((float(c["available_at_ms"]) for c in validated), default=None),
            max((float(c["available_at_ms"]) for c in validated), default=None),
        ]
        call_trace = [
            {"order": 1, "stage": OFFLINE_STAGE_ORDER[0], "owner": "A02",
             "version": versions[OFFLINE_STAGE_ORDER[0]], "status": "called",
             "actual_calls": ["smartmuscle.acquisition.load_session", "validate_offline_clock"],
             "input": {"dataset_session_id": entry.session_id, "source": str(entry.session_source())},
             "output": {"a02_loaded_session_id": loaded.session_id,
                        "sample_counts": sample_counts,
                        "clock_mode": state["clock_summary"]["mode"]},
             "event_time_range_ms": clock_range},
            {"order": 2, "stage": OFFLINE_STAGE_ORDER[1], "owner": "A08",
             "version": versions[OFFLINE_STAGE_ORDER[1]], "status": "called",
             "actual_calls": (["smartmuscle.detection.predict_offline"] if via == "offline"
                              else ["smartmuscle.detection.push_samples", "smartmuscle.detection.flush"]),
             "input": {"mode": self.config["detector"]["mode"],
                       "model_id": state["detector_summary"].get("model_id"),
                       "warmup_bins": int(self.config["detector"]["warmup_bins"])},
             "output": {"n_candidates": len(validated), "n_bins": state["detector_summary"]["n_bins"]},
             "event_time_range_ms": candidate_time_range,
             "available_at_ms_range": candidate_available_range},
            {"order": 3, "stage": OFFLINE_STAGE_ORDER[2], "owner": "A09",
             "version": versions[OFFLINE_STAGE_ORDER[2]], "status": "called",
             "actual_calls": ["smartmuscle.repetitions.RepetitionLedger.ingest_candidates"],
             "input": {"n_candidates": len(validated)},
             "output": {"counts": state["ledger_result"].counts.to_dict(),
                        "event_ids": [e.id for e in ledger_events]},
             "event_time_range_ms": [min((float(e.start_ms) for e in ledger_events), default=None),
                                     max((float(e.end_ms) for e in ledger_events), default=None)],
             "available_at_ms_range": [min((float(e.available_at_ms) for e in ledger_events), default=None),
                                       max((float(e.available_at_ms) for e in ledger_events), default=None)]},
            {"order": 4, "stage": OFFLINE_STAGE_ORDER[3], "owner": "A10",
             "version": versions[OFFLINE_STAGE_ORDER[3]], "status": "called",
             "actual_calls": ["smartmuscle.classification.classify_for_a11"],
             "input": {"n_events": len(records)},
             "output": {"n_classifications": len(classes),
                        "predicted_classes": dict(Counter(c["predicted_class"] for c in classes)),
                        "paths": dict(Counter(c["path"] for c in classes)),
                        "magnetic_valid": bool(state.get("classification_availability", {}).get("mag_valid")),
                        "magnetic_reason": state.get("magnetic_evidence", {}).get("reason"),
                        "visible_time_status": "unknown"},
             "input_event_time_range_ms": [min((float(e.start_ms) for e in ledger_events), default=None),
                                           max((float(e.end_ms) for e in ledger_events), default=None)],
             "output_visible_at_ms": None,
             "visible_time_reason": "A10 pure classification exposes no measured visible time"},
            {"order": 5, "stage": OFFLINE_STAGE_ORDER[4], "owner": "A11",
             "version": versions[OFFLINE_STAGE_ORDER[4]], "status": "called",
             "actual_calls": ["smartmuscle.phase.turn_candidates", "smartmuscle.phase.resolve_phases"],
             "input": {"n_events": len(records), "use_vision": False},
             "output": {"statuses": dict(Counter(str(p.status) for p in phases)),
                        "reasons": dict(Counter(str(p.reason) for p in phases)),
                        "four_stage_complete": sum(bool(p.four_stage_complete) for p in phases),
                        "visible_time_status": "unknown"},
             "input_event_time_range_ms": [min((float(e.start_ms) for e in ledger_events), default=None),
                                           max((float(e.end_ms) for e in ledger_events), default=None)],
             "output_visible_at_ms": None,
             "visible_time_reason": "A11 pure phase resolution exposes no independent measured visible time"},
        ]

        result = {
            "schema_version": "a00.offline_session_run.v1",
            "offline_only": True,
            "via": via,
            "input": {
                "session_id": entry.session_id,
                "a02_loaded_session_id": loaded.session_id,
                "subject": entry.subject,
                "exercise": entry.exercise,
                "side": self.config["side"],
                "pairing_mode": self.config["pairing_mode"],
                "source": str(entry.session_source()),
                "sample_counts": sample_counts,
                "clock": state["clock_summary"],
                "alignment": state["alignment_summary"],
                "input_sha256": _input_digest(loaded.streams),
            },
            "detector": state["detector_summary"],
            "candidates": {
                "summary": candidate_checks,
                "count": len(validated),
                "event_time_ms_range": [min((c["event_time_ms"] for c in validated), default=None),
                                        max((c["event_time_ms"] for c in validated), default=None)],
                "available_at_ms_range": [min((c["available_at_ms"] for c in validated), default=None),
                                          max((c["available_at_ms"] for c in validated), default=None)],
                "sha256": _canonical_digest(validated),
            },
            "events": {
                "counts": state["ledger_result"].counts.to_dict(),
                "snapshot": event_snapshot,
                "snapshot_sha256": _canonical_digest(event_snapshot),
            },
            "classification": {
                "count": len(classes),
                "predicted_classes": dict(Counter(c["predicted_class"] for c in classes)),
                "statuses": dict(Counter(c["status"] for c in classes)),
                "paths": dict(Counter(c["path"] for c in classes)),
                "magnetic_evidence": state.get("magnetic_evidence"),
                "classification_availability": state.get("classification_availability"),
                "visible_time": {"status": "unknown", "available_at_ms": None,
                                 "reason": "A10 pure classification exposes no measured visible time"},
                "items": classes,
                "sha256": _canonical_digest(classes),
            },
            "phase": {
                "count": len(phases),
                "statuses": dict(Counter(str(p.status) for p in phases)),
                "reasons": dict(Counter(str(p.reason) for p in phases)),
                "turn_candidate_statuses": dict(Counter(state["turn_candidate_statuses"])),
                "four_stage_complete": sum(bool(p.four_stage_complete) for p in phases),
                "summary": phase_snapshots,
                "visible_time": {"status": "unknown", "available_at_ms": None,
                                 "reason": "A11 pure phase resolution exposes no independent measured visible time"},
                "sha256": _canonical_digest(phase_snapshots),
            },
            "prompt_snapshot": [],
            "prompt_snapshot_sha256": _canonical_digest([]),
            "blocked_nodes": [dict(item) for item in self.config["blocked_nodes"]],
            "not_run_paths": ["A14", "A16", "A15", "A13", "A17", "A19"],
            "status": "partial_real_offline_chain",
            "first_divergence": None,
            "call_trace": call_trace,
            "stage_versions": versions,
        }
        return result

    def _run_detection(self, state: Mapping[str, Any], via: str) -> list[dict[str, Any]]:
        if via == "offline":
            out = self._call(OFFLINE_STAGE_ORDER[1], {**state, "detector_model": self._detector()}, "offline.A08_detection")
            state["detector_summary"] = out["detector_summary"]  # type: ignore[index]
            return out["candidate_rows_raw"]
        # The chunk path intentionally does not use predict_offline; it feeds
        # the real A08 state machine in 100 ms chunks, then flushes without
        # padding.  Arrays are copied per chunk just as a streaming adapter.
        from smartmuscle.detection import DetectorState, flush, push_samples
        model = self._detector()
        loaded = state["loaded"]
        cfg = self.config["detector"]
        mode = str(cfg["mode"])
        comps = {"emg": ("emg", 50), "imu": ("imu", 10), "flex": ("flex", 5)}
        needed = mode.split("_")
        n_bins = int(min(np.asarray(loaded.streams[c].values).shape[0] // n for c, n in
                         ((c, comps[c][1]) for c in needed)))
        st = DetectorState(
            model=model, session_id=state["session_id"], warmup_bins=int(cfg["warmup_bins"]),
            source_ids=(f"a08:causal_streaming:{mode}",),
        )
        candidates: list[dict[str, Any]] = []
        boxes = 0
        for k in range(n_bins):
            channels = {}
            for c in needed:
                _c, n = comps[c]
                stream = loaded.streams[c]
                sl = slice(k * n, (k + 1) * n)
                channels[c] = {
                    "t_ms": np.asarray(stream.t_session_ms[sl]),
                    "values": np.asarray(stream.values)[sl],
                    "coverage_right_ms": float((k + 1) * 100.0),
                    "available_at_ms": float((k + 1) * 100.0),
                    "sample_index_start": k * n,
                    "continuity_id": stream.continuity_ids[0],
                    "grid_known": True,
                }
            out = push_samples({"session_id": state["session_id"], "message_id": f"offline-chunk-{k}",
                                "arrival_ms": float((k + 1) * 100.0), "channels": channels}, st)
            boxes += len(out.boxes)
            candidates.extend(c.to_dict() for c in out.candidates)
        fl = flush(st)
        candidates.extend(c.to_dict() for c in fl.candidates)
        state["detector_summary"] = {"model_id": str(model.model_id), "mode": mode, "profile": str(cfg["profile"]),
                                     "warmup_bins": int(cfg["warmup_bins"]), "n_bins": n_bins,
                                     "n_candidates": len(candidates), "complete": bool(fl.complete),
                                     "boxes": boxes}
        return candidates


def build_offline_assembly(
    config: Mapping[str, Any] | str | os.PathLike[str] | None = None,
) -> OfflineAssembly:
    """Build the explicit offline assembly entry (not the default startup)."""

    if config is None:
        cfg = load_offline_assembly_config()
    elif isinstance(config, Mapping):
        # Dictionary input uses exactly the same guardrail validator as a file.
        cfg = _validate_offline_config(config)
    elif isinstance(config, (str, os.PathLike)):
        cfg = load_offline_assembly_config(config)
    else:
        raise OfflineAssemblyError("offline assembly config must be None, a mapping, or a path")
    runtime = RuntimeConfig.from_mapping(cfg["runtime_tasks"])
    bindings = build_offline_bindings()
    registry = Registry(bindings)
    if tuple(b.spec.name for b in registry.ordered_bindings) != OFFLINE_STAGE_ORDER:
        raise OfflineAssemblyError("offline stage dependency order does not match the declared chain")
    if not all(b.spec.evidence == EvidenceKind.REAL for b in bindings):
        raise OfflineAssemblyError("offline chain must contain real upstream bindings only")
    return OfflineAssembly(cfg, registry, runtime, bindings)


__all__ = [
    "DEFAULT_OFFLINE_ASSEMBLY_CONFIG",
    "OFFLINE_ASSEMBLY_SCHEMA_VERSION",
    "OFFLINE_STAGE_ORDER",
    "OfflineAssembly",
    "OfflineAssemblyError",
    "OfflineInputError",
    "build_offline_assembly",
    "build_offline_bindings",
    "assess_magnetic_validity",
    "load_offline_assembly_config",
    "validate_channel_alignment",
    "validate_detector_candidates",
    "validate_manifest_entry",
    "validate_offline_clock",
]
