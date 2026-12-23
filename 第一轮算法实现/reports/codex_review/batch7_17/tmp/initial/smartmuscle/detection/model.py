"""A08 检测模型：随机森林、因果阈值训练侧选择、模型清单与加载。

历史 ``offline_baseline`` 与因果 ``causal_streaming`` 使用 **独立** 模型、
独立特征版本与独立目录；二者不可互相加载。``fit_detector`` 的签名是
A08-B3-R1 提案（A01 只冻结了名称）。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
import hashlib
import json
import math
import platform

import numpy as np

from .config import (
    CAUSAL_STREAMING,
    config_summary,
    DEFAULT_CAUSAL_THRESHOLDS,
    DEFAULT_THRESHOLD_GRID,
    FEATURE_VERSION_BASELINE,
    FEATURE_VERSION_CAUSAL,
    MODE_COMPONENTS,
    MODES,
    MODEL_SEED,
    MODEL_VERSION,
    MODULE_VERSION,
    CONTRACT_VERSION,
    OFFLINE_BASELINE,
    PROFILES,
    REST_BINS,
    SAMPLES_PER_SESSION,
    SAMPLING_SEED,
    BIN_MS,
    DetectorConfigError,
    FoldSpec,
    load_config,
)
from .features import feature_columns, feature_version
from .sampling import global_sample_indices, table_digest
from .segmentation import hysteresis_segments, match_starts_arrays, mask_to_intervals, true_runs


class DetectorModelError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"[{code}] {message}")


@dataclass
class DetectorModel:
    """一个 (fold, mode, profile) 的检测器。不可变的元数据 + sklearn estimator。"""

    mode: str
    profile: str
    estimator: Any
    feature_version: str
    feature_names: tuple[str, ...]
    feature_units: tuple[str, ...]
    model_id: str
    model_version: str
    fold_id: str
    seed: int
    thresholds: dict[str, Any]
    training: dict[str, Any] = field(default_factory=dict)

    def _check_x(self, X: Any) -> np.ndarray:
        a = np.asarray(X)
        if a.ndim == 1:
            a = a.reshape(1, -1)
        if a.ndim != 2 or a.shape[1] != len(self.feature_names):
            raise DetectorModelError(
                "feature_dimension_mismatch",
                f"{self.model_id}: expected (*,{len(self.feature_names)}), got {a.shape}",
            )
        if not np.isfinite(a).all():
            raise DetectorModelError("non_finite_features", f"{self.model_id}: input contains NaN/Inf")
        return np.asarray(a, dtype=np.float32)

    def _make_prediction_deterministic(self) -> None:
        """T1 消息需逐位稳定：sklearn 森林的多线程 predict 聚合会有末位抖动。

        把已训练模型的预测并行度固定为 n_jobs=1（只影响推理调度，不改树/权重）；
        不改训练时的并行度。这样同一前缀/同一输入的概率逐位一致。
        """

        try:
            if getattr(self.estimator, "n_jobs", 1) not in (1, None):
                self.estimator.n_jobs = 1
        except Exception:
            pass

    @property
    def classes(self) -> tuple[Any, ...]:
        return tuple(getattr(self.estimator, "classes_", ()))

    def predict_proba(self, X: Any) -> np.ndarray:
        """返回全部类别的 ``predict_proba`` 数组（列序 = estimator.classes_）。"""

        x = self._check_x(X)
        self._make_prediction_deterministic()
        proba = np.asarray(self.estimator.predict_proba(x), dtype=np.float64)
        return proba

    def positive_probability(self, X: Any) -> np.ndarray:
        """返回活动类（原始标签 1/True）的概率；列按 ``estimator.classes_`` 查。"""

        classes = list(self.classes)
        if 1 not in classes and True not in classes:
            raise DetectorModelError("positive_class_missing", f"{self.model_id}: classes {classes}")
        idx = classes.index(1) if 1 in classes else classes.index(True)
        return self.predict_proba(X)[:, idx]

    def predict_hard(self, X: Any) -> np.ndarray:
        """sklearn ``predict`` 的硬类别（历史基线用，概率平局时按 argmax）。"""

        x = self._check_x(X)
        self._make_prediction_deterministic()
        return np.asarray(self.estimator.predict(x), dtype=bool)

    def require_streamable(self) -> None:
        if self.profile != CAUSAL_STREAMING:
            raise DetectorModelError(
                "offline_model_not_streamable",
                f"{self.model_id}: profile {self.profile!r} uses future bins; not allowed in T1",
            )

    def card(self, *, file_sha256: str | None = None) -> dict[str, Any]:
        cfg = config_summary()
        return {
            "schema_version": "a08.detector_model_card.v1",
            "config_version": cfg.get("config_version"),
            "config_sha256": cfg.get("config_sha256"),
            "config_parameters": cfg.get("parameters"),
            "module_version": MODULE_VERSION,
            "contract_version": CONTRACT_VERSION,
            "model_id": self.model_id,
            "model_version": self.model_version,
            "profile": self.profile,
            "mode": self.mode,
            "components": list(MODE_COMPONENTS[self.mode]),
            "applicable_path": self.profile,
            "feature_version": self.feature_version,
            "feature_names": list(self.feature_names),
            "feature_units": list(self.feature_units),
            "dimension": len(self.feature_names),
            "seed": int(self.seed),
            "thresholds": self.thresholds,
            "training": self.training,
            "estimator": {
                "class": type(self.estimator).__name__,
                "classes": [int(c) if isinstance(c, (bool, np.bool_, int, np.integer)) else str(c) for c in self.classes],
                "n_estimators": int(getattr(self.estimator, "n_estimators", 0)),
                "max_depth": getattr(self.estimator, "max_depth", None),
                "min_samples_leaf": getattr(self.estimator, "min_samples_leaf", None),
                "max_features": getattr(self.estimator, "max_features", None),
                "random_state": getattr(self.estimator, "random_state", None),
                "n_features_in_": int(getattr(self.estimator, "n_features_in_", 0)),
            },
            "dependencies": _dependency_versions(),
            "file_sha256": file_sha256,
            "streaming_eligible": self.profile == CAUSAL_STREAMING,
            "future_feature_offsets_present": self.profile == OFFLINE_BASELINE,
        }

    def to_jsonable(self, *, file_sha256: str | None = None) -> dict[str, Any]:
        return self.card(file_sha256=file_sha256)


def _dependency_versions() -> dict[str, Any]:
    import sklearn
    import joblib

    return {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scikit_learn": sklearn.__version__,
        "joblib": joblib.__version__,
    }


def _make_rf(n_jobs: int = -1):
    from sklearn.ensemble import RandomForestClassifier

    return RandomForestClassifier(
        n_estimators=36,
        max_depth=11,
        min_samples_leaf=5,
        max_features="sqrt",
        random_state=MODEL_SEED,
        n_jobs=int(n_jobs),
    )


def _resolve_indices(dataset: Any, spec: FoldSpec) -> tuple[list[int], list[int]]:
    """把 A03 的 sessions_csv_line 行号映射到 dataset.sessions 原序 index。"""

    def resolve(line: int) -> int:
        fn = getattr(dataset, "index_from_csv_line", None)
        if callable(fn):
            try:
                return int(fn(int(line)))
            except Exception:
                pass
        idx = int(line) - 2
        n = len(getattr(dataset, "sessions", ()))
        if 0 <= idx < n:
            return idx
        raise DetectorConfigError("invalid_fold", f"cannot resolve sessions.csv line {line}")

    tr = [resolve(x) for x in spec.train_rows]
    te = [resolve(x) for x in spec.test_rows]
    if len(set(tr)) != len(tr) or len(set(te)) != len(te):
        raise DetectorConfigError("invalid_fold", "duplicate sessions in fold")
    if set(tr) & set(te):
        raise DetectorConfigError("invalid_fold", "train/test overlap after resolving")
    n = len(getattr(dataset, "sessions", ()))
    if any(i < 0 or i >= n for i in tr + te):
        raise DetectorConfigError("invalid_fold", "fold index outside dataset")
    return tr, te


def _session_reference_intervals(session: Any) -> tuple[list[float], list[float]]:
    """训练/评估侧参照区间（仅在阈值选择中使用，绝不进推理）。"""

    events = getattr(session, "events", ()) or ()
    if events:
        starts, ends = [], []
        for ev in events:
            s, e = float(ev["start_ms"]), float(ev["end_ms"])
            if e > s:
                starts.append(s)
                ends.append(e)
        if starts:
            order = np.argsort(starts)
            return [starts[i] for i in order], [ends[i] for i in order]
    labels = getattr(session, "labels", None)
    if labels is not None:
        iv = mask_to_intervals(labels)
        return [a for a, _ in iv], [b for _, b in iv]
    return [], []


def _inner_subject_split(dataset: Any, train_indices: Sequence[int]) -> tuple[list[int], list[int]]:
    """确定性内层留出（仅用训练侧人）：每 5 个训练人取第 0/5/10/15 位。"""

    subjects = getattr(dataset, "subjects", None)
    sessions = getattr(dataset, "sessions", None)
    if subjects is None and sessions is not None:
        subjects = tuple(s.subject for s in sessions)
    if subjects is None:
        raise DetectorConfigError("missing_subject", "causal threshold selection needs subjects")
    train_subjects = sorted({str(subjects[i]) for i in train_indices})
    if len(train_subjects) >= 5:
        inner_subj = set(train_subjects[::5])
    elif len(train_subjects) >= 2:
        inner_subj = {train_subjects[-1]}
    else:
        inner_subj = set(train_subjects)
    inner = [i for i in train_indices if str(subjects[i]) in inner_subj]
    fit = [i for i in train_indices if str(subjects[i]) not in inner_subj]
    if not inner or not fit:
        raise DetectorConfigError("inner_split_empty", "inner threshold split has an empty side")
    return fit, inner


def _fit_estimator(features: list[np.ndarray], labels: list[np.ndarray], dataset: Any, profile: str, mode: str,
                   train_indices: Sequence[int], table: np.ndarray, n_jobs: int):
    xs, ys = [], []
    for idx in train_indices:
        F = dataset.window_features(profile, mode, int(idx))
        sel = table[int(idx)]
        xs.append(np.asarray(F[sel], dtype=np.float32))
        ys.append(np.asarray(labels[idx][sel] if hasattr(labels, "__getitem__") else labels[idx][sel], dtype=np.int8))
    X = np.concatenate(xs, axis=0)
    y = np.concatenate(ys, axis=0)
    if len(np.unique(y)) < 2:
        raise DetectorConfigError("single_class_training", "training sample table has only one class")
    est = _make_rf(n_jobs=n_jobs)
    est.fit(X, y)
    return est, int(X.shape[0])


def _fit_estimator_for_indices(dataset: Any, profile: str, mode: str, indices: Sequence[int],
                               table: np.ndarray, n_jobs: int):
    xs, ys = [], []
    for idx in indices:
        F = dataset.window_features(profile, mode, int(idx))
        sel = table[int(idx)]
        xs.append(np.asarray(F[sel], dtype=np.float32))
        lab = dataset.labels(int(idx)) if hasattr(dataset, "labels") else dataset.sessions[int(idx)].labels
        ys.append(np.asarray(lab[sel], dtype=np.int8))
    X = np.concatenate(xs, axis=0)
    y = np.concatenate(ys, axis=0)
    if len(np.unique(y)) < 2:
        raise DetectorConfigError("single_class_training", "inner training table has only one class")
    est = _make_rf(n_jobs=n_jobs)
    est.fit(X, y)
    return est, int(X.shape[0])


def _feature_arrays_for_model(profile: str, mode: str) -> tuple[list[str], list[str]]:
    cols = feature_columns(profile, mode)
    return [c.name for c in cols], [c.unit for c in cols]


def select_causal_thresholds(
    dataset: Any,
    train_indices: Sequence[int],
    mode: str,
    *,
    sample_table: np.ndarray | None = None,
    grid: Mapping[str, Sequence[float]] | None = None,
    n_jobs: int = -1,
    warmup_bins: int = REST_BINS,
    inner_step: int = 5,
) -> dict[str, Any]:
    """在**inner 留出的训练人**上选择 enter/exit/confirm_frames。

    验证信号/标签仅来自训练人；外层留出 5 场完全不参与。内层不达标或缺少
    标签时回退到明确标记 ``unvalidated_example_default`` 的默认值。
    """

    if mode not in MODE_COMPONENTS:
        raise DetectorConfigError("unknown_mode", f"unknown mode {mode!r}")
    cfg = load_config()["parameters"]
    g = dict(DEFAULT_THRESHOLD_GRID) if grid is None else dict(grid)
    table = sample_table if sample_table is not None else global_sample_indices(n_sessions=len(dataset.sessions))
    subjects = tuple(str(s.subject) for s in dataset.sessions)
    train_subjects = sorted({subjects[i] for i in train_indices})
    if len(train_subjects) >= 5 and inner_step < len(train_subjects):
        inner_subj = set(train_subjects[::int(inner_step)])
    elif len(train_subjects) >= 2:
        inner_subj = {train_subjects[-1]}
    else:
        inner_subj = set(train_subjects)
    inner = [i for i in train_indices if subjects[i] in inner_subj]
    fit = [i for i in train_indices if subjects[i] not in inner_subj]
    if not inner or not fit:
        return dict(DEFAULT_CAUSAL_THRESHOLDS, selected_on=[], inner_metrics=None,
                    reason="inner_split_empty")
    try:
        inner_est, n_inner_fit_samples = _fit_estimator_for_indices(
            dataset, CAUSAL_STREAMING, mode, fit, table, n_jobs
        )
    except Exception as exc:  # 训练侧选择失败→保守回退，不泄露测试
        return dict(DEFAULT_CAUSAL_THRESHOLDS, selected_on=[int(x) for x in inner],
                    inner_metrics=None, reason=f"inner_fit_failed:{type(exc).__name__}:{exc}")

    # 缓存每个 inner 场的全 3600 箱概率（内层模型仅训练人，不碰外层测试）。
    probs: dict[int, np.ndarray] = {}
    refs: dict[int, tuple[list[float], list[float]]] = {}
    labels_inner: dict[int, np.ndarray] = {}
    for idx in inner:
        F = dataset.window_features(CAUSAL_STREAMING, mode, int(idx))
        p = np.asarray(inner_est.predict_proba(F), dtype=np.float64)
        classes = list(inner_est.classes_)
        p1 = p[:, classes.index(1) if 1 in classes else classes.index(True)]
        p1[: int(warmup_bins)] = 0.0  # T1 前 50 箱是静息预热，不产生候选
        probs[idx] = p1
        refs[idx] = _session_reference_intervals(dataset.sessions[idx])
        lab = dataset.labels(int(idx)) if hasattr(dataset, "labels") else dataset.sessions[idx].labels
        labels_inner[idx] = np.asarray(lab, dtype=bool)

    best: dict[str, Any] | None = None
    best_key: tuple[float, float, float] | None = None
    n_combos = 0
    for enter in g.get("enter", DEFAULT_THRESHOLD_GRID["enter"]):
        for exit in g.get("exit", DEFAULT_THRESHOLD_GRID["exit"]):
            if float(exit) > float(enter):
                continue
            for confirm in g.get("confirm_frames", DEFAULT_THRESHOLD_GRID["confirm_frames"]):
                confirm_i = int(confirm)
                if confirm_i < 1:
                    continue
                n_combos += 1
                stp = sfp = sfn = dtp = 0
                bin_tp = bin_fp = bin_fn = 0
                for idx in inner:
                    try:
                        segs = hysteresis_segments(
                            probs[idx], enter=float(enter), exit=float(exit), confirm_frames=confirm_i
                        )
                    except ValueError:
                        segs = []
                    ps = [s.start_index * BIN_MS for s in segs]
                    pe = [s.end_index * BIN_MS for s in segs]
                    rs, re = refs[idx]
                    res = match_starts_arrays(rs, ps, tolerance_ms=500.0, ref_ends=re, pred_ends=pe)
                    stp += res["start_tp"]
                    sfp += res["start_fp"]
                    sfn += res["start_fn"]
                    dtp += res.get("double_boundary_tp", 0)
                    # bin-level F1: predictions limited to post-warmup masked bins
                    pred_mask = np.zeros(len(probs[idx]), dtype=bool)
                    for s in segs:
                        pred_mask[s.start_index:s.end_index] = True
                    pred_mask[: int(warmup_bins)] = False
                    lab = labels_inner[idx].copy()
                    lab[: int(warmup_bins)] = False  # 与流式输出可用范围对齐，公平选阈
                    bin_tp += int(np.sum(pred_mask & lab))
                    bin_fp += int(np.sum(pred_mask & ~lab))
                    bin_fn += int(np.sum(~pred_mask & lab))
                n_ref = stp + sfn
                n_pred = stp + sfp
                start_f1 = (2.0 * stp / (n_ref + n_pred)) if (n_ref + n_pred) > 0 else 0.0
                double_f1 = (2.0 * dtp / (n_ref + n_pred)) if (n_ref + n_pred) > 0 else 0.0
                denom = 2 * bin_tp + bin_fp + bin_fn
                bin_f1 = (2.0 * bin_tp / denom) if denom > 0 else 0.0
                key = (round(start_f1, 12), round(double_f1, 12), round(bin_f1, 12))
                if best_key is None or key > best_key:
                    best_key = key
                    best = {
                        "enter": float(enter),
                        "exit": float(exit),
                        "confirm_frames": confirm_i,
                        "source": "training_inner_subject_holdout",
                        "selected_on_session_indices": [int(x) for x in inner],
                        "inner_fit_session_count": len(fit),
                        "inner_fit_sample_count": int(n_inner_fit_samples),
                        "inner_validation_session_count": len(inner),
                        "inner_grid_combinations": None,  # set below
                        "inner_metrics": {
                            "start_tp": int(stp), "start_fp": int(sfp), "start_fn": int(sfn),
                            "double_boundary_tp": int(dtp), "n_ref": int(n_ref), "n_pred": int(n_pred),
                            "start_f1": float(start_f1), "double_boundary_f1": float(double_f1),
                            "bin_tp": int(bin_tp), "bin_fp": int(bin_fp), "bin_fn": int(bin_fn),
                            "bin_f1": float(bin_f1),
                        },
                    }
    if best is None:
        return dict(DEFAULT_CAUSAL_THRESHOLDS, selected_on=[int(x) for x in inner],
                    inner_metrics=None, reason="empty_threshold_grid")
    best["inner_grid_combinations"] = n_combos
    return best


def _sampling_card(table: np.ndarray) -> dict[str, Any]:
    return {
        "seed": int(SAMPLING_SEED),
        "n_sessions": int(table.shape[0]),
        "samples_per_session": int(table.shape[1]),
        "rows": "sessions.csv original order",
        **table_digest(table),
    }


def fit_detector(
    fold: FoldSpec | Mapping[str, Any],
    mode: str,
    profile: str,
    *,
    dataset: Any = None,
    root: str | Path | None = None,
    cache_path: str | Path | None = None,
    select_thresholds: bool = True,
    threshold_grid: Mapping[str, Sequence[float]] | None = None,
    sample_table: np.ndarray | None = None,
    n_jobs: int = -1,
    warmup_bins: int = REST_BINS,
    save_dir: str | Path | None = None,
) -> DetectorModel:
    """按 A03 fold 拟合一个 (mode, profile) 的检测器。

    ``fold``：A03 ``loso_splits`` 的一折（``fold_id/train_rows/test_rows``），
    rows 为 sessions.csv 1 起物理行号。训练仅用 ``train_rows``；``test_rows``
    不参与拟合/阈值选择/归一化。全局 100×240 抽样表总是按原序重建（或传入
    已核验 table），不会跳过留出场次的 RNG 消耗。
    """

    if profile not in PROFILES:
        raise DetectorConfigError("unknown_profile", f"unknown profile {profile!r}")
    if mode not in MODE_COMPONENTS:
        raise DetectorConfigError("unknown_mode", f"unknown mode {mode!r}")
    spec = fold if isinstance(fold, FoldSpec) else FoldSpec.from_mapping(fold)
    if dataset is None:
        from .dataset import load_or_build_dataset

        dataset = load_or_build_dataset(root, cache_path)
    train_i, test_i = _resolve_indices(dataset, spec)
    table = sample_table if sample_table is not None else global_sample_indices(n_sessions=len(dataset.sessions))
    table = np.asarray(table)
    if table.shape[0] != len(dataset.sessions):
        raise DetectorConfigError("invalid_sampling", "sample table row count != dataset sessions")

    # 仅训练人（严格排除 test_i）
    train_i_arr = np.asarray(train_i, dtype=int)
    est, n_train_samples = _fit_estimator_for_indices(
        dataset, profile, mode, train_i_arr.tolist(), table, n_jobs
    )
    names, units = _feature_arrays_for_model(profile, mode)
    fv = feature_version(profile)
    thresholds: dict[str, Any]
    if profile == CAUSAL_STREAMING:
        if select_thresholds:
            thresholds = select_causal_thresholds(
                dataset, train_i_arr.tolist(), mode,
                sample_table=table, grid=threshold_grid, n_jobs=n_jobs,
                warmup_bins=warmup_bins,
            )
        else:
            thresholds = dict(DEFAULT_CAUSAL_THRESHOLDS)
    else:
        thresholds = {
            "decision_rule": "sklearn RandomForestClassifier.predict argmax (binary: positive iff p>0.5)",
            "decision_threshold": 0.5,
            "decision_operator": ">",
            "source": "historical_replication_hard_label",
        }

    model_id = f"a08.{profile}.{mode}.{spec.fold_id}.v{MODEL_VERSION}"
    training = {
        "training_id": model_id,
        "fold_id": spec.fold_id,
        "fold_index": int(spec.fold_index),
        "train_rows_csv_line": [int(x) for x in spec.train_rows],
        "test_rows_csv_line": [int(x) for x in spec.test_rows],
        "train_session_count": len(train_i),
        "test_session_count": len(test_i),
        "train_sampled_rows": int(n_train_samples),
        "data_manifest_digest": getattr(dataset, "manifest_digest", None),
        "dataset_content_digest": getattr(dataset, "content_digest", None),
        "sampling": _sampling_card(table),
        "feature_version": fv,
        "warmup_bins": int(warmup_bins) if profile == CAUSAL_STREAMING else None,
        "selection_used_test_rows": False,
        "sampling_table_consumed_all_sessions": bool(table.shape[0] == len(dataset.sessions)),
    }
    model = DetectorModel(
        mode=mode,
        profile=profile,
        estimator=est,
        feature_version=fv,
        feature_names=tuple(names),
        feature_units=tuple(units),
        model_id=model_id,
        model_version=MODEL_VERSION,
        fold_id=spec.fold_id,
        seed=MODEL_SEED,
        thresholds=thresholds,
        training=training,
    )
    if save_dir is not None:
        save_detector_model(model, save_dir)
    return model


# ---------------------------------------------------------------------------
# 保存/加载/清单
# ---------------------------------------------------------------------------


def model_rel_dir(profile: str, fold_id: str, mode: str, *, kind: str = "loso") -> Path:
    """models/A08/<profile>/<version>/<kind>/<fold_id>/<mode>/"""

    if kind == "loso":
        return Path("models") / "A08" / profile / MODEL_VERSION / "loso" / str(fold_id) / mode
    return Path("models") / "A08" / profile / MODEL_VERSION / kind / mode


def save_detector_model(model: DetectorModel, directory: str | Path) -> dict[str, Any]:
    """写 ``model.joblib`` + ``model_card.json``；返回带文件 SHA-256 的 card。"""

    import joblib

    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    model_path = d / "model.joblib"
    joblib.dump(model, model_path, compress=3)
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    card = model.card(file_sha256=digest)
    card["files"] = {
        "model": "model.joblib",
        "model_sha256": digest,
        "model_size_bytes": model_path.stat().st_size,
    }
    (d / "model_card.json").write_text(
        json.dumps(card, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return card


def load_detector_model(directory: str | Path, *, verify: bool = True) -> DetectorModel:
    import joblib

    d = Path(directory)
    model_path = d / "model.joblib"
    card_path = d / "model_card.json"
    if not model_path.exists() or not card_path.exists():
        raise DetectorModelError("model_missing", f"{d} lacks model.joblib or model_card.json")
    card = json.loads(card_path.read_text(encoding="utf-8"))
    if verify:
        digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
        expected = (card.get("files") or {}).get("model_sha256") or card.get("file_sha256")
        if expected and digest != expected:
            raise DetectorModelError("model_digest_mismatch", f"{d}: sha256 {digest} != {expected}")
    model = joblib.load(model_path)
    if not isinstance(model, DetectorModel):
        raise DetectorModelError("invalid_model_object", f"{d}: not a DetectorModel")
    if verify:
        if model.profile != card.get("profile") or model.mode != card.get("mode"):
            raise DetectorModelError("model_card_mismatch", f"{d}: card/profile/mode mismatch")
    return model


def make_manifest_entry(card: Mapping[str, Any], card_rel_path: str) -> dict[str, Any]:
    return {
        "model_id": card.get("model_id"),
        "model_version": card.get("model_version"),
        "profile": card.get("profile"),
        "mode": card.get("mode"),
        "fold_id": (card.get("training") or {}).get("fold_id"),
        "feature_version": card.get("feature_version"),
        "thresholds": card.get("thresholds"),
        "file_sha256": card.get("file_sha256"),
        "model_path": str(Path(card_rel_path).parent / "model.joblib"),
        "card_path": card_rel_path,
        "streaming_eligible": card.get("streaming_eligible"),
        "future_feature_offsets_present": card.get("future_feature_offsets_present"),
    }


__all__ = [
    "DetectorModel", "DetectorModelError", "fit_detector", "load_detector_model",
    "make_manifest_entry", "model_rel_dir", "save_detector_model",
    "select_causal_thresholds",
]
