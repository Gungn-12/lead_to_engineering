"""Condition keys and the A16 comparability gate.

The v0.4 design requires seven cross-day condition checks.  A16 stores those
seven keys explicitly and supports two additional profiles (``tempo`` for A14
and ``support`` for the optional support reference) that extend / replace the
required key list.  Missing or mismatching keys pause trend inference.
"""

from __future__ import annotations

import json
import math
from typing import Any, Mapping

from .config import (
    STANDARD_CONDITION_KEYS,
    SUPPORT_CONDITION_KEYS,
    TEMPO_CONDITION_KEYS,
)
CONDITION_KEY_DOCS: dict[str, str] = {
    "action_variant": "动作与变式（如 curl / dumbbell_bench_curl，一个规范化串）",
    "load_kg": "负重，kg（数值；无负重写明 0.0，不写未知为 0）",
    "camera_position": "机位（如 right_sagittal / front）",
    "side": "训练侧别（left / right；双侧需先拆分）",
    "wear_orientation": "佩戴方向（如 band_arrow_proximal_to_distal）",
    "strap_tightness": "绑带松紧档位（站点自定义有序列举，不跨站比较数值）",
    "calibration_version": "标定版本 id（A04 产生；新标定新版本）",
    "target_tempo": "A14 目标节奏四元组（显式带阶段次序，不凭字符串位置猜测）",
    "rom_band": "相近行程分档（A13 评估后由调用方给出，如 80-100%）",
    "measurement_method": "测量方式（encoder_linear / calibrated_video / duration_angle_only）",
    "platform_calibration": "支撑平台及标定版本",
    "foot_position_orientation": "足位与朝向",
    "support_condition": "支撑条件（如 both_feet_planted / one_foot_off）",
    "support_task": "支撑任务（static_stand / dynamic_shoulder_press）",
    "loaded_side": "持重侧",
    "time_window": "时间窗定义（如 baseline_stable / phase_linked）",
    "filter_version": "滤波版本（原始/高通/低通定义 id）",
}

PROFILE_DESCRIPTIONS: dict[str, dict[str, Any]] = {
    "standard": {
        "keys": list(STANDARD_CONDITION_KEYS),
        "requirement": "v0.4 7.1 跨日/跨侧强制核对 7 项；任一缺失或不等暂停趋势推断",
    },
    "tempo": {
        "keys": list(TEMPO_CONDITION_KEYS),
        "requirement": "A14 只读快照：标准 7 项 + 目标节奏 / 相近行程 / 测量方式，共 10 项",
    },
    "support": {
        "keys": list(SUPPORT_CONDITION_KEYS),
        "requirement": "可选支撑参考：平台标定、足位朝向、支撑条件、任务、变式、持重侧、负重、时窗、滤波版本",
    },
}


def normalize_condition_value(value: Any) -> Any:
    """Canonical JSON value used for equality and the context key."""

    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("condition values must be finite")
        rounded = round(number, 9)
        return int(rounded) if rounded == int(rounded) else rounded
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        return {str(key): normalize_condition_value(item) for key, item in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [normalize_condition_value(item) for item in value]
    return str(value)


def normalize_conditions(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ValueError("conditions must be a mapping")
    return {str(key): normalize_condition_value(value) for key, value in raw.items()}


def condition_value_key(value: Any) -> str:
    return json.dumps(
        normalize_condition_value(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def build_context_key(
    conditions: Mapping[str, Any] | None,
    required_keys: tuple[str, ...] | list[str] | None = None,
) -> str:
    """Deterministic canonical condition key.

    Required keys come first (in the order supplied) and any extra conditions
    follow alphabetically.  A missing required key is rendered ``<missing>``
    instead of being silently omitted.
    """

    normalized = normalize_conditions(conditions)
    ordered: list[str] = []
    for key in list(required_keys or ()) + sorted(normalized):
        if key not in ordered:
            ordered.append(key)
    parts: list[str] = []
    for key in ordered:
        if key in normalized:
            parts.append(f"{key}={condition_value_key(normalized[key])}")
        else:
            parts.append(f"{key}=<missing>")
    return "|".join(parts)


def condition_payload(required_keys: tuple[str, ...] | list[str]) -> dict[str, Any]:
    return {
        "required_keys": list(required_keys),
        "key_docs": {key: CONDITION_KEY_DOCS.get(key, "") for key in required_keys},
        "rule": (
            "All required keys must be present and equal between the current "
            "action and the contributing reference history. Any missing or "
            "mismatching key pauses trend inference; inspect visible_history."
        ),
    }


def _is_missing(value: Any) -> bool:
    return value is None or value == ""


def evaluate_current_keys(
    current: Mapping[str, Any], required_keys: tuple[str, ...] | list[str]
) -> tuple[list[str], list[str]]:
    """Return ``(missing_keys, present_keys)`` for the current context."""

    missing = [key for key in required_keys if _is_missing(current.get(key))]
    present = [key for key in required_keys if key not in missing]
    return missing, present


def compare_conditions(
    current: Mapping[str, Any],
    reference: Mapping[str, Any],
    required_keys: tuple[str, ...] | list[str],
) -> dict[str, Any]:
    """Compare current conditions with one reference condition mapping."""

    checks: list[dict[str, Any]] = []
    missing: list[str] = []
    mismatched: list[str] = []
    matched: list[str] = []
    norm_current = normalize_conditions(current)
    norm_reference = normalize_conditions(reference)
    for key in required_keys:
        cur = norm_current.get(key)
        ref = norm_reference.get(key)
        cur_missing = _is_missing(cur)
        ref_missing = _is_missing(ref)
        if cur_missing or ref_missing:
            missing.append(key)
            checks.append(
                {
                    "key": key,
                    "current": cur,
                    "reference": ref,
                    "match": False,
                    "status": "missing",
                }
            )
            continue
        same = condition_value_key(cur) == condition_value_key(ref)
        if not same:
            mismatched.append(key)
        else:
            matched.append(key)
        checks.append(
            {
                "key": key,
                "current": cur,
                "reference": ref,
                "match": same,
                "status": "match" if same else "mismatch",
            }
        )
    status = "comparable"
    if missing:
        status = "condition_missing"
    elif mismatched:
        status = "condition_mismatch"
    return {
        "status": status,
        "comparable": status == "comparable",
        "checks": checks,
        "missing_keys": missing,
        "mismatched_keys": mismatched,
        "matched_keys": matched,
    }


def condition_reference_values(
    rows: list[Mapping[str, Any]],
    required_keys: tuple[str, ...] | list[str],
) -> dict[str, Any]:
    """Return a representative reference value per key (None when unknown)."""

    out: dict[str, Any] = {}
    for key in required_keys:
        values = []
        for row in rows:
            value = row.get(key)
            if not _is_missing(value):
                values.append(normalize_condition_value(value))
        if not values:
            out[key] = None
            continue
        unique: dict[str, Any] = {}
        for value in values:
            unique.setdefault(condition_value_key(value), value)
        out[key] = values[0] if len(unique) == 1 else sorted(unique.values(), key=str)
    return out


def build_checks_from_rows(
    current: Mapping[str, Any],
    rows: list[Mapping[str, Any]],
    required_keys: tuple[str, ...] | list[str],
) -> dict[str, Any]:
    """Compare current conditions against a set of observation condition rows."""

    reference_values = condition_reference_values(rows, required_keys)
    checks: list[dict[str, Any]] = []
    missing: list[str] = []
    mismatched: list[str] = []
    matched: list[str] = []
    norm_current = normalize_conditions(current)
    for key in required_keys:
        cur = norm_current.get(key)
        ref = reference_values.get(key)
        cur_missing = _is_missing(cur)
        ref_missing = _is_missing(ref) or isinstance(ref, list)
        if cur_missing or ref_missing:
            missing.append(key)
            checks.append(
                {
                    "key": key,
                    "current": cur,
                    "reference": ref,
                    "match": False,
                    "status": "missing",
                }
            )
            continue
        same = condition_value_key(cur) == condition_value_key(ref)
        if same:
            matched.append(key)
        else:
            mismatched.append(key)
        checks.append(
            {
                "key": key,
                "current": cur,
                "reference": ref,
                "match": same,
                "status": "match" if same else "mismatch",
            }
        )
    status = "comparable"
    if missing:
        status = "condition_missing"
    elif mismatched:
        status = "condition_mismatch"
    return {
        "status": status,
        "comparable": status == "comparable",
        "checks": checks,
        "missing_keys": missing,
        "mismatched_keys": mismatched,
        "matched_keys": matched,
    }


def condition_key_document(config: Any | None = None) -> dict[str, Any]:
    """A JSON-serialisable description of the A16 condition keys."""

    profile_keys = {
        "standard": list(STANDARD_CONDITION_KEYS),
        "tempo": list(TEMPO_CONDITION_KEYS),
        "support": list(SUPPORT_CONDITION_KEYS),
    }
    if config is not None:
        profile_keys = {
            name: list(config.required_condition_keys(name))
            for name in ("standard", "tempo", "support")
        }
    return {
        "version": "A16-COND-1.0.0",
        "profile_keys": profile_keys,
        "key_docs": CONDITION_KEY_DOCS,
        "profiles": {
            name: {
                "keys": profile_keys[name],
                "requirement": PROFILE_DESCRIPTIONS[name]["requirement"],
            }
            for name in profile_keys
        },
        "rule": (
            "Cross-day / cross-side reference requires all keys of the chosen "
            "profile to be present and equal.  Any missing or mismatching "
            "condition pauses trend inference and leaves the visible history "
            "side by side."
        ),
        "example_conditions": {
            "action_variant": "curl/dumbbell/right_sagittal",
            "load_kg": 8.0,
            "camera_position": "right_sagittal",
            "side": "right",
            "wear_orientation": "band_arrow_proximal_to_distal",
            "strap_tightness": "3",
            "calibration_version": "cal-a04-demo-v1",
        },
    }


__all__ = [
    "CONDITION_KEY_DOCS",
    "PROFILE_DESCRIPTIONS",
    "build_checks_from_rows",
    "build_context_key",
    "compare_conditions",
    "condition_key_document",
    "condition_payload",
    "condition_value_key",
    "evaluate_current_keys",
    "normalize_condition_value",
    "normalize_conditions",
]
