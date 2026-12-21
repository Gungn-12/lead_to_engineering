"""SmartMuscle 第一轮 A03 数据集入口（contract 1.0.0）。

公共入口
--------
``iter_sessions(root)`` -> 按 sessions.csv 原行序迭代 SessionEntry
``build_manifest(root)`` -> DatasetManifest（含输入摘要/行号/摘要值）
``loso_splits(index)`` -> 20 折按人留一清单（带 sessions.csv 原行号）

标签（训练/打分侧，绝不给推理器）
--------------------------------
``datasets.labels.reference_events(manifest)``；终点 = pause_start_ms，
turn = ecc_start_ms。阶段/伪迹在独立表中。

推理隔离
--------
``datasets.isolation.load_inference_view(entry)`` 走 A02
``load_session(...).inference_view()``；``build_inference_manifest`` 仅给
匿名 input_id/通道摘要。
"""

from .manifest import (
    CONTRACT_VERSION,
    MANIFEST_SCHEMA_VERSION,
    MODULE_VERSION,
    DatasetError,
    DatasetManifest,
    SessionEntry,
    build_manifest,
    canonical_digest,
    iter_sessions,
    layout_paths,
    resolve_data_root,
    write_manifest,
)
from .splits import (
    SplitError,
    SplitManifest,
    assert_variants_share_fold,
    loso_splits,
    write_splits,
)
from .labels import (
    build_label_tables,
    label_summary,
    load_artifact_labels,
    load_phase_labels,
    load_rep_labels,
    reference_events,
)
from .isolation import (
    build_inference_manifest,
    find_forbidden_keys,
    inference_descriptors,
    inference_payload,
    inference_payload_digest,
    load_inference_view,
    stream_content_digest,
)

__version__ = MODULE_VERSION
__contract_version__ = CONTRACT_VERSION

__all__ = [
    "CONTRACT_VERSION",
    "DatasetError",
    "DatasetManifest",
    "MANIFEST_SCHEMA_VERSION",
    "MODULE_VERSION",
    "SessionEntry",
    "SplitError",
    "SplitManifest",
    "assert_variants_share_fold",
    "build_inference_manifest",
    "build_label_tables",
    "build_manifest",
    "canonical_digest",
    "find_forbidden_keys",
    "inference_descriptors",
    "inference_payload",
    "inference_payload_digest",
    "iter_sessions",
    "label_summary",
    "layout_paths",
    "load_artifact_labels",
    "load_inference_view",
    "load_phase_labels",
    "load_rep_labels",
    "loso_splits",
    "reference_events",
    "resolve_data_root",
    "stream_content_digest",
    "write_manifest",
    "write_splits",
]
