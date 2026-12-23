"""A03 身份/标签隔离：推理侧只拿 A02 的去标签 ``InferenceView``。

边界
----
* 有标签 manifest（``datasets.manifest``）包含 subject/exercise/路径/行号，
  只允许资料核对、训练/打分使用；
* ``inference_descriptors(manifest)`` 是纯匿名输入清单：只有 A02
  ``opaque_session_id(subject, exercise)`` 与通道名/名义频率，无 subject、
  exercise、文件路径、行号、true class、阶段/计划/反馈；
* ``load_inference_view(entry, mode="csv")`` 真正走 A02
  ``load_session(...).inference_view()``（匿名 stream_id/continuity_id）；
* ``inference_payload(view)`` 是数值/时间输入，绝不含原身份/路径/标签。

注意：A02 的 opaque token 是 (subject, exercise) 的 sha256 截断，可被 100 个
组合枚举；它是“去文本标签”，不是强隐私保证。本模块不把它称为匿名化保证。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

from smartmuscle.acquisition import (
    CSV_NOMINAL_FS_HZ,
    CSV_UNITS,
    InferenceView,
    load_session,
)

from .manifest import DatasetManifest, canonical_digest

INFERENCE_SCHEMA_VERSION = "a03.inference_manifest.v1"
FORBIDDEN_INFERENCE_KEYS = frozenset(
    {
        "subject",
        "exercise",
        "exercise_zh",
        "class_label",
        "true_class",
        "label",
        "labels",
        "emg_file",
        "imu_file",
        "flex_file",
        "raw_emg",
        "raw_imu",
        "raw_flex",
        "sessions_csv_line",
        "source_paths",
        "index_meta",
        "path",
        "paths",
        "flag",
        "artifact_flag",
    }
)

CHANNEL_AXES = {"emg": 1, "imu": 9, "flex": 1}


def inference_descriptors(manifest: DatasetManifest) -> list[dict[str, Any]]:
    """匿名输入清单：按 input_id 排序，不含原行序（避免行序泄漏）。"""

    items = []
    for e in manifest.sessions:
        items.append(
            {
                "input_id": e.session_id,
                "streams": {
                    ch: {
                        "nominal_rate_hz": float(CSV_NOMINAL_FS_HZ[ch]),
                        "axes": CHANNEL_AXES[ch],
                        "units": list(CSV_UNITS[ch]),
                    }
                    for ch in ("emg", "imu", "flex")
                },
            }
        )
    items.sort(key=lambda x: x["input_id"])
    return items


def build_inference_manifest(manifest: DatasetManifest) -> dict[str, Any]:
    inputs = inference_descriptors(manifest)
    return {
        "schema_version": INFERENCE_SCHEMA_VERSION,
        "module_version": manifest.module_version,
        "input_count": len(inputs),
        "ordering": "sorted by opaque input_id (NOT sessions.csv order)",
        "inputs": inputs,
        "descriptor_digest": canonical_digest(inputs),
        "contains_identity_or_label_fields": False,
    }


def load_inference_view(entry: Any, *, mode: str = "csv", config: Any = None) -> InferenceView:
    """调用 A02 实际加载器加载一场，并返回**去标签** InferenceView。

    ``entry`` 为 ``datasets.manifest.SessionEntry``（有 ``session_source()``）。
    不返回 LoadedSession（后者含 subject/exercise/index_meta）。CSV 模式只
    有会话 ms、无设备 µs/clock；这些 None 由 A02 如实给出。
    """

    loaded = load_session(entry.session_source(), mode=mode, config=config)
    return loaded.inference_view()


def _num(value: Any) -> Any:
    if isinstance(value, tuple):
        return [_num(v) for v in value]
    if isinstance(value, list):
        return [_num(v) for v in value]
    return value


def inference_payload(view: InferenceView) -> dict[str, Any]:
    """把 A02 InferenceView 展开成仅含输入数据的 JSON 友好 dict。"""

    streams: dict[str, Any] = {}
    for ch in ("emg", "imu", "flex"):
        s = view.streams[ch]
        streams[ch] = {
            "sample_rate_hz": float(s.sample_rate_hz),
            "axes": int(s.axes),
            "axis_names": list(s.axis_names),
            "units": list(s.units),
            "t_session_ms": list(s.t_session_ms),
            "values": _num(s.values),
            "seq": list(s.seq),
            "sample_index": list(s.sample_index),
            "t_device_us": None if s.t_device_us is None else list(s.t_device_us),
            "continuity_ids": list(s.continuity_ids),
            "warmup": list(s.warmup),
            "filtered": bool(s.filtered),
        }
    return {
        "input_id": view.session_id,
        "clock": view.clock.to_dict() if view.clock is not None else None,
        "streams": streams,
    }


def inference_payload_digest(view: InferenceView) -> str:
    """包含 input_id 的完整预测输入摘要（路径匿名化后应保持相同）。"""

    return canonical_digest(inference_payload(view))


def stream_content_digest(view: InferenceView) -> str:
    """只对数值/时间/连续性掩码取摘要，**不含** input_id/stream_id/path。

    用于验证“把文件路径换成匿名 id 后预测输入相同”。
    """

    streams: dict[str, Any] = {}
    for ch in ("emg", "imu", "flex"):
        s = view.streams[ch]
        streams[ch] = {
            "sample_rate_hz": float(s.sample_rate_hz),
            "axes": int(s.axes),
            "axis_names": list(s.axis_names),
            "units": list(s.units),
            "t_session_ms": list(s.t_session_ms),
            "values": _num(s.values),
            "seq": list(s.seq),
            "sample_index": list(s.sample_index),
            "t_device_us": None if s.t_device_us is None else list(s.t_device_us),
            "warmup": list(s.warmup),
        }
    return canonical_digest(streams)


def find_forbidden_keys(obj: Any, forbidden: frozenset[str] = FORBIDDEN_INFERENCE_KEYS) -> list[str]:
    """递归找推理 payload 中的禁用键。"""

    hits: list[str] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if str(k) in forbidden:
                hits.append(str(k))
            hits.extend(find_forbidden_keys(v, forbidden))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            hits.extend(find_forbidden_keys(v, forbidden))
    return hits


__all__ = [
    "CHANNEL_AXES",
    "FORBIDDEN_INFERENCE_KEYS",
    "INFERENCE_SCHEMA_VERSION",
    "build_inference_manifest",
    "find_forbidden_keys",
    "inference_descriptors",
    "inference_payload",
    "inference_payload_digest",
    "load_inference_view",
    "stream_content_digest",
]
