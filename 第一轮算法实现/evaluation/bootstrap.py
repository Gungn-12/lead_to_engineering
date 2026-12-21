"""A03 按人（受试者）而非按次的配对重抽。

范围
----
默认 ``scope="fixed_model_saved_predictions"``：只对**已保存**的固定模型预测，
按受试者有放回重抽，保留同一人的全部场次/动作相关性。它**不**重新训练模型；
重训练区间（每个重抽样本重拟合模型）本轮未执行，也未被本模块伪称执行。

统计口径
--------
事件 F1 = 2*TP/(N_ref+N_pred)。每个受试者提供 (tp, n_ref, n_pred)；每个
重抽样本用同一组受试者下标同时计算 A/B 两个系统（配对差异），
point = F1_A - F1_B。0/0 的重抽样本不定义，计入 ``undefined_draws`` 后排除。
区间用百分位（2.5/97.5），默认种子 20261219，draws=10000（来源：历史
``复算自动分段与分类.py``；这里只作固定预测区间，不是重训区间）。

随机引擎
--------
* ``stdlib``：纯标准库 random.Random(seed)，跨机器可复现；
* ``numpy_pcg64``：可选，仅当本机有 numpy 时，与历史脚本
  ``np.random.default_rng(seed).integers(0,k,size=(draws,k))`` 完全同序列，
  用于复现历史 PCG64 区间。包本体不依赖 numpy。
"""

from __future__ import annotations

import math
import random
from typing import Any, Mapping, Sequence

DEFAULT_SEED = 20261219
DEFAULT_DRAWS = 10000
FIXED_MODEL_SCOPE = "fixed_model_saved_predictions"
RETRAIN_SCOPE = "retraining_not_run"


class BootstrapError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _quantile(sorted_vals: Sequence[float], q: float) -> float | None:
    n = len(sorted_vals)
    if n == 0:
        return None
    if n == 1:
        return float(sorted_vals[0])
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac)


def _coerce_counts(counts_by_subject: Mapping[str, Mapping[str, Any] | Sequence[Any]]) -> tuple[list[str], list[float], list[float]]:
    """返回 (subjects, tp, den)，den = n_ref+n_pred。输入可含 n_ref/n_pred 或 denominator。"""

    if not counts_by_subject:
        raise BootstrapError("empty_subjects", "bootstrap needs at least one subject")
    subs = sorted(counts_by_subject)
    tps: list[float] = []
    dens: list[float] = []
    for s in subs:
        c = counts_by_subject[s]
        if isinstance(c, Mapping):
            if "tp" not in c:
                raise BootstrapError("missing_tp", f"subject {s} lacks tp")
            tp = float(c["tp"])
            if "denominator" in c and c["denominator"] is not None:
                den = float(c["denominator"])
            else:
                if "n_ref" not in c or "n_pred" not in c:
                    raise BootstrapError("missing_denominator", f"subject {s} lacks n_ref/n_pred or denominator")
                den = float(c["n_ref"]) + float(c["n_pred"])
        else:
            seq = list(c)
            if len(seq) != 3:
                raise BootstrapError("bad_counts", f"subject {s} must be (tp,n_ref,n_pred)")
            tp = float(seq[0])
            den = float(seq[1]) + float(seq[2])
        if not (math.isfinite(tp) and math.isfinite(den)) or tp < 0 or den < 0 or tp > den:
            raise BootstrapError("bad_counts", f"subject {s}: invalid tp={tp}, denominator={den}")
        tps.append(tp)
        dens.append(den)
    return subs, tps, dens


def _draw_indices(n_subjects: int, draws: int, seed: int, engine: str) -> list[list[int]]:
    if engine == "stdlib":
        rng = random.Random(seed)
        return [[rng.randrange(n_subjects) for _ in range(n_subjects)] for _ in range(draws)]
    if engine == "numpy_pcg64":
        try:
            import numpy as np  # type: ignore
        except ImportError as exc:  # pragma: no cover - optional
            raise BootstrapError("numpy_unavailable", "numpy_pcg64 engine requires local numpy optional") from exc
        rng = np.random.default_rng(seed)
        ix = rng.integers(0, n_subjects, size=(draws, n_subjects))
        return ix.tolist()
    raise BootstrapError("unknown_engine", f"unknown bootstrap engine {engine!r}")


def bootstrap_f1(
    counts_by_subject: Mapping[str, Mapping[str, Any] | Sequence[Any]],
    *,
    seed: int = DEFAULT_SEED,
    draws: int = DEFAULT_DRAWS,
    engine: str = "stdlib",
) -> dict[str, Any]:
    """固定模型 F1 的按人 bootstrap 百分位区间。"""

    if draws < 1:
        raise BootstrapError("invalid_draws", "draws must be >= 1")
    subs, tps, dens = _coerce_counts(counts_by_subject)
    k = len(subs)
    point_den = sum(dens)
    point = (2 * sum(tps) / point_den) if point_den > 0 else None
    draws_idx = _draw_indices(k, draws, seed, engine)
    vals: list[float] = []
    undef = 0
    for ix in draws_idx:
        t = sum(tps[i] for i in ix)
        d = sum(dens[i] for i in ix)
        if d <= 0:
            undef += 1
            continue
        vals.append(2 * t / d)
    vals.sort()
    return {
        "point": point,
        "ci_low": _quantile(vals, 0.025),
        "ci_high": _quantile(vals, 0.975),
        "seed": int(seed),
        "draws": int(draws),
        "valid_draws": len(vals),
        "undefined_draws": undef,
        "unit": "subject",
        "scope": FIXED_MODEL_SCOPE,
        "engine": engine,
        "n_subjects": k,
        "resampling": "subjects with replacement, all rows of a subject retained",
        "retraining_performed": False,
    }


def paired_bootstrap_f1_difference(
    counts_a: Mapping[str, Mapping[str, Any] | Sequence[Any]],
    counts_b: Mapping[str, Mapping[str, Any] | Sequence[Any]],
    *,
    seed: int = DEFAULT_SEED,
    draws: int = DEFAULT_DRAWS,
    engine: str = "stdlib",
) -> dict[str, Any]:
    """同一组受试者下标同时算 A/B，返回 F1_A - F1_B 的 95% 百分位区间。"""

    if draws < 1:
        raise BootstrapError("invalid_draws", "draws must be >= 1")
    subs_a, tp_a, den_a = _coerce_counts(counts_a)
    subs_b, tp_b, den_b = _coerce_counts(counts_b)
    if subs_a != subs_b:
        missing = sorted(set(subs_a) ^ set(subs_b))
        raise BootstrapError("subject_mismatch", f"A/B subject sets differ: {missing[:10]}")
    k = len(subs_a)
    pa = (sum(2 * t for t in tp_a) / sum(den_a)) if sum(den_a) > 0 else None
    pb = (sum(2 * t for t in tp_b) / sum(den_b)) if sum(den_b) > 0 else None
    point = None if pa is None or pb is None else pa - pb
    draws_idx = _draw_indices(k, draws, seed, engine)
    diffs: list[float] = []
    undef = 0
    for ix in draws_idx:
        da = sum(den_a[i] for i in ix)
        db = sum(den_b[i] for i in ix)
        if da <= 0 or db <= 0:
            undef += 1
            continue
        fa = 2 * sum(tp_a[i] for i in ix) / da
        fb = 2 * sum(tp_b[i] for i in ix) / db
        diffs.append(fa - fb)
    diffs.sort()
    return {
        "point": point,
        "ci_low": _quantile(diffs, 0.025),
        "ci_high": _quantile(diffs, 0.975),
        "seed": int(seed),
        "draws": int(draws),
        "valid_draws": len(diffs),
        "undefined_draws": undef,
        "unit": "subject",
        "scope": FIXED_MODEL_SCOPE,
        "engine": engine,
        "n_subjects": k,
        "paired": True,
        "point_a": pa,
        "point_b": pb,
        "resampling": "same subject indices for A and B; all rows of a subject retained",
        "retraining_performed": False,
    }


def counts_from_score_groups(groups: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, int]]:
    """把 ``score_predictions(..., group_by=['subject'])`` 的 groups 转成 bootstrap 输入。"""

    out: dict[str, dict[str, int]] = {}
    for g in groups:
        key = g["key"].get("subject")
        if key is None:
            continue
        ev = g["metrics"].get("event")
        if not ev:
            continue
        c = ev["counts"]
        if not ev["joint"].get("available", True):
            raise BootstrapError("class_not_scored", f"subject {key}: joint unavailable")
        out[str(key)] = {"tp": int(c["joint_tp"]), "n_ref": int(c["n_ref"]), "n_pred": int(c["n_pred"])}
    return out


__all__ = [
    "BootstrapError",
    "DEFAULT_DRAWS",
    "DEFAULT_SEED",
    "FIXED_MODEL_SCOPE",
    "RETRAIN_SCOPE",
    "bootstrap_f1",
    "counts_from_score_groups",
    "paired_bootstrap_f1_difference",
]
