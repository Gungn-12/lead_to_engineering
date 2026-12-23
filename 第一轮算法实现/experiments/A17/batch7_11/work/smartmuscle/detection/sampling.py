"""A08 100 场全局抽样表（sessions.csv 原序、seed=20261130）。

规则（任务书 §2 / A18 IN-12）：

* 以 **sessions.csv 原始 100 行顺序** 创建且只创建一次
  ``default_rng(20261130)``；
* 逐场 ``sort(rng.choice(3600, 240, replace=False))``；
* 得到 100×240 索引表；它只依赖样本数量与种子，不使用标签或信号；
* 单折调用也必须按原序重建/复用整张表，绝不可只给训练人抽 95 场而
  跳过留出场次的随机数消耗。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence
import hashlib
import json

import numpy as np

from .config import (
    SAMPLES_PER_SESSION,
    SAMPLING_SEED,
    N_BINS,
    N_SESSIONS,
    FoldSpec,
    DetectorConfigError,
)


def global_sample_indices(
    n_sessions: int = N_SESSIONS,
    n_bins: int = N_BINS,
    k: int = SAMPLES_PER_SESSION,
    seed: int = SAMPLING_SEED,
) -> np.ndarray:
    """严格按原顺序生成 ``(n_sessions,k)`` int32 全局抽样索引表。"""

    if n_sessions <= 0 or n_bins <= 0 or not (0 < k <= n_bins):
        raise DetectorConfigError("invalid_sampling", "require n_sessions>0, n_bins>0, 0<k<=n_bins")
    rng = np.random.default_rng(int(seed))
    rows: list[np.ndarray] = []
    for _ in range(int(n_sessions)):
        rows.append(np.sort(rng.choice(int(n_bins), int(k), replace=False)).astype(np.int32))
    table = np.stack(rows, axis=0)
    return table


def sample_indices_from_table(table: np.ndarray, row: int) -> np.ndarray:
    return np.asarray(table[int(row)], dtype=np.int32)


def table_digest(table: np.ndarray) -> dict[str, str]:
    """确定性摘要：总表字节 + 每行行序字符串。"""

    a = np.ascontiguousarray(np.asarray(table, dtype="<i4"))
    table_sha = hashlib.sha256(a.tobytes()).hexdigest()
    row_text = "\n".join(",".join(str(int(x)) for x in r) for r in a)
    row_sha = hashlib.sha256(row_text.encode("ascii")).hexdigest()
    return {"table_sha256": table_sha, "row_order_sha256": row_sha}


def table_summary(table: np.ndarray, seed: int = SAMPLING_SEED) -> dict[str, Any]:
    a = np.asarray(table)
    return {
        "seed": int(seed),
        "shape": [int(a.shape[0]), int(a.shape[1])],
        "per_session_samples": int(a.shape[1]) if a.ndim == 2 else None,
        "bins_per_session": int(max(int(x) for x in a.ravel())) + 1 if a.size else 0,
        "row_order": "sessions.csv original 100-row order",
        "sorted_rows": bool(all(np.all(a[i, 1:] > a[i, :-1]) for i in range(a.shape[0]))),
        "dtype": str(a.dtype),
        **table_digest(a),
    }


def fold_sample_rows(
    fold: FoldSpec | Mapping[str, Any],
    table: np.ndarray | None = None,
    *,
    session_index_by_csv_line: Mapping[int, int] | None = None,
) -> dict[str, Any]:
    """为单折解析跨全 100 场的抽样表并返回训练人的抽样行。

    ``fold`` 的 rows 是 A03 ``sessions_csv_line``（1 起物理行号，2..101）。
    ``session_index_by_csv_line`` 把行号映射到 0..99 原序 index；缺省按
    ``line-2`` 的原数据约定。若未提供 table，必须在这里重建**整张**表（不
    因 test_rows 而少抽 RNG 消耗）。
    """

    spec = fold if isinstance(fold, FoldSpec) else FoldSpec.from_mapping(fold)
    if table is None:
        table = global_sample_indices()
    table = np.asarray(table)
    if table.shape[0] != N_SESSIONS or table.shape[1] != SAMPLES_PER_SESSION:
        raise DetectorConfigError(
            "invalid_sampling", f"global table must be {N_SESSIONS}x{SAMPLES_PER_SESSION}, got {table.shape}"
        )
    mapping = session_index_by_csv_line
    def idx(line: int) -> int:
        if mapping is not None:
            if int(line) not in mapping:
                raise DetectorConfigError("invalid_fold", f"csv line {line} not in dataset index")
            return int(mapping[int(line)])
        return int(line) - 2

    train_idx = [idx(x) for x in spec.train_rows]
    test_idx = [idx(x) for x in spec.test_rows]
    if any(i < 0 or i >= N_SESSIONS for i in train_idx + test_idx):
        raise DetectorConfigError("invalid_fold", "fold rows map outside 0..99")
    return {
        "fold_id": spec.fold_id,
        "train_session_indices": train_idx,
        "test_session_indices": test_idx,
        "train_rows": table[train_idx].copy(),
        "test_rows": table[test_idx].copy(),
        "table": table,
        "summary": table_summary(table),
    }


def sample_payload_digest(meta: Mapping[str, Any]) -> str:
    blob = json.dumps(meta, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


__all__ = [
    "fold_sample_rows", "global_sample_indices", "sample_indices_from_table",
    "sample_payload_digest", "table_digest", "table_summary",
]
