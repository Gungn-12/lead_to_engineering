"""独立生成/核对 A18 第 2 批第 1 轮的期望值 fixtures。

用途（从 E 执行）::

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch2_round1/build_expected.py --write
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch2_round1/build_expected.py

- 只调用 A18 自己的 ``reference_math`` / 独立 matcher 与只读 D/R CSV；
  **不导入 evaluation / datasets / smartmuscle**，不调用 A03 配对。
- 顶层 3173/3079/3139/3106/3052、9 行 detector×code、7 模态数值来自任务书
  与只读历史汇总表；逐折细分是 A18 独立重算（golden 只为后续回归，不冒充
  历史实测）。
"""

from __future__ import annotations

import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path


def _root() -> Path:
    # E/experiments/A18/batch2_round1/build_expected.py -> E
    return Path(__file__).resolve().parents[3]


ROOT = _root()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.integration.a18_acceptance import reference_math as rm  # noqa: E402
from tests.integration.a18_acceptance.baseline_acceptance import compute_baseline_actuals  # noqa: E402

EXPECTED_DIR = ROOT / "tests/fixtures/acceptance/expected"
DATA_ROOT = ROOT.parent / "05_训练数据与评估" / "五动作成品数据与评估"
RESEARCH_ROOT = ROOT.parent / "06_算法研究与复算"


def _dump(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _clock(origin_us: str, session_origin_ms: float, rate: float, valid_to_ms: float = 100000.0) -> dict:
    return {
        "id": "clock-acceptance",
        "device_time_origin_us": origin_us,
        "session_time_origin_ms": session_origin_ms,
        "rate": rate,
        "valid_from_ms": 0.0,
        "valid_to_ms": valid_to_ms,
    }


def _stream(fs: float, grid_origin_us: str) -> dict:
    return {"sample_rate_hz": fs, "grid_origin_device_us": grid_origin_us}


def build_coverage_cases() -> dict:
    raw_cases = [
        {
            "id": "COV-01-EMG-250",
            "description": "250 samples @500 Hz from zero grid -> 500 ms covering right; last sample 498 ms",
            "stream": _stream(500.0, "0"),
            "clock_segment": _clock("0", 0.0, 1.0),
            "first_sample_index": 0,
            "sample_count": 250,
        },
        {
            "id": "COV-02-BIGINT-1sample",
            "description": "device grid > 2^53 us; exact integer/Fraction path gives 2 ms for 1 sample @500 Hz",
            "stream": _stream(500.0, "9007199254740993"),
            "clock_segment": _clock("9007199254740993", 0.0, 1.0),
            "first_sample_index": 0,
            "sample_count": 1,
        },
        {
            "id": "COV-03-RATE-1p001-OFFSET",
            "description": "non-zero session origin + rate 1.001: device-time boundary then map; 10 samples skipped",
            "stream": _stream(500.0, "1000000"),
            "clock_segment": _clock("1000000", 250.0, 1.001),
            "first_sample_index": 10,
            "sample_count": 250,
        },
        {
            "id": "COV-04-VIDEO-30Hz",
            "description": "30 Hz, 30 samples from zero -> 1000 ms covering right, not 966.667 ms last-sample time",
            "stream": _stream(30.0, "0"),
            "clock_segment": _clock("0", 0.0, 1.0),
            "first_sample_index": 0,
            "sample_count": 30,
        },
    ]
    cases = []
    for case in raw_cases:
        right = rm.coverage_right_ms(
            case["stream"], case["clock_segment"],
            first_sample_index=case["first_sample_index"], sample_count=case["sample_count"],
        )
        last = rm.last_sample_time_ms(
            case["stream"], case["clock_segment"],
            first_sample_index=case["first_sample_index"], sample_count=case["sample_count"],
        )
        case["expected_right_ms"] = float(right)
        case["expected_last_sample_ms"] = float(last)
        cases.append(case)
    return {
        "schema_version": "a18.acceptance.coverage_cases.v1",
        "rule_source": "A18 任务书 §2 分箱水位与可见时间：N 个样本右界 = map_time(t0_us + N×1e6/fs)；不是末样本/接收时刻",
        "unit": "ms",
        "generator": "experiments/A18/batch2_round1/build_expected.py",
        "cases": cases,
    }


def build_box_closure_cases() -> dict:
    cases = [
        {"id": "BOX-01-exact-end", "watermark_ms": 500.0, "box_end_ms": 500.0, "components_complete": True,
         "available_at_ms": 510.0, "as_of_ms": None, "expected": True},
        {"id": "BOX-02-below-by-1ms", "watermark_ms": 499.0, "box_end_ms": 500.0, "components_complete": True,
         "available_at_ms": 510.0, "as_of_ms": None, "expected": False},
        {"id": "BOX-03-components-incomplete", "watermark_ms": 600.0, "box_end_ms": 500.0, "components_complete": False,
         "available_at_ms": 510.0, "as_of_ms": None, "expected": False},
        {"id": "BOX-04-not-yet-visible", "watermark_ms": 500.0, "box_end_ms": 500.0, "components_complete": True,
         "available_at_ms": 510.0, "as_of_ms": 509.999, "expected": False},
        {"id": "BOX-05-visible-at", "watermark_ms": 500.0, "box_end_ms": 500.0, "components_complete": True,
         "available_at_ms": 510.0, "as_of_ms": 510.0, "expected": True},
        {"id": "BOX-06-watermark-above-end", "watermark_ms": 700.0, "box_end_ms": 500.0, "components_complete": True,
         "available_at_ms": 510.0, "as_of_ms": 600.0, "expected": True},
    ]
    for case in cases:
        got = rm.box_closed(
            case["watermark_ms"], case["box_end_ms"],
            components_complete=case["components_complete"],
            available_at_ms=case["available_at_ms"], as_of_ms=case["as_of_ms"],
        )
        assert got == case["expected"], case
    return {
        "schema_version": "a18.acceptance.box_closure_cases.v1",
        "rule_source": "A18 任务书 §2：100 ms 箱 [s,e) 仅在水位≥e且所需样本完整时闭合；另记 available_at_ms",
        "unit": "ms",
        "generator": "experiments/A18/batch2_round1/build_expected.py",
        "cases": cases,
    }


def build_ledger_sequence() -> dict:
    steps = [
        {"label": "initial", "status": "initial", "accepted": True, "state_changed": True, "effective_watermark_ms": 500.0},
        {"label": "duplicate", "status": "duplicate", "accepted": True, "state_changed": False, "effective_watermark_ms": 500.0},
        {"label": "unchanged", "status": "unchanged", "accepted": True, "state_changed": False, "effective_watermark_ms": 500.0},
        {"label": "rewound", "status": "rewound", "accepted": False, "state_changed": False, "effective_watermark_ms": 500.0},
        {"label": "advance", "status": "advance", "accepted": True, "state_changed": True, "effective_watermark_ms": 600.0},
        {"label": "stale_visibility", "status": "stale_visibility", "accepted": False, "state_changed": False, "effective_watermark_ms": 600.0},
        {"label": "new_segment", "status": "new_segment", "accepted": True, "state_changed": True, "effective_watermark_ms": 400.0},
        {"label": "stale_segment", "status": "stale_segment", "accepted": False, "state_changed": False, "effective_watermark_ms": 400.0},
        {"label": "other_session", "status": "initial", "accepted": True, "state_changed": True, "effective_watermark_ms": 600.0},
    ]
    return {
        "schema_version": "a18.acceptance.watermark_ledger_sequence.v1",
        "rule_source": "A18 任务书 §2：重包不推进、乱序留待补齐、缺口/重启/换路重建水位、同段单调、只在同一连续段内推进；跨 session 隔离",
        "note": "期望由独立状态机语义推演（不是照抄 A01 运行输出）；构造输入见 contracts_acceptance.evaluate CT-08",
        "generator": "experiments/A18/batch2_round1/build_expected.py",
        "steps": steps,
    }


def build_baseline_golden() -> dict:
    actuals = compute_baseline_actuals(ROOT, DATA_ROOT, RESEARCH_ROOT)
    task_numbers = {
        "reference_events": 3173,
        "n_pred_three_route": 3079,
        "n_pred_flex": 3092,
        "n_pred_joint_flex": 3139,
        "start_matched": 3139,
        "double_boundary_tp": 3106,
        "tail": 33,
        "joint_tp_BP": 3052,
        "f1_start": {"numerator": 6278, "denominator": 6312},
        "f1_double_boundary": {"numerator": 6212, "denominator": 6312},
        "f1_joint": {"numerator": 6104, "denominator": 6312},
        "source": "A18 任务书 §2.2 / §5；R/自动分段与分类对照.csv 记录的双边界与联合成功数",
    }
    historical_auto = actuals["historical_auto_table"]
    historical_given = {
        mode: {"accuracy": row["rf_accuracy_reported"], "macro_f1": row["rf_macro_f1_reported"]}
        for mode, row in actuals["historical_given_table"].items()
    }
    golden = {
        "schema_version": "a18.acceptance.baseline_golden.v1",
        "acceptance_version": "A18-B2-R1",
        "rule_version": "A18-RULES-B2-R1",
        "generator": "experiments/A18/batch2_round1/build_expected.py",
        "provenance": (
            "历史期望来自任务书 §2.2 与只读 R/自动分段与分类对照.csv、D/评估/七组模态指标.csv；"
            "逐折/逐人细分由 A18 自写 matcher 独立重算（不使用 A03 evaluation.match_events，"
            "不读取其审计数值作为输入）。"
        ),
        "inputs": actuals["inputs"],
        "historical": {
            "task_numbers": task_numbers,
            "reference_facts": actuals["reference_facts"],
            "auto_segment_table": historical_auto,
            "given_segment": historical_given,
        },
        "independent_note": "folds 是 A18 独立重算的回归 golden（20 折，main 与三路 BP 对比），不是 A03 提供的期望值",
        "folds": actuals["folds"],
        "fold_conservation": actuals["fold_conservation"],
    }
    return golden



def build_support_golden() -> dict:
    four = rm.four_corner_cop([100, 200, 100, 200], [-200, 200, -200, 200], [-100, -100, 100, 100])
    foot = rm.foot_load_indices(330, 270)
    speed = rm.cop_path_speed_mm_per_s(
        [{"t_ms": 0, "x_mm": 0, "y_mm": 0}, {"t_ms": 1000, "x_mm": 3, "y_mm": 4},
         {"t_ms": 2000, "x_mm": 6, "y_mm": 8}]
    )
    phase = rm.contracted_phase_window(100, 600, 20, 30, 150, 590)
    empty = rm.contracted_phase_window(100, 600, 300, 30, 100, 300)
    return {
        "schema_version": "a18.acceptance.support_golden.v1",
        "rule_source": "A18 任务书 §3.3 + A19 任务书 §3.1/§3.7 公式；期望已准备，算法未运行",
        "status": "expected_prepared_algorithm_not_run",
        "SU-02": {
            "input": {"corner_order": ["left_front", "right_front", "left_back", "right_back"],
                      "loads_N": [100, 200, 100, 200], "x_mm": [-200, 200, -200, 200],
                      "y_mm": [-100, -100, 100, 100]},
            "expected": {"total_force_N": four["total_n"], "cop_x_mm": four["cop_x_mm"],
                         "cop_y_mm": four["cop_y_mm"], "right_foot_ratio": None},
            "note": "x=+200 为右侧支点；右侧角载荷合计 400/600 是几何占比，不能称右脚承担 2/3",
        },
        "SU-03": {"input": {"left_N": 330, "right_N": 270},
                   "expected": {"left_share_pct": foot["left_share_pct"],
                                "left_minus_right_pct_points": foot["left_minus_right_pct_points"],
                                "total_n": foot["total_n"]}},
        "SU-06": {"input": {"points_mm_t_s": [[0, 0, 0], [3, 4, 1], [6, 8, 2]], "unit_time": "s"},
                   "expected": {"speed_mm_per_s": speed, "gap_touching_allowed": False}},
        "SU-07": {"input": {"phase_ms": [100, 600], "start_error_ms": 20, "end_error_ms": 30,
                             "contact_valid_ms": [150, 590]},
                   "expected": {"window_ms": phase["window_ms"], "duration_ms": phase["duration_ms"],
                                "coverage_pct": round(phase["coverage"] * 100, 12)},
                   "empty_after_error_contraction": {
                       "input": {"phase_ms": [100, 600], "start_error_ms": 300, "end_error_ms": 30,
                                 "contact_valid_ms": [100, 300]},
                       "expected": empty},
                   },
    }


def build_mdf_expected() -> dict:
    lengths = [0, 63, 64, 100, 127, 128, 300, 512, 5000]
    return {
        "schema_version": "a18.acceptance.mdf_expected.v1",
        "rule_source": "A18 任务书 §2 MDF 口径与模型兼容性；app_legacy 的 n 为不超过输入长度的最大 2 的幂（≤512，下限 64）",
        "app_legacy_window_samples": {
            "input_lengths": lengths,
            "expected": [rm.largest_power_of_two_window(n) for n in lengths],
        },
        "app_legacy_band_upper_hz": {
            "fs_hz": [500, 100, 1000],
            "expected": [rm.app_legacy_band_upper_hz(fs) for fs in [500, 100, 1000]],
        },
        "history_bin256_band_hz": [20, 210],
        "welch_v04_interpolation_endpoints_hz": [20, 60, 120, 210],
        "welch_v04_window_samples": 256,
        "welch_v04_overlap_samples": 128,
        "note": "只核对接口与口径声明；A07 的频谱数值向量尚未交付，未运行。",
    }



def build_matcher_cases() -> dict:
    """最小反例：每个 case 的期望是手算/规则推演后写死的，不是调用被测实现生成。"""

    def r(i, start, end, cls="curl"):
        return {"reference_id": f"r{i}", "start_ms": start, "end_ms": end, "class_label": cls}

    def p(i, start, end, cls="curl", **kw):
        item = {"prediction_id": f"p{i}", "start_ms": start, "end_ms": end, "predicted_class": cls}
        item.update(kw)
        return item

    cases = [
        {
            "id": "M-01-tie-by-index",
            "description": "相同误差候选按 (误差, ref_idx, pred_idx) 升序贪心；起点交错 50 ms 时按索引先配 r0-p0/r1-p1",
            "references": [r(0, 1000, 2000), r(1, 1050, 2050)],
            "predictions": [p(0, 1000, 2000), p(1, 1050, 2050)],
            "expected_counts": {"n_ref": 2, "n_pred": 2, "start_matched": 2, "double_boundary_tp": 2,
                                 "tail": 0, "joint_tp": 2},
            "expected_rows": [
                {"reference_index": 0, "prediction_index": 0, "status": "tp"},
                {"reference_index": 1, "prediction_index": 1, "status": "tp"},
            ],
        },
        {
            "id": "M-02-tolerance-500-inclusive",
            "description": "起点和终点误差都恰好 +500 ms，含等号 → tp/joint 成功",
            "references": [r(0, 1000, 2000)],
            "predictions": [p(0, 1500, 2500)],
            "expected_counts": {"n_ref": 1, "n_pred": 1, "start_matched": 1, "double_boundary_tp": 1,
                                 "tail": 0, "joint_tp": 1},
            "expected_rows": [
                {"reference_index": 0, "prediction_index": 0, "status": "tp",
                 "start_error_ms": 500.0, "end_error_ms": 500.0, "boundary_ok": True,
                 "class_correct": True, "joint_success": True},
            ],
            "expected_f1_numerator_denominator": {"start": [2, 2], "double_boundary": [2, 2], "joint": [2, 2]},
        },
        {
            "id": "M-03-tolerance-500.001-no-start-candidate",
            "description": "起点误差 500.001 ms 超过容差 → 不是 tail；参考 FN、预测 FP，误差不补零",
            "references": [r(0, 1000, 2000)],
            "predictions": [p(0, 1500.001, 2500)],
            "expected_counts": {"n_ref": 1, "n_pred": 1, "start_matched": 0, "start_fn": 1, "start_fp": 1,
                                 "double_boundary_tp": 0, "tail": 0, "joint_tp": 0},
            "expected_rows": [
                {"reference_index": 0, "prediction_index": None, "status": "fn", "start_error_ms": None},
                {"reference_index": None, "prediction_index": 0, "status": "fp", "end_error_ms": None},
            ],
        },
        {
            "id": "M-04-end-500.001-is-tail",
            "description": "起点 0 误差、终点误差 500.001 ms → tail；双边界 F1 同时计 FN+FP，不是正常 TP",
            "references": [r(0, 1000, 2000)],
            "predictions": [p(0, 1000, 2500.001)],
            "expected_counts": {"n_ref": 1, "n_pred": 1, "start_matched": 1, "double_boundary_tp": 0,
                                 "tail": 1, "double_boundary_fn": 1, "double_boundary_fp": 1, "joint_tp": 0},
            "expected_rows": [
                {"reference_index": 0, "prediction_index": 0, "status": "tail",
                 "start_error_ms": 0.0, "end_error_ms": 500.001, "start_ok": True, "end_ok": False,
                 "boundary_ok": False, "class_correct": True, "joint_success": False},
            ],
        },
        {
            "id": "M-05-no-repair-by-end",
            "description": "起点更近的 p0 终点超差 → tail；即使 p1 终点完美、起点也 ≤500，也不能按终点改选（p1=FP）",
            "references": [r(0, 1000, 2000)],
            "predictions": [p(0, 1100, 3000), p(1, 1500, 2000)],
            "expected_counts": {"n_ref": 1, "n_pred": 2, "start_matched": 1, "start_fp": 1,
                                 "double_boundary_tp": 0, "tail": 1, "joint_tp": 0},
            "expected_rows": [
                {"reference_index": 0, "prediction_index": 0, "status": "tail",
                 "start_error_ms": 100.0, "end_error_ms": 1000.0},
                {"reference_index": None, "prediction_index": 1, "status": "fp"},
            ],
        },
        {
            "id": "M-06-one-to-one",
            "description": "1 个参考 + 2 个 ≤500ms 预测只配起点最近的一个，另一个 FP；绝不双配",
            "references": [r(0, 1000, 2000)],
            "predictions": [p(0, 1200, 2000), p(1, 1300, 2000)],
            "expected_counts": {"n_ref": 1, "n_pred": 2, "start_matched": 1, "start_fp": 1,
                                 "double_boundary_tp": 1, "joint_tp": 1},
            "expected_rows": [
                {"reference_index": 0, "prediction_index": 0, "status": "tp"},
                {"reference_index": None, "prediction_index": 1, "status": "fp"},
            ],
        },
        {
            "id": "M-07-greedy-not-global-optimum",
            "description": "tie 按索引先配 r0-p0/r1-p1 均 boundary TP 但类别错、joint=0；交换配对可得 joint=2，但规则禁止优化",
            "references": [r(0, 1000, 2000, "curl"), r(1, 1000, 2000, "bench")],
            "predictions": [p(0, 1000, 2000, "bench"), p(1, 1000, 2000, "curl")],
            "expected_counts": {"n_ref": 2, "n_pred": 2, "start_matched": 2, "double_boundary_tp": 2,
                                 "tail": 0, "joint_tp": 0},
            "expected_rows": [
                {"reference_index": 0, "prediction_index": 0, "status": "tp", "class_correct": False,
                 "joint_success": False},
                {"reference_index": 1, "prediction_index": 1, "status": "tp", "class_correct": False,
                 "joint_success": False},
            ],
            "expected_f1_numerator_denominator": {"double_boundary": [4, 4], "joint": [0, 4]},
        },
        {
            "id": "M-08-class-mismatch",
            "description": "边界成功但类别错 → boundary_ok True，class_correct False，joint_success False",
            "references": [r(0, 1000, 2000, "curl")],
            "predictions": [p(0, 1000, 2000, "shoulder_press")],
            "expected_counts": {"double_boundary_tp": 1, "tail": 0, "joint_tp": 0},
            "expected_rows": [
                {"reference_index": 0, "prediction_index": 0, "status": "tp", "boundary_ok": True,
                 "class_correct": False, "joint_success": False, "reason": "wrong_class"},
            ],
        },
        {
            "id": "M-09-missing-class-is-not-true",
            "description": "require_class=True 且预测类别缺失 → boundary TP 但不 joint（class_correct=None）",
            "references": [r(0, 1000, 2000, "curl")],
            "predictions": [p(0, 1000, 2000, None)],
            "require_class": True,
            "expected_counts": {"double_boundary_tp": 1, "joint_tp": 0},
            "expected_rows": [
                {"reference_index": 0, "prediction_index": 0, "status": "tp", "class_correct": None,
                 "joint_success": False, "reason": "missing_class"},
            ],
        },
        {
            "id": "M-10-rejected-not-candidate-not-fp",
            "description": "拒判预测不进候选池、不算 FP；同起点合格 p1 可正常命中，拒判 p0 单列并保留原因",
            "references": [r(0, 1000, 2000)],
            "predictions": [p(0, 1000, 2000, rejected=True, reject_reason="low_confidence"), p(1, 1000, 2000)],
            "expected_counts": {"n_ref": 1, "n_pred": 1, "n_pred_raw": 2, "n_pred_rejected": 1,
                                 "start_matched": 1, "start_fp": 0, "double_boundary_tp": 1, "joint_tp": 1},
            "expected_rows": [
                {"reference_index": 0, "prediction_index": 1, "status": "tp"},
                {"reference_index": None, "prediction_index": 0, "status": "rejected",
                 "reject_reason": "low_confidence", "boundary_ok": None, "joint_success": None},
            ],
        },
        {
            "id": "M-11-empty-denominator-null",
            "description": "空输入：不伪造 0；F1 分子/分母=0/0、value=None、reason=denominator_zero",
            "references": [],
            "predictions": [],
            "require_class": True,
            "expected_counts": {"n_ref": 0, "n_pred": 0, "start_matched": 0, "double_boundary_tp": 0, "joint_tp": 0},
            "expected_f1_null": ["start", "double_boundary", "joint"],
            "expected_rows": [],
        },
        {
            "id": "M-12-equal-start-index-order-classes",
            "description": "全平局时严格按 ref_idx/pred_idx；正确索引顺序可得 joint=2，不能被别的 tie 打乱",
            "references": [r(0, 1000, 2000, "curl"), r(1, 1000, 2000, "bench")],
            "predictions": [p(0, 1000, 2000, "curl"), p(1, 1000, 2000, "bench")],
            "expected_counts": {"double_boundary_tp": 2, "joint_tp": 2},
            "expected_rows": [
                {"reference_index": 0, "prediction_index": 0, "status": "tp", "class_correct": True},
                {"reference_index": 1, "prediction_index": 1, "status": "tp", "class_correct": True},
            ],
        },
    ]
    error_cases = [
        {"id": "E-01-negative-tolerance", "references": [r(0, 1000, 2000)], "predictions": [],
         "start_tolerance_ms": -1.0, "expected_error": "invalid_tolerance"},
        {"id": "E-02-duplicate-reference-id",
         "references": [r(0, 1000, 2000), r(0, 1500, 2500)], "predictions": [],
         "expected_error": "duplicate_event_id"},
        {"id": "E-03-missing-start",
         "references": [{"reference_id": "r0", "end_ms": 2000}], "predictions": [],
         "expected_error": "missing_event_start"},
        {"id": "E-04-invalid-interval",
         "references": [{"reference_id": "r0", "start_ms": 2000, "end_ms": 2000}], "predictions": [],
         "expected_error": "invalid_event_interval"},
        {"id": "E-05-non-numeric-time",
         "references": [{"reference_id": "r0", "start_ms": "abc", "end_ms": 2000}], "predictions": [],
         "expected_error": "invalid_event_time"},
        {"id": "E-06-reference-rejected",
         "references": [dict(r(0, 1000, 2000), rejected=True)], "predictions": [],
         "expected_error": "reference_rejected"},
    ]
    return {
        "schema_version": "a18.acceptance.matcher_cases.v1",
        "rule_source": "A18 任务书 §2.2：起点≤500ms 的 (误差,参考序号,预测序号) 排序贪心唯一配对，再检查终点≤500ms 和类别",
        "units": "ms; error sign = prediction - reference",
        "note": "expected 为手算/规则推演的离散断言；独立 matcher 是执行器，不是这些期望的来源",
        "cases": cases,
        "error_cases": error_cases,
    }


def causal_payloads() -> dict[str, dict]:
    future = {
        "schema_version": "a18.acceptance.causal_case.v1",
        "id": "CS-01-future-tamper",
        "status_now": "not_run",
        "description": "同一流两个副本在 as_of 之后样本不同；要求 as_of 之前已发 T1 消息、主计数、历史提示不变；未来样本不得被提前使用",
        "inputs": {
            "as_of_ms": 200.0,
            "stream_original": {"samples": [[0, 1.0], [100, 1.0], [200, 2.0], [300, 2.0]],
                                 "note": "仅示意，真实测例由 A08 交付输入定义"},
            "stream_tampered": {"samples": [[0, 1.0], [100, 1.0], [200, 2.0], [300, 999.0]],
                                 "note": "只改 t>as_of 的样本值"},
        },
        "expected": {"future_tail_changed": True, "messages_at_or_before_as_of": "exactly_equal",
                     "main_count": "exactly_equal", "prompt_log": "unchanged", "uses_future_sample": False},
        "not_run_reason": "A08/A09/A16 未交付",
    }
    label = {
        "schema_version": "a18.acceptance.causal_case.v1",
        "id": "CS-02-label-shuffle",
        "status_now": "not_run",
        "description": "预测输入只带匿名 stream/candidate 与信号，打乱目录信息/真实类别/路径；输出预测必须逐项相同",
        "inputs": {
            "original_metadata": {"subject": "SIM01", "exercise": "curl", "path": "D/.../curl/SIM01/emg.csv"},
            "shuffled_metadata": {"subject": "SIM99", "exercise": "bench", "path": "Z:/decoy/bench/SIM99/emg.csv"},
            "signal_bytes_sha256": "same_in_both",
            "forbidden_input_keys": ["subject", "exercise", "class_label", "scheduled_boundaries", "path"],
        },
        "expected": {"prediction_input_digest": "unchanged", "predictions": "exactly_equal",
                     "forbidden_keys": [], "subject_exercise_path_leak": False},
        "not_run_reason": "A08/A10/A11/A16 的预测输入与因果推理未交付；A03 离线隔离测试不能替代",
    }
    return {"future_tamper_case.v1.json": future, "label_shuffle_case.v1.json": label}


def all_payloads() -> dict[str, dict]:
    return {
        "coverage_cases.v1.json": build_coverage_cases(),
        "box_closure_cases.v1.json": build_box_closure_cases(),
        "watermark_ledger_sequence.v1.json": build_ledger_sequence(),
        "baseline_golden.v1.json": build_baseline_golden(),
        "support_golden.v1.json": build_support_golden(),
        "mdf_expected.v1.json": build_mdf_expected(),
        "matcher_cases.v1.json": build_matcher_cases(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    payloads = all_payloads()
    causal = causal_payloads()
    ok = True
    for name, payload in payloads.items():
        path = EXPECTED_DIR / name
        if args.write:
            _dump(path, payload)
            print(f"wrote {path.relative_to(ROOT)}")
            continue
        if not path.is_file():
            print(f"MISSING {path.relative_to(ROOT)}")
            ok = False
            continue
        current = json.loads(path.read_text(encoding="utf-8"))
        if current == payload:
            print(f"OK {path.relative_to(ROOT)}")
        else:
            ok = False
            print(f"DIFF {path.relative_to(ROOT)}")
    causal_dir = ROOT / "tests/fixtures/acceptance/counterexamples/causal"
    for name, payload in causal.items():
        path = causal_dir / name
        if args.write:
            _dump(path, payload)
            print(f"wrote {path.relative_to(ROOT)}")
            continue
        if not path.is_file() or json.loads(path.read_text(encoding="utf-8")) != payload:
            ok = False
            print(f"DIFF/MISSING {path.relative_to(ROOT)}")
        else:
            print(f"OK {path.relative_to(ROOT)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
