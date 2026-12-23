"""A04 返回类型：``RestReference`` / ``Calibration`` / ``FlexEvidence``。

三者都不持有隐式全局状态；``Calibration`` 是 contract 1.0.0 ``calibration``
记录（A01 冻结的 30 个 record_type 之一）的轻量只读包装，所有算法细节放在
``record["parameters"]``，因此可以直接用 A01 的 ``validate_record`` 校验与
``to_json`` 序列化。``FlexEvidence`` 是给 A08/A09 的判断证据（不是 A01 的
``evidence`` record；调用方可以把它放进 ``evidence.payload``）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Mapping

from .config import ALGORITHM_VERSION, CONFIG_VERSION, CONTRACT_VERSION


def _plain(value: Any) -> Any:
    """Convert tuples / dataclass-free structures into JSON-native values."""

    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


@dataclass(frozen=True)
class RestReference:
    """静息参考的检查结果与估计值（``summarize_rest`` 的返回）。"""

    status: str  # valid | pending | invalid
    reasons: tuple[str, ...]
    checks: Mapping[str, Any]
    estimates: Mapping[str, Any]
    sample_counts: Mapping[str, int]
    duration_ms: float
    source_ids: tuple[str, ...]
    config_version: str = CONFIG_VERSION
    algorithm_version: str = ALGORITHM_VERSION

    @property
    def usable(self) -> bool:
        return self.status == "valid"

    def to_dict(self) -> dict[str, Any]:
        return _plain(
            {
                "status": self.status,
                "usable": self.usable,
                "reasons": list(self.reasons),
                "checks": self.checks,
                "estimates": self.estimates,
                "sample_counts": self.sample_counts,
                "duration_ms": self.duration_ms,
                "source_ids": list(self.source_ids),
                "config_version": self.config_version,
                "algorithm_version": self.algorithm_version,
            }
        )


@dataclass(frozen=True)
class Calibration:
    """Binds one contract ``calibration`` record with typed accessors.

    ``record`` 必须能被 A01 ``validate_record(record, record_type='calibration')``
    验证通过。所有字段均为只读；调用方如果要改 revision 请调用 ``calibrate``
    重新生成，不要原地修改旧 record。
    """

    record: Mapping[str, Any] = field(repr=False)

    # -- construction -----------------------------------------------------
    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "Calibration":
        from ..core import validate_record

        result = validate_record(record, record_type="calibration")
        if not result.valid:
            first = result.errors[0] if result.errors else None
            code = getattr(first, "code", "INVALID_CALIBRATION")
            path = getattr(first, "path", "$")
            msg = getattr(first, "message", "calibration record is invalid")
            raise ValueError(f"[{code}] {path}: {msg}")
        return cls(record=dict(record))

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "Calibration":
        """Accept either a calibration record or ``{"record": <record>}``."""

        if isinstance(value, Mapping) and value.get("record_type") == "calibration":
            return cls.from_record(value)
        if isinstance(value, Mapping) and isinstance(value.get("record"), Mapping):
            return cls.from_record(value["record"])
        raise ValueError("expected a calibration record mapping")

    def to_record(self) -> dict[str, Any]:
        return _plain(self.record)

    def to_dict(self) -> dict[str, Any]:
        return _plain(self.record)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, allow_nan=False)

    # -- contract fields --------------------------------------------------
    @property
    def id(self) -> str:
        return str(self.record["id"])

    @property
    def calibration_id(self) -> str:
        return self.id

    @property
    def calibration_version(self) -> str:
        return str(self.record["calibration_version"])

    @property
    def session_id(self) -> str:
        return str(self.record["session_id"])

    @property
    def binding_segment_id(self) -> str:
        return str(self.record["binding_segment_id"])

    @property
    def device_id(self) -> str:
        return str(self.record["device_id"])

    @property
    def status(self) -> str:
        return str(self.record["status"])

    @property
    def valid_from_ms(self) -> float:
        return float(self.record["valid_from_ms"])

    @property
    def available_at_ms(self) -> float:
        return float(self.record["available_at_ms"])

    @property
    def revision(self) -> int:
        return int(self.record["revision"])

    @property
    def parameters(self) -> Mapping[str, Any]:
        return self.record["parameters"]

    @property
    def channels(self) -> Mapping[str, Any]:
        return self.parameters.get("channels", {})

    @property
    def reasons(self) -> tuple[str, ...]:
        return tuple(self.parameters.get("reasons", ()))

    @property
    def rest(self) -> Mapping[str, Any]:
        return self.parameters.get("rest", {})

    @property
    def trials(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self.parameters.get("trials", ()))

    @property
    def algorithm_version(self) -> str:
        return str(self.parameters.get("algorithm_version", ALGORITHM_VERSION))

    @property
    def config_version(self) -> str:
        return str(self.parameters.get("config_version", CONFIG_VERSION))

    # -- usability / channel gates ---------------------------------------
    @property
    def usable(self) -> bool:
        return self.status == "valid"

    @property
    def emg_valid(self) -> bool:
        return bool(self.channels.get("emg", {}).get("calibrated", False)) and self.usable

    @property
    def gyro_valid(self) -> bool:
        return bool(self.channels.get("gyro", {}).get("calibrated", False)) and self.usable

    @property
    def flex_valid(self) -> bool:
        return bool(self.channels.get("flex", {}).get("calibrated", False)) and self.usable

    @property
    def flex_polarity(self) -> int | None:
        if not self.flex_valid:
            return None
        pol = self.channels.get("flex", {}).get("polarity")
        return int(pol) if pol in (-1, 1) else None

    @property
    def flex_rest_median_adc(self) -> float | None:
        value = self.channels.get("flex", {}).get("rest_median_adc")
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    @property
    def flex_sigma_adc(self) -> float | None:
        value = self.channels.get("flex", {}).get("sigma_adc")
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    def flex_gate(self) -> dict[str, Any]:
        """A08 路由门：是否允许带 FLEX 的路径。未标定/冲突一律 False。"""

        flex = self.channels.get("flex", {})
        if self.flex_valid and self.flex_polarity in (-1, 1):
            return {"use_flex": True, "reason": None}
        reason = flex.get("reason") or ("calibration_not_valid" if not self.usable else "flex_uncalibrated")
        return {"use_flex": False, "reason": reason}

    def validate(self) -> Any:
        """Return A01 ``ValidationResult`` for ``self.record``."""

        from ..core import validate_record

        return validate_record(self.record, record_type="calibration")


@dataclass(frozen=True)
class FlexEvidence:
    """A04 对一段候选低速区间的形变释放/停顿证据。

    ``decision``（A08/A09 路由键）：

    - ``bottom_release``  低位回落 + 已观察到再加载 → 允许 A09 进入拆分核验；
    - ``top_hold``        高位平台 + 低回落深度 → 严禁拆分，交 A11 单独建段；
    - ``pending_release``  低位回落已出现、再加载尚未观察到 → 待 T3 确认；
    - ``indeterminate``   形态不满足任何明确分支 → 不下拆分许可；
    - ``unavailable``     未标定 / 低信噪比 / 缺口 / 样本不足，带 null 与原因。

    ``split_allowed`` 只对 ``bottom_release`` 为 True；A09 仍独占最终计数。
    """

    decision: str
    status: str  # available | pending | unavailable
    reason: str | None
    split_allowed: bool
    handoff: str | None
    start_ms: float
    end_ms: float
    window_start_ms: float | None
    window_end_ms: float | None
    features: Mapping[str, Any]
    quality: float
    source_ids: tuple[str, ...]
    calibration_id: str | None
    calibration_version: str | None
    binding_segment_id: str | None
    session_id: str | None
    directional_features_available: bool
    algorithm_version: str = ALGORITHM_VERSION
    config_version: str = CONFIG_VERSION
    reasons: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def interval(self) -> dict[str, float]:
        return {"start_ms": self.start_ms, "end_ms": self.end_ms}

    def to_dict(self) -> dict[str, Any]:
        return _plain(
            {
                "algorithm_version": self.algorithm_version,
                "config_version": self.config_version,
                "decision": self.decision,
                "status": self.status,
                "reason": self.reason,
                "reasons": list(self.reasons),
                "split_allowed": self.split_allowed,
                "handoff": self.handoff,
                "interval": {"start_ms": self.start_ms, "end_ms": self.end_ms},
                "window": {
                    "start_ms": self.window_start_ms,
                    "end_ms": self.window_end_ms,
                },
                "features": self.features,
                "quality": self.quality,
                "source_ids": list(self.source_ids),
                "calibration": {
                    "id": self.calibration_id,
                    "version": self.calibration_version,
                },
                "binding_segment_id": self.binding_segment_id,
                "session_id": self.session_id,
                "directional_features_available": self.directional_features_available,
                "notes": list(self.notes),
            }
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, allow_nan=False)


def contract_version() -> str:
    return CONTRACT_VERSION
