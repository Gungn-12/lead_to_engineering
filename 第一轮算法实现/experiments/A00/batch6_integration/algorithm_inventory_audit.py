#!/usr/bin/env python3
"""A00-B6-I1: algorithm 01–18 entry points, tests, validated scope and gaps.

The inventory is a navigation/coverage map, not a new performance claim.  It
asserts that each named production entry exists and keeps the evidence class
("synthetic", "historical", etc.) explicit.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from typing import Any

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

OUT = Path(__file__).resolve().parent / "algorithm_inventory.json"

ROWS = [
    {
        "id": "01", "name": "分阶段频谱", "owner": "A07",
        "entry": ["emg_features.phase_features", "emg_features.welch_v04",
                  "emg_features.trend_by_phase"],
        "tests": ["tests/unit/A07"], "suite_tests": 73,
        "validated": "三 MDF 固定向量、阶段谱/包络趋势、history_bin256 3173行只读复现",
        "missing": "真实 T1 流/阈值标定；真实 EMG 阶段真值；未接 runtime",
    },
    {
        "id": "02", "name": "重力轨迹", "owner": "A06",
        "entry": ["orientation.update_imu", "orientation.describe_orientation",
                  "orientation.review_class"],
        "tests": ["tests/unit/A06"], "suite_tests": 73,
        "validated": "四元数几何、重力参考、状态机、复判接口；gravity_reference 历史 1239 段可用",
        "missing": "官方 vqf 未安装；真实安装参考/三维姿态；真实起止倾角；复判正增益(0/20)",
    },
    {
        "id": "03", "name": "佩戴校准", "owner": "A04",
        "entry": ["calibration.calibrate", "calibration.summarize_rest",
                  "calibration.update_calibration"],
        "tests": ["tests/unit/A04"], "suite_tests": 74,
        "validated": "合成静息/三次试做/极性/重新佩戴样例；FLEX gate 与状态机",
        "missing": "真实重戴/安装旋转/跨日复测；阈值与真实受试者",
    },
    {
        "id": "04", "name": "运动分类", "owner": "A10",
        "entry": ["classification.extract_features", "classification.train_classifier",
                  "classification.classify_rep", "classification.classify_for_a11"],
        "tests": ["tests/unit/A10"], "suite_tests": 71,
        "validated": "H04 B/BP/SP 保存边界重训（BP 3052/3106）；B5 无 IMU EMG+FLEX 3125 段 LOSO 66.816%",
        "missing": "真实端侧在线；A08 外层边界嵌套重训；A06 正增益复判；真实设备",
    },
    {
        "id": "05", "name": "回落特征", "owner": "A04",
        "entry": ["calibration.analyze_flex", "calibration.Calibration.flex_gate",
                  "calibration.FlexTracker"],
        "tests": ["tests/unit/A04"], "suite_tests": 74,
        "validated": "bottom_release/top_hold/pending/low_snr 样例；未标定 A08 只留无 FLEX 路径",
        "missing": "真实 FLEX 重戴/漂移；真实顶端保持及低信噪比独立标签",
    },
    {
        "id": "06", "name": "肌电活动形状", "owner": "A07",
        "entry": ["emg_features.phase_features", "emg_features.envelope_metrics",
                  "emg_features.trend_by_phase"],
        "tests": ["tests/unit/A07"], "suite_tests": 73,
        "validated": "25点 RMS 包络、21 阶段指标、causal process_emg 固定向量；合成",
        "missing": "真实阶段 EMG、短冲/持续对照实测、T1 装配",
    },
    {
        "id": "07", "name": "电活动与动作起点", "owner": "A12",
        "entry": ["alignment.estimate_onsets", "alignment.time_difference"],
        "tests": ["tests/unit/A12"], "suite_tests": 86,
        "validated": "C1 合成 observed/corrected/delta、误差区间跨零→uncertain；三通道分开",
        "missing": "真实同步时差/采样定位误差；阈值未冻结；无在线 T2",
    },
    {
        "id": "08", "name": "同进度比较", "owner": "A12",
        "entry": ["alignment.fit_progress", "alignment.project_features"],
        "tests": ["tests/unit/A12"], "suite_tests": 86,
        "validated": "2s/4s 同进度 12.5%、逆映射；A07 样例仅附 progress、不改时间/数值/MDF",
        "missing": "真实变速/时移对齐独立验证；复杂 08 映射；真实进度参考",
    },
    {
        "id": "09", "name": "肌电质量", "owner": "A05",
        "entry": ["emg_quality.screen_stream", "emg_quality.assess_rep",
                  "emg_quality.assess_auto_rep"],
        "tests": ["tests/unit/A05"], "suite_tests": 29,
        "validated": "H06 given 6D/9D AP .92336/.93874；A05-B4 auto AP .86888/.87840；T1合成异常",
        "missing": "真实 T1 群体 AP/误报、窗口真值、阈值校准；真实设备",
    },
    {
        "id": "10", "name": "连做拆分", "owner": "A09",
        "entry": ["repetitions.RepetitionLedger.ingest_candidates",
                  "repetitions.RepetitionLedger.resolve_pending",
                  "repetitions.RepetitionLedger.active_reps"],
        "tests": ["tests/unit/A09"], "suite_tests": 94,
        "validated": "H03 3079→3139/双边界3106保存预测复核；真实 A15 同步/交替回执；A13视觉回接",
        "missing": "真实视频/到达流；A15 T4 改配撤回 API（A15-B6-GAP-01）；A00 runtime 注册",
    },
    {
        "id": "11", "name": "举起与下放分相", "owner": "A11",
        "entry": ["phase.turn_candidates", "phase.resolve_phases", "phase.PhaseLedger"],
        "tests": ["tests/unit/A11"], "suite_tests": 68,
        "validated": "H05 3106段 MAE 13.4578/7.3842/37.4236 ms；真实 A13 vision 600ms 路径；合成四阶段",
        "missing": "完整四阶段独立标签；真实视频/A04对象联调；A11 的 A09 版本 pin 已过期需修；T1/runtime",
    },
    {
        "id": "12", "name": "电活动与形变轮廓", "owner": "A10",
        "entry": ["classification.classify_historical_given",
                  "classification.extract_features", "emg_features.whole_session_features"],
        "tests": ["tests/unit/A10"], "suite_tests": 71,
        "validated": "H07给定 L/LR 66.72%/73.34% 消融；B5 no-IMU EMG_FLEX_WS 3125 段 66.816%",
        "missing": "真实无 IMU 部署/端侧；冻结阈值；外层边界嵌套重训；A07 provider 真实实时流",
    },
    {
        "id": "13", "name": "区分节奏变化和速度损失", "owner": "A14",
        "entry": ["performance.assess_tempo", "performance.estimate_velocity_loss"],
        "tests": ["tests/unit/A14"], "suite_tests": 94,
        "validated": "合成 VL 20%/−20%、near-zero ref 拒判、四阶段 tempo、主动慢放门控；A16 回接",
        "missing": "真实编码器/标尺视频/负重；独立真值与阈值；A14 无顶层 quality 供 A16 保守取 min",
    },
    {
        "id": "14", "name": "减速位置与重力矩", "owner": "A14",
        "entry": ["performance.review_moment", "performance.build_reference_observation"],
        "tests": ["tests/unit/A14"], "suite_tests": 94,
        "validated": "10kg×0.3m→29.41995 N·m；三峰 300/500/700ms；未标定→relative_lever",
        "missing": "真实负重质量/重心/尺度/固定机位；真实 EMG envelope；不报净关节力矩",
    },
    {
        "id": "15", "name": "肩肘协同", "owner": "A15",
        "entry": ["coordination.shoulder_arm_metrics", "coordination.decompose_delays"],
        "tests": ["tests/unit/A15"], "suite_tests": 50,
        "validated": "合成 IoU 1/3、覆盖 2/3、空并集、onset ±40/跨零；来源独立标定/参考门控",
        "missing": "真实肩/臂标定、真实同步时钟、真实活动区间；无 runtime",
    },
    {
        "id": "16", "name": "完成次数与达标次数分开", "owner": "A13",
        "entry": ["vision.extract_trajectory", "vision.visual_candidates",
                  "vision.assess_rom", "vision.summarize_rom"],
        "tests": ["tests/unit/A13"], "suite_tests": 63,
        "validated": "12 合成弯举 9/11、11/12、守恒、失败尝试不进分母；真实 A09 候选接口",
        "missing": "真实视频/关键点、机位泛化、真实目标/遮挡率、A11/A16 实际消费者",
    },
    {
        "id": "17", "name": "检查纠正后是否出现新的代偿", "owner": "A16",
        "entry": ["coaching.review_response", "coaching.decide_feedback",
                  "coaching.run_coaching_cycle"],
        "tests": ["tests/unit/A16"], "suite_tests": 116,
        "validated": "Δ6°>MDC4 改善、lean 增加/ROM 缩水不通过、髋遮挡 pending；真实 A13/A14/A15 适配",
        "missing": "真实 MDC/前后各2次、真实视频代偿标签、阈值冻结；无 runtime/T1–T3",
    },
    {
        "id": "18", "name": "双侧不同步", "owner": "A15+A09",
        "entry": ["coordination.pair_bilateral", "coordination.decompose_delays",
                  "repetitions.RepetitionLedger.ingest_pairing_receipts"],
        "tests": ["tests/unit/A15", "tests/unit/A09"], "suite_tests": 50,
        "validated": "合成缺 #5→9 对/1空配、A09 9组/event_units10；alternating按侧不折；near-tie拒绝；A09 26/26",
        "missing": "真实三节点/双侧相机；A09 改配撤回API与leaf校准上下文包装（A15-B6-GAP-01/02）；runtime",
    },
]


def _exists(dotted: str) -> bool:
    module_name, _, remainder = dotted.partition(".")
    current: Any = importlib.import_module("smartmuscle." + module_name)
    if not remainder:
        return True
    try:
        for part in remainder.split("."):
            current = getattr(current, part)
        return True
    except AttributeError:
        return False


def main() -> int:
    missing = []
    for row in ROWS:
        for dotted in row["entry"]:
            if not _exists(dotted):
                missing.append({"algorithm": row["id"], "entry": dotted})
    ids = [row["id"] for row in ROWS]
    payload = {
        "audit": "A00-B6-I1 algorithm 01–18 inventory",
        "source": "algorithm names: SmartMuscle_18项算法实施方案; taskbook A18 §10 scenarios",
        "all_entry_points_resolve": not missing,
        "missing_entry_points": missing,
        "algorithm_count": len(ROWS),
        "algorithm_ids": ids,
        "algorithms": ROWS,
        "coverage_note": "suite counts are whole-suite counts and shared among algorithms; not independent per-algorithm test counts.",
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"algorithm_count": len(ROWS), "all_entry_points_resolve": not missing,
                      "missing": missing}, ensure_ascii=False))
    return 0 if not missing else 1


if __name__ == "__main__":
    raise SystemExit(main())
