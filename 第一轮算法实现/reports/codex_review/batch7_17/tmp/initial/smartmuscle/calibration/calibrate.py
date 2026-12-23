"""算法 03：``calibrate(rest, trials, binding) -> Calibration``。

把静息参考（``rest.py``）与标准试做（``trials.py``）合成一条 contract
1.0.0 ``calibration`` 记录（A01 record_type ``calibration``）。记录绑定到
一个 ``binding_segment``；新 binding 必须重新 calibrate（``update_calibration``
会在换位/换场时作废旧标定）。

``calibration.status`` 只反映**静息参考**是否可用（valid / pending /
invalid）。每个通道的能力独立放在 ``parameters.channels``：

* ``emg.calibrated``：静息噪声底 + 试做分位数（如果给了试做 EMG）；
* ``gyro.calibrated``：三轴静态零偏 + 噪声；
* ``flex.calibrated``：必须有三次方向可信且一致的试做 → ``polarity ∈ {+1,-1}``；
* ``mount``：缺姿态约束时保留 ``main_axis_device``，``rotation`` 为 null。
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from typing import Any

from .config import resolve_config
from .errors import CalibrationInputError
from .inputs import median, parse_emg_series, parse_flex_series, parse_gyro_series
from .rest import summarize_rest
from .trials import evaluate_trials, solve_mount_rotation
from .types import Calibration

_MAX_SAFE_INT = 9007199254740991


def _median_dt(t: Sequence[float]) -> float:
    if len(t) < 2:
        return 0.0
    return median([t[i + 1] - t[i] for i in range(len(t) - 1)]) or 0.0


def _coverage_end(obj: Mapping[str, Any]) -> float | None:
    ends: list[float] = []
    if isinstance(obj.get("end_ms"), (int, float)):
        ends.append(float(obj["end_ms"]))
    if obj.get("flex") is not None:
        t, _ = parse_flex_series(obj["flex"])
        if t:
            ends.append(t[-1] + _median_dt(t))
    if obj.get("emg") is not None:
        t, _ = parse_emg_series(obj["emg"])
        if t:
            ends.append(t[-1] + _median_dt(t))
    if obj.get("gyro") is not None:
        t = parse_gyro_series(obj["gyro"])[0]
        if t:
            ends.append(t[-1] + _median_dt(t))
    return max(ends) if ends else None


def _normalize_binding(binding: Any) -> Mapping[str, Any]:
    if not isinstance(binding, Mapping):
        raise CalibrationInputError("MALFORMED_BINDING", "binding must be a binding_segment mapping")
    for key in ("id", "device_id", "session_id"):
        if not isinstance(binding.get(key), str) or not binding.get(key):
            raise CalibrationInputError("MALFORMED_BINDING", f"binding missing required field {key!r}")
    if "record_type" in binding and binding["record_type"] != "binding_segment":
        raise CalibrationInputError("MALFORMED_BINDING", "binding.record_type must be binding_segment")
    if "schema_version" in binding:
        from ..core import validate_record

        res = validate_record(binding, record_type="binding_segment")
        if not res.valid:
            codes = ", ".join(getattr(e, "code", "INVALID") for e in res.errors[:5])
            raise CalibrationInputError(
                "INVALID_BINDING_RECORD", "binding does not pass contract validation", details=[codes]
            )
    return binding


def _build_gain(
    personal_reference: Mapping[str, Any] | None,
    emg_reference: Mapping[str, Any],
    flex_channel: Mapping[str, Any],
) -> dict[str, Any]:
    """Compute descriptive gain factors with explicit numerator/denominator.

    No reference / zero denominator → alpha is null and raw values are kept.
    This never asserts cross-day comparability (A16 owns the 7-condition gate).
    """

    def one(alpha: float | None, numerator: Any, denominator: Any, unit: str, reason: str | None) -> dict[str, Any]:
        return {
            "available": alpha is not None,
            "alpha": alpha,
            "numerator": numerator,
            "denominator": denominator,
            "unit": unit,
            "reason": reason,
        }

    emg_out = one(None, None, None, "1", "no_reliable_personal_reference")
    flex_out = one(None, None, None, "1", "no_reliable_personal_reference")
    if personal_reference is not None:
        if not isinstance(personal_reference, Mapping):
            raise CalibrationInputError("MALFORMED_PERSONAL_REFERENCE", "personal_reference must be a mapping")
        emg_num = emg_reference.get("p50_uV")
        emg_den = personal_reference.get("emg_ref_p50_uV")
        if isinstance(emg_num, (int, float)) and isinstance(emg_den, (int, float)) and emg_den > 0:
            emg_out = one(
                float(emg_num) / float(emg_den),
                {"name": "emg_ref_p50_uV", "value": float(emg_num), "unit": "uV"},
                {"name": "personal_reference.emg_ref_p50_uV", "value": float(emg_den), "unit": "uV"},
                "1",
                None,
            )
        else:
            emg_out["reason"] = "missing_reliable_personal_emg_reference"
        flex_num = flex_channel.get("mean_amplitude_adc")
        flex_den = personal_reference.get("flex_mean_amplitude_adc")
        if (
            flex_channel.get("calibrated")
            and isinstance(flex_num, (int, float))
            and isinstance(flex_den, (int, float))
            and flex_den > 0
        ):
            flex_out = one(
                float(flex_num) / float(flex_den),
                {"name": "flex_mean_amplitude_adc", "value": float(flex_num), "unit": "ADC"},
                {"name": "personal_reference.flex_mean_amplitude_adc", "value": float(flex_den), "unit": "ADC"},
                "1",
                None,
            )
        else:
            flex_out["reason"] = "missing_reliable_personal_flex_reference"
    return {
        "emg": emg_out,
        "flex": flex_out,
        "cross_day_comparison": "blocked_until_A16_conditions_verified",
        "note": "alpha is descriptive only; 缺可靠个人参考时保留原始 µV / ADC，不制造跨日可比性",
    }


def calibrate(
    rest: Any,
    trials: Sequence[Mapping[str, Any]] | None,
    binding: Mapping[str, Any],
    *,
    config: Mapping[str, Any] | None = None,
    calibration_id: str | None = None,
    revision: int = 1,
    valid_from_ms: float | None = None,
    valid_to_ms: float | None = None,
    personal_reference: Mapping[str, Any] | None = None,
    posture_constraints: Mapping[str, Any] | None = None,
) -> Calibration:
    """Create a ``Calibration`` bound to one ``binding_segment``.

    Parameters
    ----------
    rest:
        Rest window: optional ``emg`` (µV) / ``gyro`` (rad/s) / ``flex`` (ADC)
        channels, optional ``start_ms``/``end_ms``, ``source_ids``.
    trials:
        Sequence of standard trial mappings. Each needs ``direction_verified:
        True``, ``loading_interval_ms: [start,end)`` and ``flex`` samples;
        optional ``emg``/``gyro``/``motion``/``source_ids``. At least
        ``config.calibration.trials_min`` (default 3) valid trials.
    binding:
        A01 ``binding_segment`` record (or at least ``id``, ``device_id``,
        ``session_id``).  A full record is validated with A01's validator.
    config, calibration_id, revision, valid_from_ms, valid_to_ms,
    personal_reference, posture_constraints:
        Keyword-only optional. ``valid_from_ms`` defaults to the end of the
        latest input window (session ms). ``personal_reference`` computes only
        a descriptive gain ratio when numerator/denominator units are given.

    Returns
    -------
    Calibration
        Its ``record`` is validated against contract 1.0.0. Never raises for
        data-quality issues (status/reason); raises ``CalibrationInputError``
        for malformed shapes or invalid binding.

    Unit / clock
    ------------
    All ``*_ms`` are session milliseconds. EMG µV; gyro rad/s; FLEX ADC raw
    codes. No unit conversion is performed.
    """

    cfg_all = resolve_config(config)
    binding = _normalize_binding(binding)
    if not isinstance(revision, int) or revision < 1:
        raise CalibrationInputError("INVALID_REVISION", "revision must be an integer >= 1")
    if trials is not None and not isinstance(trials, Sequence):
        raise CalibrationInputError("MALFORMED_TRIALS", "trials must be a sequence")
    if trials is None:
        trials = []

    rest_ref = summarize_rest(rest, config=cfg_all)
    summaries, flex_channel, emg_reference, mount_axis = evaluate_trials(
        trials, rest_ref.estimates, cfg_all
    )

    # Channel capabilities -------------------------------------------------
    rest_ok = rest_ref.status == "valid"
    emg_est = rest_ref.estimates.get("emg")
    gyro_est = rest_ref.estimates.get("gyro")

    emg_channel = {
        "calibrated": bool(rest_ok and emg_est),
        "reason": None if (rest_ok and emg_est) else ("rest_not_valid" if not rest_ok else "missing_channel"),
        "rest_mean_uV": (emg_est or {}).get("mean_uV"),
        "rest_sigma_uV": (emg_est or {}).get("sigma_uV"),
        "rest_rms_uV": (emg_est or {}).get("rms_uV"),
        "ref_p50_uV": emg_reference.get("p50_uV"),
        "ref_p90_uV": emg_reference.get("p90_uV"),
        "ref_method": emg_reference.get("method"),
        "ref_reason": emg_reference.get("reason"),
    }
    gyro_channel = {
        "calibrated": bool(rest_ok and gyro_est),
        "reason": None if (rest_ok and gyro_est) else ("rest_not_valid" if not rest_ok else "missing_channel"),
        "bias_rad_s": (gyro_est or {}).get("bias_rad_s"),
        "sigma_rad_s": (gyro_est or {}).get("sigma_rad_s"),
    }

    flex_out = dict(flex_channel)
    if not rest_ok:
        flex_out["calibrated"] = False
        flex_out["polarity"] = None
        flex_out["reason"] = "rest_not_valid"
    flex_channel = flex_out

    rotation = solve_mount_rotation(posture_constraints, config=cfg_all)
    mount = {
        **mount_axis,
        "rotation": rotation,
        "calibrated": bool(rotation.get("calibrated")),
    }
    if not rotation.get("calibrated"):
        mount["reason"] = rotation.get("reason") or mount_axis.get("reason")

    gain = _build_gain(personal_reference, emg_reference, flex_channel)

    # Times / identifiers --------------------------------------------------
    rest_end = _coverage_end(rest) if isinstance(rest, Mapping) else None
    trial_ends = [
        e
        for e in (_coverage_end(t) for t in trials if isinstance(t, Mapping))
        if e is not None
    ]
    latest = max([e for e in [rest_end, *trial_ends] if e is not None], default=0.0)
    if valid_from_ms is None:
        vf = float(latest)
    else:
        vf = float(valid_from_ms)
    if not math.isfinite(vf) or vf < 0 or vf > _MAX_SAFE_INT:
        raise CalibrationInputError("INVALID_TIME", "valid_from_ms must be a finite session ms in [0, 2^53-1]")
    if valid_to_ms is not None and (not math.isfinite(float(valid_to_ms)) or float(valid_to_ms) <= vf):
        raise CalibrationInputError("INVALID_INTERVAL", "valid_to_ms must be > valid_from_ms")

    if calibration_id is None:
        digest = hashlib.sha256(
            f"a04.calibration|{binding['id']}|{binding['session_id']}|{binding['device_id']}|{revision}".encode("utf-8")
        ).hexdigest()[:16]
        calibration_id = f"cal-a04-{digest}"
    if not isinstance(calibration_id, str) or not calibration_id:
        raise CalibrationInputError("INVALID_CALIBRATION_ID", "calibration_id must be a non-empty string")

    source_ids: list[str] = []
    for s in rest.get("source_ids", ()) if isinstance(rest, Mapping) else ():
        source_ids.append(str(s))
    for t in trials:
        if isinstance(t, Mapping):
            for s in t.get("source_ids", ()):
                source_ids.append(str(s))
    source_ids.append(str(binding["id"]))
    source_ids = list(dict.fromkeys(source_ids))
    if not source_ids:
        source_ids = [str(binding["id"])]

    reasons = tuple(rest_ref.reasons)
    parameters: dict[str, Any] = {
        "algorithm_version": str(cfg_all["algorithm_version"]),
        "config_version": str(cfg_all["config_version"]),
        "contract_version": str(cfg_all["contract_version"]),
        "reasons": list(reasons),
        "channels": {
            "emg": emg_channel,
            "gyro": gyro_channel,
            "flex": flex_channel,
            "mount": mount,
        },
        "rest": rest_ref.to_dict(),
        "trials": summaries,
        "emg_reference": emg_reference,
        "gain": gain,
        "notes": [
            "deployment standard calibration: rest + 3 verified trials; not historical first-5s",
            "FLEX polarity gate only: use_flex iff channels.flex.calibrated and polarity in {+1,-1}",
            "R_mount solved only with posture constraints; otherwise main_axis_device retained",
            "thresholds are example defaults in configs/A04/calibration.json; not validated on real rewear data",
        ],
    }

    record: dict[str, Any] = {
        "schema_version": "1.0.0",
        "record_type": "calibration",
        "id": calibration_id,
        "revision": int(revision),
        "source_ids": source_ids,
        "event_time_ms": vf,
        "available_at_ms": vf,
        "revision_time_ms": vf,
        "device_id": str(binding["device_id"]),
        "binding_segment_id": str(binding["id"]),
        "session_id": str(binding["session_id"]),
        "calibration_version": str(cfg_all["algorithm_version"]),
        "method": "rest_reference_three_trials_flex_polarity_v1",
        "parameters": parameters,
        "valid_from_ms": vf,
        "valid_to_ms": float(valid_to_ms) if valid_to_ms is not None else None,
        "status": rest_ref.status,
    }
    return Calibration.from_record(record)
