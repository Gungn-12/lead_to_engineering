"""A03 测试用小数据根（完全合成，仅在本目录与 tmp 使用）。

结构仿照真实 D 的资料层：场次索引.csv + sessions.csv + 3 路最小 CSV。
CSV 网格符合 A02 标称频率：EMG 500 Hz (2ms)、IMU 100 Hz (10ms)、FLEX 50 Hz (20ms)。
"""

from __future__ import annotations

import csv
from pathlib import Path

SESSIONS_REL = Path("右大臂五动作训练记录/五动作_时序与标签/sessions.csv")

ROWS = (
    ("S1", "curl", "坐姿屈肘"),
    ("S2", "curl", "坐姿屈肘"),
    ("S1", "fly", "平板哑铃飞鸟"),
    ("S2", "fly", "平板哑铃飞鸟"),
)

IMU_HEADER = ["t_ms", "ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s", "mx_uT", "my_uT", "mz_uT"]


def _write(path: Path, header, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def make_mini_dataset(base: Path, *, anonymous_paths: bool = False) -> Path:
    """在 base/D 建 2 人 × 2 动作 = 4 场的最小数据集，返回 D 路径。"""

    d = Path(base) / "五动作成品数据与评估"
    sessions_csv = d / SESSIONS_REL
    sessions_csv.parent.mkdir(parents=True, exist_ok=True)

    s_rows = []
    i_rows = []
    for k, (subject, exercise, zh) in enumerate(ROWS):
        if anonymous_paths:
            rel_dir = f"anon/item_{k:02d}"
        else:
            rel_dir = f"{exercise}/{subject}"
        emg_rel = f"{rel_dir}/e.csv"
        imu_rel = f"{rel_dir}/i.csv"
        flex_rel = f"{rel_dir}/f.csv"
        sessions_csv.parent.joinpath(emg_rel).parent  # no-op
        # 用同一目录写三种文件；sessions.csv 的路径相对其所在目录
        _write(
            sessions_csv.parent / emg_rel,
            ["t_ms", "emg_uV"],
            [[i * 2, round(1.0 + k + i * 0.1, 3)] for i in range(4)],
        )
        _write(
            sessions_csv.parent / imu_rel,
            IMU_HEADER,
            [[i * 10] + [round(k + i * 0.01 + j, 3) for j in range(9)] for i in range(4)],
        )
        _write(
            sessions_csv.parent / flex_rel,
            ["t_ms", "flex_adc"],
            [[i * 20, 1000 + k * 10 + i] for i in range(4)],
        )
        s_rows.append([subject, exercise, zh, "360", "3", emg_rel, imu_rel, flex_rel])
        i_rows.append(
            {
                "subject": subject,
                "exercise": exercise,
                "exercise_zh": zh,
                "duration_s": "360",
                "sets": "3",
                "raw_emg": str((sessions_csv.parent / emg_rel).relative_to(d)),
                "raw_imu": str((sessions_csv.parent / imu_rel).relative_to(d)),
                "raw_flex": str((sessions_csv.parent / flex_rel).relative_to(d)),
            }
        )

    with sessions_csv.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["subject", "exercise", "exercise_zh", "duration_s", "sets", "emg_file", "imu_file", "flex_file"])
        w.writerows(s_rows)

    index_csv = d / "场次索引.csv"
    fields = ["subject", "exercise", "exercise_zh", "duration_s", "sets", "raw_emg", "raw_imu", "raw_flex"]
    with index_csv.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(i_rows)
    return d
