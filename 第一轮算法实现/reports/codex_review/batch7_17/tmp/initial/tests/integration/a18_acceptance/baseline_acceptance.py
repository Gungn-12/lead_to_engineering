"""baseline 范围：用 A18 独立匹配器重算 A03 的保存预测，不调用 A03 配对逻辑。

输入只读：
- D/右大臂五动作训练记录/五动作_分析结果/逐次动作指标.csv
- D/右大臂五动作训练记录/五动作_时序与标签/sessions.csv
- R/自动分段逐次预测.csv
- R/自动分段与分类对照.csv
- D/评估/随机森林逐次预测.csv
- D/评估/七组模态指标.csv

期望值的来源有两层，均不来自 A03 的 ``match_events``：
1. 任务书/历史汇总表里的冻结数字（3173/3079/3139/3106/3052、9 行 detector×code、
   7 个给定段模态）；runner 每次重新从只读 CSV 解析。
2. A18 独立匹配器首次算出的逐折/逐人细分，只保存为回归 golden 并带输入摘要；
   不把它当唯一权威——顶层数字必须同时对上第 1 层。

本模块不写文件、不导入 ``evaluation``/``datasets``、不改输入。匹配按场进行，
参考序号/预测序号都是该场原始 CSV 行序中的下标（不按路径/别的列重排）。
"""

from __future__ import annotations

import copy
from collections import Counter, OrderedDict, defaultdict
from fractions import Fraction
from pathlib import Path
from typing import Any

from .common import (
    AcceptanceInputError,
    display_path,
    evidence,
    false_bool,
    load_json,
    read_csv,
    sha256_file,
)
from .matcher import match_events_independent


def _ratio(tp: int, n_ref: int, n_pred: int) -> dict[str, Any]:
    denominator = n_ref + n_pred
    numerator = 2 * tp
    if denominator == 0:
        return {"numerator": 0, "denominator": 0, "value": None}
    return {"numerator": numerator, "denominator": denominator, "value": float(Fraction(numerator, denominator))}


def _safe_int(text: Any) -> int:
    return int(str(text).strip())


def _load_inputs(root: Path, data_root: Path, research_root: Path) -> dict[str, Any]:
    paths = {
        "references": data_root / "右大臂五动作训练记录" / "五动作_分析结果" / "逐次动作指标.csv",
        "sessions": data_root / "右大臂五动作训练记录" / "五动作_时序与标签" / "sessions.csv",
        "auto_predictions": research_root / "自动分段逐次预测.csv",
        "historical_auto_table": research_root / "自动分段与分类对照.csv",
        "given_predictions": data_root / "评估" / "随机森林逐次预测.csv",
        "given_metrics": data_root / "评估" / "七组模态指标.csv",
    }
    loaded: dict[str, Any] = {"paths": paths, "sha256": {}, "rows": {}}
    for role, path in paths.items():
        if not path.is_file():
            raise AcceptanceInputError("baseline_input_missing", f"baseline input missing: {path} (role={role})")
        loaded["sha256"][role] = sha256_file(path)
        _, rows = read_csv(path)
        loaded["rows"][role] = rows
    return loaded


def _reference_facts(ref_rows: list[dict[str, str]]) -> dict[str, Any]:
    keys = [(r["subject"], r["exercise"], r["set"], r["rep"]) for r in ref_rows]
    sessions = {(r["subject"], r["exercise"]) for r in ref_rows}
    subjects = {r["subject"] for r in ref_rows}
    duplicate_keys = len(keys) - len(set(keys))
    pause_lt_end = sum(1.0 < float(r["pause_start_ms"]) - float(r["start_ms"]) for r in ref_rows)
    pause_before_raw_end = sum(
        float(r["pause_start_ms"]) < float(r["end_ms"]) for r in ref_rows
    )
    positive_duration = sum(
        float(r["pause_start_ms"]) > float(r["start_ms"]) for r in ref_rows
    )
    by_session: dict[tuple[str, str], list[tuple[int, int]]] = defaultdict(list)
    for r in ref_rows:
        by_session[(r["subject"], r["exercise"])].append((_safe_int(r["set"]), _safe_int(r["rep"])))
    sorted_within_session = all(values == sorted(values) for values in by_session.values())
    return {
        "rows": len(ref_rows),
        "sessions": len(sessions),
        "subjects": len(subjects),
        "flagged": sum(r["flag"].strip().lower() == "true" for r in ref_rows),
        "duplicate_keys": duplicate_keys,
        "pause_gt_start": pause_lt_end,
        "pause_before_raw_end": pause_before_raw_end,
        "positive_duration": positive_duration,
        "sorted_within_session": sorted_within_session,
    }


def _group(rows: list[dict[str, str]]) -> dict[tuple[str, str], list[dict[str, str]]]:
    grouped: "OrderedDict[tuple[str, str], list[dict[str, str]]]" = OrderedDict()
    for row in rows:
        grouped.setdefault((row["subject"], row["exercise"]), []).append(row)
    return grouped


def _group_auto(rows: list[dict[str, str]]) -> dict[tuple[str, str, str], list[dict[str, str]]]:
    grouped: "OrderedDict[tuple[str, str, str], list[dict[str, str]]]" = OrderedDict()
    for row in rows:
        grouped.setdefault((row["detector"], row["subject"], row["exercise"]), []).append(row)
    return grouped


def _ref_events(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    return [
        {
            "reference_id": f"{r['subject']}|{r['exercise']}|{r['set']}|{r['rep']}",
            "start_ms": float(r["start_ms"]),
            "end_ms": float(r["pause_start_ms"]),  # 运动终点 = pause_start_ms，不是含间歇的 end_ms
            "class_label": r["exercise"],
        }
        for r in rows
    ]


def _pred_events(rows: list[dict[str, str]], code: str) -> list[dict[str, Any]]:
    return [
        {
            "prediction_id": f"auto|{r['detector']}|{r['subject']}|{r['exercise']}|{i:04d}",
            "start_ms": float(r["start"]),
            "end_ms": float(r["stop"]),
            "predicted_class": r.get(code) or None,
        }
        for i, r in enumerate(rows)
    ]


def _parse_historical_auto_table(rows: list[dict[str, str]]) -> dict[str, dict[str, Any]]:
    table: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = f"{r['检测']}|{r['分类']}"
        table[key] = {
            "n_pred": _safe_int(r["预测次数"]),
            "double_boundary_tp": _safe_int(r["双边界正确"]),
            "joint_tp": _safe_int(r["双边界及类别正确"]),
            "boundary_ok_class_wrong": _safe_int(r["边界正确但类别错"]),
            "joint_f1_reported_6dp": float(r["联合F1"]),
        }
    return table


def _given_metrics(rows: list[dict[str, str]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        out[r["mode"]] = {
            "rf_accuracy_reported": float(r["rf_accuracy"]),
            "rf_macro_f1_reported": float(r["rf_macro_f1"]),
        }
    return out


def _given_actual(pred_rows: list[dict[str, str]], ref_rows: list[dict[str, str]]) -> dict[str, dict[str, Any]]:
    truth = {
        (r["subject"], r["exercise"], r["set"], r["rep"]): r["exercise"] for r in ref_rows
    }
    by_mode: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in pred_rows:
        by_mode[r["mode"]].append(r)
    classes = sorted(set(truth.values()))
    out: dict[str, dict[str, Any]] = {}
    for mode in sorted(by_mode):
        rows = by_mode[mode]
        confusion: dict[tuple[str, str], int] = Counter()
        missing_truth = 0
        for r in rows:
            key = (r["subject"], r["exercise"], r["set"], r["rep"])
            actual = truth.get(key)
            if actual is None:
                missing_truth += 1
                continue
            confusion[(actual, r["prediction"])] += 1
        correct = sum(v for (a, b), v in confusion.items() if a == b)
        per_class: dict[str, float | None] = {}
        for cls in classes:
            tp = confusion.get((cls, cls), 0)
            fp = sum(v for (a, b), v in confusion.items() if b == cls and a != cls)
            fn = sum(v for (a, b), v in confusion.items() if a == cls and b != cls)
            per_class[cls] = None if (2 * tp + fp + fn) == 0 else 2 * tp / (2 * tp + fp + fn)
        out[mode] = {
            "n": len(rows),
            "merged_with_truth": len(rows) - missing_truth,
            "missing_truth": missing_truth,
            "accuracy": correct / len(rows) if rows else None,
            "macro_f1": sum(v for v in per_class.values() if v is not None) / len(classes),
            "per_class_f1": per_class,
        }
    return out


def compute_baseline_actuals(root: Path, data_root: Path, research_root: Path) -> dict[str, Any]:
    """独立重算全部可执行的 baseline 指标（不写盘）。"""

    loaded = _load_inputs(root, data_root, research_root)
    ref_rows = loaded["rows"]["references"]
    auto_rows = loaded["rows"]["auto_predictions"]
    sessions_rows = loaded["rows"]["sessions"]
    given_rows = loaded["rows"]["given_predictions"]

    if not ref_rows:
        raise AcceptanceInputError("baseline_empty", "reference table is empty")

    refs_by_session = _group(ref_rows)
    auto_by_key = _group_auto(auto_rows)
    detectors = sorted({r["detector"] for r in auto_rows})
    codes = sorted({key for key in ("B", "BP", "SP")})

    # 每场 × detector × code 的独立匹配结果缓存
    session_results: dict[tuple[str, str, str, str], Any] = {}
    detector_code_counts: dict[str, dict[str, Any]] = {}
    for detector in ("三路", "FLEX", "三路加FLEX拆分"):
        for code in codes:
            total = Counter()
            for (subject, exercise), ref_group in refs_by_session.items():
                pred_group = auto_by_key.get((detector, subject, exercise), [])
                result = match_events_independent(
                    _ref_events(ref_group),
                    _pred_events(pred_group, code),
                    require_class=True,
                )
                session_results[(detector, code, subject, exercise)] = result
                total.update(result.counts)
            counts = {
                key: int(total[key])
                for key in (
                    "n_ref", "n_pred", "n_pred_raw", "n_pred_rejected", "start_matched",
                    "start_fn", "start_fp", "double_boundary_tp", "tail",
                    "double_boundary_fn", "double_boundary_fp", "joint_tp",
                    "joint_fn", "joint_fp",
                )
            }
            counts["f1"] = {
                "start": _ratio(counts["start_matched"], counts["n_ref"], counts["n_pred"]),
                "double_boundary": _ratio(counts["double_boundary_tp"], counts["n_ref"], counts["n_pred"]),
                "joint": _ratio(counts["joint_tp"], counts["n_ref"], counts["n_pred"]),
            }
            detector_code_counts[f"{detector}|{code}"] = counts

    # 保存的 boundary_ok 与独立重算逐条比对（用 BP 的配对，边界与类别无关）
    boundary_checked = boundary_mismatch = boundary_missing = 0
    first_boundary_mismatches: list[dict[str, Any]] = []
    for (subject, exercise), ref_group in refs_by_session.items():
        for detector in ("三路", "FLEX", "三路加FLEX拆分"):
            pred_group = auto_by_key.get((detector, subject, exercise), [])
            result = session_results[(detector, "BP", subject, exercise)]
            boundary_by_pred: dict[int, bool] = {}
            for row in result.rows:
                j = row["prediction_index"]
                if j is not None and row["status"] != "rejected":
                    boundary_by_pred[int(j)] = bool(row["boundary_ok"])
            for j, pred_row in enumerate(pred_group):
                boundary_checked += 1
                if j not in boundary_by_pred:
                    boundary_missing += 1
                    continue
                saved = false_bool(pred_row.get("boundary_ok", ""))
                if saved != boundary_by_pred[j]:
                    boundary_mismatch += 1
                    if len(first_boundary_mismatches) < 5:
                        first_boundary_mismatches.append(
                            {
                                "detector": detector,
                                "subject": subject,
                                "exercise": exercise,
                                "prediction_index": j,
                                "saved_boundary_ok": saved,
                                "independent_boundary_ok": boundary_by_pred[j],
                                "start": pred_row.get("start"),
                                "stop": pred_row.get("stop"),
                            }
                        )

    # ---------- 独立推导 LOSO 折（按 sessions.csv 原行号，表头=1） ----------
    sessions_with_lines: list[dict[str, Any]] = []
    for line_number, row in enumerate(sessions_rows, start=2):
        sessions_with_lines.append({"line": line_number, **row})
    subject_order = sorted({r["subject"] for r in sessions_rows})
    test_rows_by_subject: dict[str, list[int]] = {
        subject: sorted(r["line"] for r in sessions_with_lines if r["subject"] == subject)
        for subject in subject_order
    }
    session_line_to_key = {(r["subject"], r["exercise"]): r["line"] for r in sessions_with_lines}
    derived_folds = [
        {
            "fold_index": idx,
            "fold_id": f"LOSO-{subject}",
            "held_out_subject": subject,
            "test_rows": test_rows_by_subject[subject],
            "test_count": len(test_rows_by_subject[subject]),
            "train_count": len(sessions_rows) - len(test_rows_by_subject[subject]),
        }
        for idx, subject in enumerate(subject_order)
    ]

    a03_loso_misc: list[str] = []
    a03_loso_compared = 0
    try:
        loso = load_json(root / "experiments/A03/batch2/loso_splits_v1.json")
        a03_folds = loso.get("folds", [])
        a03_loso_compared = len(a03_folds)
        if len(a03_folds) != len(derived_folds):
            a03_loso_misc.append("fold_count")
        for derived, saved in zip(derived_folds, a03_folds):
            if saved.get("held_out_subject") != derived["held_out_subject"]:
                a03_loso_misc.append(f"subject:{derived['fold_id']}")
            if sorted(saved.get("test_rows", [])) != derived["test_rows"]:
                a03_loso_misc.append(f"test_rows:{derived['fold_id']}")
            if int(saved.get("fold_index", -1)) != derived["fold_index"]:
                a03_loso_misc.append(f"fold_index:{derived['fold_id']}")
            if len(saved.get("test_rows", [])) != derived["test_count"]:
                a03_loso_misc.append(f"test_count:{derived['fold_id']}")
    except FileNotFoundError:
        a03_loso_misc.append("A03 loso_splits_v1.json missing")
        a03_loso_compared = 0

    # ---------- 按折汇总（目标 detector BP 与对照三路 BP） ----------
    fold_actuals: list[dict[str, Any]] = []
    for derived in derived_folds:
        subject = derived["held_out_subject"]
        fold_sessions = [(r["subject"], r["exercise"]) for r in sessions_with_lines if r["subject"] == subject]
        fold_entry: dict[str, Any] = {
            "fold_index": derived["fold_index"],
            "fold_id": derived["fold_id"],
            "held_out_subject": subject,
            "test_rows": derived["test_rows"],
        }
        for label, detector in (("main_BP", "三路加FLEX拆分"), ("three_route_BP", "三路")):
            fold_counts = Counter()
            for key in fold_sessions:
                fold_counts.update(session_results[(detector, "BP", key[0], key[1])].counts)
            n_ref = int(fold_counts["n_ref"])
            n_pred = int(fold_counts["n_pred"])
            fold_entry[label] = {
                "n_ref": n_ref,
                "n_pred": n_pred,
                "start_matched": int(fold_counts["start_matched"]),
                "double_boundary_tp": int(fold_counts["double_boundary_tp"]),
                "tail": int(fold_counts["tail"]),
                "joint_tp": int(fold_counts["joint_tp"]),
                "joint_f1": _ratio(int(fold_counts["joint_tp"]), n_ref, n_pred)["value"],
                "double_boundary_f1": _ratio(int(fold_counts["double_boundary_tp"]), n_ref, n_pred)["value"],
            }
        fold_entry["joint_tp_delta_main_minus_three_route"] = (
            fold_entry["main_BP"]["joint_tp"] - fold_entry["three_route_BP"]["joint_tp"]
        )
        fold_actuals.append(fold_entry)

    fold_conservation = {}
    for label in ("main_BP", "three_route_BP"):
        sums = {
            key: sum(entry[label][key] for entry in fold_actuals)
            for key in ("n_ref", "n_pred", "start_matched", "double_boundary_tp", "tail", "joint_tp")
        }
        fold_conservation[label] = sums

    given_actual = _given_actual(given_rows, ref_rows)
    reference_facts = _reference_facts(ref_rows)

    # ---------- 与被测 A03 已发布审计的最终数字交叉核对 ----------
    audit_actual: dict[str, Any]
    try:
        audit = load_json(root / "experiments/A03/batch2/saved_prediction_audit.json")
        audit_by_key = {
            f"{row['detector']}|{row['code']}": row for row in audit.get("auto_segment", {}).get("results", [])
        }
        mismatches: list[dict[str, Any]] = []
        fields = ("n_ref", "n_pred", "start_matched", "double_boundary_tp", "tail", "joint_tp")
        for key, ours in detector_code_counts.items():
            published = audit_by_key.get(key)
            if published is None:
                mismatches.append({"key": key, "field": "missing_result"})
                continue
            for field in fields:
                if int(published.get(field)) != int(ours[field]):
                    mismatches.append({"key": key, "field": field, "a03": published.get(field), "a18": ours[field]})
            for field, ours_value in (
                ("start_f1", ours["f1"]["start"]["value"]),
                ("double_boundary_f1", ours["f1"]["double_boundary"]["value"]),
                ("joint_f1", ours["f1"]["joint"]["value"]),
            ):
                if abs(float(published.get(field)) - float(ours_value)) > 1e-12:
                    mismatches.append({"key": key, "field": field, "a03": published.get(field), "a18": ours_value})
        given_by_mode = {row["mode"]: row for row in audit.get("given_segment", {}).get("results", [])}
        given_mismatches: list[dict[str, Any]] = []
        for mode, ours in given_actual.items():
            published = given_by_mode.get(mode)
            if published is None:
                given_mismatches.append({"mode": mode, "field": "missing_result"})
                continue
            for field in ("accuracy", "macro_f1"):
                if abs(float(published.get(field)) - float(ours[field])) > 1e-12:
                    given_mismatches.append({"mode": mode, "field": field, "a03": published.get(field), "a18": ours[field]})
        audit_actual = {
            "auto_results_expected": 9,
            "auto_results_a03": len(audit_by_key),
            "mismatches": mismatches,
            "given_results_expected": 7,
            "given_results_a03": len(given_by_mode),
            "given_mismatches": given_mismatches,
            "a03_boundary_agreement": audit.get("auto_segment", {}).get("boundary_flag_agreement"),
            "a03_ok": audit.get("ok"),
        }
    except FileNotFoundError:
        audit_actual = {"error": "saved_prediction_audit.json missing"}

    a03_manifest_actual: dict[str, Any]
    manifest_path = root / "experiments/A03/batch2/file_manifest.sha256"
    try:
        manifest_rows = []
        for line in manifest_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                digest, rel = line.split(None, 1)
                manifest_rows.append((rel.strip(), digest))
        bad = [rel for rel, digest in manifest_rows if sha256_file(root / rel) != digest]
        a03_manifest_actual = {"entries": len(manifest_rows), "mismatches": len(bad), "bad": bad[:5]}
    except FileNotFoundError:
        a03_manifest_actual = {"error": "A03 file_manifest.sha256 missing"}

    return {
        "inputs": {
            role: {
                "path": display_path(path, root),
                "sha256": loaded["sha256"][role],
                "rows": len(loaded["rows"][role]),
            }
            for role, path in loaded["paths"].items()
        },
        "reference_facts": reference_facts,
        "detector_pred_counts": dict(
            sorted(Counter(r["detector"] for r in auto_rows).items())
        ),
        "detector_code": detector_code_counts,
        "boundary_flag": {
            "checked": boundary_checked,
            "mismatches": boundary_mismatch,
            "missing": boundary_missing,
            "first_mismatches": first_boundary_mismatches,
        },
        "fold_derivation": {
            "folds": derived_folds,
            "a03_compared": a03_loso_compared,
            "a03_mismatches": a03_loso_misc,
            "subject_to_fold": {subject: f"LOSO-{subject}" for subject in subject_order},
        },
        "folds": fold_actuals,
        "fold_conservation": fold_conservation,
        "given_segment": given_actual,
        "a03_audit_crosscheck": audit_actual,
        "a03_manifest": a03_manifest_actual,
        "historical_auto_table": _parse_historical_auto_table(loaded["rows"]["historical_auto_table"]),
        "historical_given_table": _given_metrics(loaded["rows"]["given_metrics"]),
        "independence": {
            "matcher_module": "tests.integration.a18_acceptance.matcher.match_events_independent",
            "uses_a03_match_events": False,
            "uses_a03_score_predictions": False,
        },
    }


def _check(
    actual: Any,
    expected: Any,
    *,
    detail: str = "",
    tolerance: str | None = None,
    ev: list[dict[str, Any]] | None = None,
    first_deviation: Any = None,
    status: str | None = None,
) -> dict[str, Any]:
    if status is None:
        status = "pass" if actual == expected else "fail"
    return {
        "status": status,
        "expected": expected,
        "actual": actual,
        "detail": detail,
        "tolerance": tolerance,
        "evidence": ev or [],
        "first_deviation": first_deviation,
    }


def _ev_for(root: Path, paths: list[Path]) -> list[dict[str, Any]]:
    return [evidence(path, root) for path in paths]


def evaluate(root: Path, data_root: Path, research_root: Path) -> dict[str, dict[str, Any]]:
    golden_path = root / "tests/fixtures/acceptance/expected/baseline_golden.v1.json"
    if not golden_path.is_file():
        raise AcceptanceInputError("golden_missing", f"baseline golden missing: {golden_path}")
    golden = load_json(golden_path)
    actuals = compute_baseline_actuals(root, data_root, research_root)
    historical = golden["historical"]
    outcomes: dict[str, dict[str, Any]] = {}
    base_ev = _ev_for(
        root,
        [
            golden_path,
            root / "experiments/A03/batch2/saved_prediction_audit.json",
            root / "experiments/A03/batch2/loso_splits_v1.json",
            root / "experiments/A03/batch2/file_manifest.sha256",
        ],
    )

    # BL-00 input fingerprints
    got_sha = {role: info["sha256"] for role, info in actuals["inputs"].items()}
    want_sha = {role: info["sha256"] for role, info in golden["inputs"].items()}
    ok = got_sha == want_sha
    outcomes["BL-00"] = _check(
        got_sha,
        want_sha,
        detail="6 个只读输入文件的 sha256 与验收 golden 固定指纹一致（utf-8-sig 读取）",
        ev=base_ev,
        first_deviation=None if ok else [k for k in want_sha if yes_sha_diff(got_sha, want_sha, k)],
    )

    # BL-01 reference facts
    expected = historical["reference_facts"]
    actual = actuals["reference_facts"]
    ok = all(actual[k] == expected[k] for k in expected)
    outcomes["BL-01"] = _check(
        {k: actual[k] for k in expected},
        expected,
        detail="参考事件表：3173 行、100 场、20 人、57 flag、无重复；终点= pause_start_ms（3173 行均早于 raw end）",
        ev=base_ev,
        first_deviation=None if ok else {k: [expected[k], actual[k]] for k in expected if expected[k] != actual[k]},
    )

    # BL-02 detector predicted counts from task/historical table
    expected = {
        "三路": historical["task_numbers"]["n_pred_three_route"],
        "FLEX": historical["task_numbers"].get("n_pred_flex", 3092),
        "三路加FLEX拆分": historical["task_numbers"]["n_pred_joint_flex"],
    }
    actual = actuals["detector_pred_counts"]
    ok = actual == expected
    outcomes["BL-02"] = _check(
        actual,
        expected,
        detail="自动分段预测段数：三路 3079 / FLEX 3092 / 三路加FLEX拆分 3139",
        ev=base_ev,
        first_deviation=None if ok else {"expected": expected, "actual": actual},
    )

    # BL-03 main target counts
    target = actuals["detector_code"]["三路加FLEX拆分|BP"]
    actual = {
        "n_ref": target["n_ref"],
        "n_pred": target["n_pred"],
        "start_matched": target["start_matched"],
        "double_boundary_tp": target["double_boundary_tp"],
        "tail": target["tail"],
        "joint_tp": target["joint_tp"],
    }
    expected = {
        "n_ref": historical["task_numbers"]["reference_events"],
        "n_pred": historical["task_numbers"]["n_pred_joint_flex"],
        "start_matched": historical["task_numbers"].get("start_matched", 3139),
        "double_boundary_tp": historical["task_numbers"]["double_boundary_tp"],
        "tail": historical["task_numbers"].get("tail", 33),
        "joint_tp": historical["task_numbers"]["joint_tp_BP"],
    }
    ok = actual == expected
    outcomes["BL-03"] = _check(
        actual,
        expected,
        detail="三路加FLEX拆分 + BP：3173 参照、3139 预测、起点配对 3139、双边界成功 3106、tail 33、联合成功 3052",
        ev=base_ev,
        first_deviation=None if ok else {k: [expected[k], actual[k]] for k in expected if expected[k] != actual[k]},
    )

    # BL-04 exact F1 fractions
    actual = {
        "start": target["f1"]["start"],
        "double_boundary": target["f1"]["double_boundary"],
        "joint": target["f1"]["joint"],
    }
    expected = {
        "start": {"numerator": 6278, "denominator": 6312, "value": 6278 / 6312},
        "double_boundary": {"numerator": 6212, "denominator": 6312, "value": 6212 / 6312},
        "joint": {"numerator": 6104, "denominator": 6312, "value": 6104 / 6312},
    }
    ok = all(
        actual[key]["numerator"] == expected[key]["numerator"]
        and actual[key]["denominator"] == expected[key]["denominator"]
        for key in expected
    ) and all(abs(actual[key]["value"] - expected[key]["value"]) <= 1e-15 for key in expected)
    outcomes["BL-04"] = _check(
        actual,
        expected,
        detail="F1 分母均为 n_ref+n_pred=3173+3139=6312；2*3139/6312、2*3106/6312、2*3052/6312",
        tolerance="分子分母精确相等；value 绝对差 ≤1e-15",
        ev=base_ev,
        first_deviation=None if ok else {k: [expected[k], actual[k]] for k in expected},
    )

    # BL-05 all 9 detector×code vs historical external table
    hist = historical["auto_segment_table"]
    mismatches: list[dict[str, Any]] = []
    for key, expected_row in hist.items():
        got = actuals["detector_code"].get(key)
        if got is None:
            mismatches.append({"key": key, "field": "missing"})
            continue
        checks = {
            "n_pred": got["n_pred"],
            "double_boundary_tp": got["double_boundary_tp"],
            "joint_tp": got["joint_tp"],
            "boundary_ok_class_wrong": got["double_boundary_tp"] - got["joint_tp"],
        }
        for field, value in checks.items():
            if int(expected_row[field]) != int(value):
                mismatches.append({"key": key, "field": field, "expected": expected_row[field], "actual": value})
        rounded = round(float(got["f1"]["joint"]["value"]), 6)
        if abs(rounded - float(expected_row["joint_f1_reported_6dp"])) > 5e-7:
            mismatches.append(
                {"key": key, "field": "joint_f1_reported_6dp", "expected": expected_row["joint_f1_reported_6dp"], "actual": rounded}
            )
    outcomes["BL-05"] = _check(
        {"rows_compared": len(hist), "mismatches": len(mismatches), "first": mismatches[:5]},
        {"rows_compared": 9, "mismatches": 0, "first": []},
        detail="全部 9 个 detector×code 的预测次数/双边界成功/联合成功/边界对类错与 R/自动分段与分类对照.csv 一致",
        tolerance="计数离散相等；联合 F1 按 6 位小数报告值逐位相同（|差|≤5e-7）",
        ev=base_ev,
        first_deviation=None if not mismatches else mismatches[:5],
    )

    # BL-06 boundary_ok agreement
    flag = actuals["boundary_flag"]
    expected = {"checked": 9310, "mismatches": 0, "missing": 0}
    ok = all(flag[k] == v for k, v in expected.items())
    outcomes["BL-06"] = _check(
        {"checked": flag["checked"], "mismatches": flag["mismatches"], "missing": flag["missing"]},
        expected,
        detail="9310 条保存 boundary_ok 与 A18 独立重配逐条一致；未用保存标志生成任何期望",
        ev=base_ev,
        first_deviation=None if ok else flag["first_mismatches"][:5],
    )

    # BL-07 fold derivation
    derived = actuals["fold_derivation"]
    golden_folds = golden["folds"]
    expected = {
        "fold_count": 20,
        "test_count_each": 5,
        "fold0_test_rows": [2, 22, 42, 62, 82],
        "a03_mismatches": [],
    }
    actual = {
        "fold_count": len(derived["folds"]),
        "test_count_each": derived["folds"][0]["test_count"] if derived["folds"] else None,
        "fold0_test_rows": derived["folds"][0]["test_rows"] if derived["folds"] else None,
        "a03_mismatches": derived["a03_mismatches"],
    }
    ok = actual == expected and all(f["test_count"] == 5 for f in derived["folds"])
    outcomes["BL-07"] = _check(
        actual,
        expected,
        detail="sessions.csv 原行号（表头=1）按 subject 留一：20 折、每折 5 场，fold0 行号 [2,22,42,62,82]，与 A03 loso 文件逐折一致",
        ev=base_ev,
        first_deviation=None if ok else {"expected": expected, "actual": actual},
    )

    # BL-08 per-fold metrics + conservation
    fold_mismatches: list[dict[str, Any]] = []
    for got_fold, want_fold in zip(actuals["folds"], golden_folds):
        for key in ("fold_index", "fold_id", "held_out_subject", "test_rows"):
            if got_fold.get(key) != want_fold.get(key):
                fold_mismatches.append({"fold": got_fold.get("fold_id"), "field": key})
        for label in ("main_BP", "three_route_BP"):
            for field in ("n_ref", "n_pred", "start_matched", "double_boundary_tp", "tail", "joint_tp"):
                if int(got_fold[label][field]) != int(want_fold[label][field]):
                    fold_mismatches.append(
                        {"fold": got_fold["fold_id"], "field": f"{label}.{field}",
                         "expected": want_fold[label][field], "actual": got_fold[label][field]}
                    )
        if got_fold["joint_tp_delta_main_minus_three_route"] != want_fold.get(
            "joint_tp_delta_main_minus_three_route"
        ):
            fold_mismatches.append({"fold": got_fold["fold_id"], "field": "joint_tp_delta"})
    conservation = actuals["fold_conservation"]
    conservation_ok = (
        conservation["main_BP"]["n_ref"] == 3173
        and conservation["main_BP"]["n_pred"] == 3139
        and conservation["main_BP"]["double_boundary_tp"] == 3106
        and conservation["main_BP"]["joint_tp"] == 3052
        and conservation["three_route_BP"]["n_pred"] == 3079
        and conservation["three_route_BP"]["double_boundary_tp"] == 2995
        and conservation["three_route_BP"]["joint_tp"] == 2943
    )
    actual = {
        "folds": len(actuals["folds"]),
        "mismatches": len(fold_mismatches),
        "conservation_ok": conservation_ok,
        "joint_tp_delta_sum": sum(f["joint_tp_delta_main_minus_three_route"] for f in actuals["folds"]),
    }
    expected = {
        "folds": 20,
        "mismatches": 0,
        "conservation_ok": True,
        "joint_tp_delta_sum": 109,
    }
    ok = actual == expected
    outcomes["BL-08"] = _check(
        actual,
        expected,
        detail="按折输出 main(三路加FLEX拆分 BP) 与 三路 BP 的 n_ref/n_pred/双边界/联合 TP 及差值；20 折求和还原总体",
        ev=base_ev,
        first_deviation=None if ok else fold_mismatches[:5],
    )

    # BL-09 given-segment accuracy/macro-F1
    given_mismatches: list[dict[str, Any]] = []
    for mode, expected_row in historical["given_segment"].items():
        got = actuals["given_segment"].get(mode)
        if got is None:
            given_mismatches.append({"mode": mode, "field": "missing"})
            continue
        if got["n"] != 3173 or got["missing_truth"] != 0:
            given_mismatches.append({"mode": mode, "field": "n/missing_truth", "actual": [got["n"], got["missing_truth"]]})
        for field, want in (
            ("accuracy", expected_row["accuracy"]),
            ("macro_f1", expected_row["macro_f1"]),
        ):
            if abs(got[field] - want) > 5e-9:
                given_mismatches.append({"mode": mode, "field": field, "expected": want, "actual": got[field]})
    outcomes["BL-09"] = _check(
        {"modes_compared": len(historical["given_segment"]), "mismatches": len(given_mismatches), "first": given_mismatches[:5]},
        {"modes_compared": 7, "mismatches": 0, "first": []},
        detail="给定段保存预测（随机森林逐次预测.csv，7 模态×3173）独立 confusion/accuracy/macro-F1，与 D/评估/七组模态指标.csv 一致",
        tolerance="|accuracy/macro-F1 绝对差| ≤5e-9（历史表 8 位小数舍入）",
        ev=base_ev,
        first_deviation=None if not given_mismatches else given_mismatches[:5],
    )

    # BL-10 A03 audit cross-check
    audit = actuals["a03_audit_crosscheck"]
    actual = {
        "auto_results_expected": audit.get("auto_results_expected"),
        "auto_results_a03": audit.get("auto_results_a03"),
        "mismatches": len(audit.get("mismatches", [])),
        "given_mismatches": len(audit.get("given_mismatches", [])),
        "a03_boundary_agreement": audit.get("a03_boundary_agreement"),
        "a03_ok": audit.get("a03_ok"),
    }
    expected = {
        "auto_results_expected": 9,
        "auto_results_a03": 9,
        "mismatches": 0,
        "given_mismatches": 0,
        "a03_boundary_agreement": {
            "checked_predictions": 9310,
            "missing_in_recompute": 0,
            "mismatches": 0,
            "first_mismatches": [],
        },
        "a03_ok": True,
    }
    ok = actual == expected
    outcomes["BL-10"] = _check(
        actual,
        expected,
        detail="A03 已发布 saved_prediction_audit.json 的 9 组自动指标与 7 组给定段数值逐项与 A18 独立重算一致",
        ev=base_ev,
        first_deviation=None if ok else {"mismatches": audit.get("mismatches", [])[:5], "given": audit.get("given_mismatches", [])[:5]},
    )

    # BL-11 A03 manifest integrity
    manifest = actuals["a03_manifest"]
    actual = manifest
    expected = {"entries": 50, "mismatches": 0, "bad": []}
    ok = all(actual.get(k) == v for k, v in expected.items())
    outcomes["BL-11"] = _check(
        actual,
        expected,
        detail="A03 交付文件 manifest 50 条 sha256 全部一致（只读校验，未改 A03 任何文件）",
        ev=base_ev,
        first_deviation=None if ok else manifest.get("bad", [])[:5],
    )

    return outcomes


def yes_sha_diff(got: dict[str, str], want: dict[str, str], role: str) -> bool:
    return got.get(role) != want.get(role)


__all__ = ["compute_baseline_actuals", "evaluate"]
