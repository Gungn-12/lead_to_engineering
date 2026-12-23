"""A08 读取 A03 折清单/参照与 A02 原生流的适配层。

只做三件事：
1. 用 A03 ``build_manifest`` / ``loso_splits`` / ``reference_events`` 得到
   原始 sessions.csv 行序、折清单与训练标签（标签只进训练桥，不进推理）。
2. 用 A03 ``load_inference_view`` → 真实 A02 ``load_session(...).inference_view()``
   读原始三路流；A08 不读 subject/exercise/计划边界/路径。
3. 在缓存（本角色 experiments/A08/ 下）保存每场 11 列基础特征，再做相应
   profile 的窗口拼接。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
import hashlib
import json
import os

import numpy as np

from .config import (
    BIN_MS,
    FS_HZ,
    MODES,
    N_BINS,
    N_SESSIONS,
    PERIOD_MS,
    SAMPLES_PER_BIN,
    DetectorConfigError,
)
from .features import (
    RestReference,
    build_base_features,
    build_window_features,
)


def default_project_root() -> Path:
    # smartmuscle/detection/dataset.py -> E = parents[2]
    return Path(__file__).resolve().parents[2]


def default_data_root() -> Path:
    env = os.environ.get("SMARTMUSCLE_DATA_ROOT")
    if env:
        return Path(env)
    e = default_project_root()
    candidates = [
        e.parent / "05_训练数据与评估" / "五动作成品数据与评估",
        e / "05_训练数据与评估" / "五动作成品数据与评估",
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def default_cache_dir() -> Path:
    return default_project_root() / "experiments" / "A08" / "cache"


@dataclass
class NativeArrays:
    emg: np.ndarray
    imu: np.ndarray
    flex: np.ndarray
    session_id: str | None = None


def arrays_from_stream_mapping(streams: Mapping[str, Any]) -> NativeArrays:
    """把 InferenceView/多模态 mapping 的 values 转成 numpy（不含标签）。"""

    if hasattr(streams, "streams") and not isinstance(streams, Mapping):
        streams = streams.streams
    if not isinstance(streams, Mapping):
        raise DetectorConfigError("invalid_streams", "streams must be a mapping / InferenceView")

    def get(ch: str) -> Any:
        if ch not in streams:
            raise DetectorConfigError("missing_modality", f"streams lack {ch!r}")
        obj = streams[ch]
        if isinstance(obj, Mapping):
            if "values" in obj:
                obj = obj["values"]
            elif "samples" in obj:
                obj = obj["samples"]
        if hasattr(obj, "values"):
            obj = obj.values
        return np.asarray(obj, dtype=np.float64)

    emg = get("emg").reshape(-1)
    flex = get("flex").reshape(-1)
    imu = get("imu")
    if imu.ndim == 1:
        # 1-D IMU 没有轴信息，无法区分 accel/gyro。
        raise DetectorConfigError("invalid_imu_shape", "IMU array must have axis columns")
    if imu.ndim == 2:
        axes = imu.shape[1]
    elif imu.ndim == 3:
        axes = imu.shape[2]
    else:
        raise DetectorConfigError("invalid_imu_shape", f"bad IMU array shape {imu.shape}")
    if axes not in (6, 9):
        raise DetectorConfigError("invalid_imu_shape", f"IMU needs 6 or 9 axes, got {axes}")
    return NativeArrays(emg=emg, imu=imu, flex=flex)


def arrays_from_native_view(view: Any) -> NativeArrays:
    """实际调用 A02 结果（InferenceView/LoadedSession/NativeStream mapping）。"""

    session_id = getattr(view, "session_id", None)
    if hasattr(view, "inference_view") and not hasattr(view, "streams"):
        view = view.inference_view()
    streams = getattr(view, "streams", view)
    a = arrays_from_stream_mapping(streams)
    a.session_id = session_id
    return a


def validate_nominal_grid(arrays: NativeArrays, *, n_bins: int = N_BINS) -> None:
    """离线特征要求完整 3600×100 ms 网格；不完整在这里显式拒判。"""

    expected = {
        "emg": n_bins * SAMPLES_PER_BIN["emg"],
        "imu": n_bins * SAMPLES_PER_BIN["imu"],
        "flex": n_bins * SAMPLES_PER_BIN["flex"],
    }
    lens = {"emg": len(arrays.emg), "imu": len(arrays.imu), "flex": len(arrays.flex)}
    for ch in ("emg", "imu", "flex"):
        if lens[ch] != expected[ch]:
            raise DetectorConfigError(
                "incomplete_grid",
                f"{ch}: {lens[ch]} samples != {expected[ch]} for {n_bins}x100ms bins",
            )
    if arrays.imu.ndim == 2:
        if arrays.imu.shape[0] != expected["imu"]:
            raise DetectorConfigError("incomplete_grid", "IMU sample rows do not match")
    elif arrays.imu.ndim == 3:
        if arrays.imu.shape[0] != n_bins or arrays.imu.shape[1] != SAMPLES_PER_BIN["imu"]:
            raise DetectorConfigError("incomplete_grid", f"IMU bin shape {arrays.imu.shape[:2]}")


def labels_from_reference_events(
    events: Iterable[Mapping[str, Any]],
    *,
    n_bins: int = N_BINS,
    bin_ms: float = BIN_MS,
) -> np.ndarray:
    """中心 50+100k ms 落入任一 [start_ms,pause_start_ms) 的箱为活动正类。

    与实际复算.py ``t=np.arange(50,360000,100); active |= (t>=start)&(t<pause_start)``
    逐箱一致。事件的 ``end_ms`` 已是 pause_start；不读 raw_end。
    """

    centres = 50.0 + bin_ms * np.arange(n_bins, dtype=np.float64)
    labels = np.zeros(n_bins, dtype=bool)
    for ev in events:
        start = float(ev["start_ms"])
        end = float(ev["end_ms"])
        labels |= (centres >= start) & (centres < end)
    return labels


@dataclass
class SessionBase:
    order: int                    # 0..99 sessions.csv 原序
    csv_line: int                 # 2..101 物理行号
    session_id: str
    subject: str
    exercise: str
    base: dict[str, np.ndarray]   # emg (3600,2), imu (3600,7), flex (3600,2)
    rest: RestReference
    labels: np.ndarray | None = None
    events: tuple[dict[str, Any], ...] = ()


@dataclass
class DetectorDataset:
    """100 场基础特征 + 训练侧标签/参照事件（只给 fit/eval，不进推理）。

    ``sessions`` 始终按 sessions.csv 原始行序。``sessions[i].labels`` 是
    训练/评估侧资料；``window_features`` 是推理侧纯函数，不需要 labels。
    """

    sessions: list[SessionBase]
    manifest_digest: str | None = None
    source: str = "a02_csv+ a03_manifest"
    _window_cache: dict[tuple[str, str, int], np.ndarray] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if len(self.sessions) != N_SESSIONS:
            raise DetectorConfigError("invalid_dataset", f"expected {N_SESSIONS} sessions, got {len(self.sessions)}")
        self._line_to_index = {s.csv_line: i for i, s in enumerate(self.sessions)}

    @property
    def csv_lines(self) -> tuple[int, ...]:
        return tuple(s.csv_line for s in self.sessions)

    @property
    def session_ids(self) -> tuple[str, ...]:
        return tuple(s.session_id for s in self.sessions)

    @property
    def subjects(self) -> tuple[str, ...]:
        return tuple(s.subject for s in self.sessions)

    @property
    def exercises(self) -> tuple[str, ...]:
        return tuple(s.exercise for s in self.sessions)

    def index_from_csv_line(self, line: int) -> int:
        if int(line) not in self._line_to_index:
            raise DetectorConfigError("invalid_fold", f"sessions.csv line {line} not in dataset")
        return self._line_to_index[int(line)]

    def window_features(self, profile: str, mode: str, order: int) -> np.ndarray:
        key = (profile, mode, int(order))
        arr = self._window_cache.get(key)
        if arr is None:
            arr = build_window_features(self.sessions[order].base, mode, profile)
            self._window_cache[key] = arr
        return arr

    def labels(self, order: int) -> np.ndarray:
        s = self.sessions[order]
        if s.labels is None:
            raise DetectorConfigError("missing_labels", f"session {order} has no training labels")
        return s.labels

    def clear_window_cache(self) -> None:
        self._window_cache.clear()


def build_dataset_from_source(root: str | Path | None = None) -> DetectorDataset:
    """实际走 A03 manifest/LOSO 源与 A02 loader 构建 100 场基础特征。"""

    from datasets import build_manifest, iter_sessions, load_inference_view, reference_events

    data_root = Path(root) if root is not None else default_data_root()
    if not data_root.exists():
        raise FileNotFoundError(f"data root missing: {data_root}")
    manifest = build_manifest(data_root)
    entries = list(iter_sessions(data_root))
    if len(entries) != N_SESSIONS:
        raise DetectorConfigError("invalid_dataset", f"iter_sessions gave {len(entries)}")
    refs = reference_events(manifest)
    events_by_sid: dict[str, list[dict[str, Any]]] = {}
    for ev in refs:
        events_by_sid.setdefault(ev["session_id"], []).append(dict(ev))

    sessions: list[SessionBase] = []
    for entry in entries:
        view = load_inference_view(entry)
        arrays = arrays_from_native_view(view)
        validate_nominal_grid(arrays)
        base, rest = build_base_features(arrays.emg, arrays.imu, arrays.flex)
        evs = tuple(events_by_sid.get(entry.session_id, ()))
        labels = labels_from_reference_events(evs) if evs else np.zeros(N_BINS, dtype=bool)
        sessions.append(
            SessionBase(
                order=int(entry.order),
                csv_line=int(entry.sessions_csv_line),
                session_id=entry.session_id,
                subject=entry.subject,
                exercise=entry.exercise,
                base=base,
                rest=rest,
                labels=labels,
                events=evs,
            )
        )
    if [s.order for s in sessions] != list(range(N_SESSIONS)):
        raise DetectorConfigError("bad_session_order", "entries not in sessions.csv original order")
    return DetectorDataset(sessions=sessions, manifest_digest=getattr(manifest, "manifest_digest", None))


def save_dataset_cache(dataset: DetectorDataset, path: str | Path) -> None:
    """把基础特征/标签/静息参考/事件存到 A08 自己的 cache。"""

    import joblib

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(dataset, p, compress=3)


def load_dataset_cache(path: str | Path) -> DetectorDataset:
    import joblib

    return joblib.load(Path(path))


def dataset_cache_path() -> Path:
    return default_cache_dir() / "detector_dataset.v1.joblib"


def load_or_build_dataset(
    root: str | Path | None = None,
    cache_path: str | Path | None = None,
    *,
    rebuild: bool = False,
) -> DetectorDataset:
    p = Path(cache_path) if cache_path is not None else dataset_cache_path()
    if p.exists() and not rebuild:
        return load_dataset_cache(p)
    ds = build_dataset_from_source(root)
    save_dataset_cache(ds, p)
    return ds


def dataset_digest(dataset: DetectorDataset) -> str:
    """轻量内容摘要（manifest + 每场基础特征的 sha256，用于模型卡片）。"""

    h = hashlib.sha256()
    h.update(str(dataset.manifest_digest).encode())
    for s in dataset.sessions:
        h.update(s.session_id.encode())
        for ch in ("emg", "imu", "flex"):
            h.update(np.ascontiguousarray(s.base[ch], dtype=np.float64).tobytes())
        if s.labels is not None:
            h.update(np.ascontiguousarray(s.labels, dtype=np.uint8).tobytes())
    return h.hexdigest()


__all__ = [
    "DetectorDataset", "NativeArrays", "SessionBase", "arrays_from_native_view",
    "arrays_from_stream_mapping", "build_dataset_from_source", "dataset_cache_path",
    "dataset_digest", "default_cache_dir", "default_data_root", "default_project_root",
    "labels_from_reference_events", "load_dataset_cache", "load_or_build_dataset",
    "save_dataset_cache", "validate_nominal_grid",
]
