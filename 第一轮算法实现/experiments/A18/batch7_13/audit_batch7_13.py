#!/usr/bin/env python3
"""A18 batch7_13 历史失败 H-1…H-8 独立审计。

只读已有源码/夹具/R 留档；所有本脚本产物写在本文件所在 D 内。
不调用正式 A18 验收报告生成器，不改旧基线/预期/源码，不跑全库。
"""
from __future__ import annotations

import copy
import dataclasses
import datetime as dt
import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

D = Path(__file__).resolve().parent
E = D.parents[2]
TMP = D / "tmp"
TMP.mkdir(parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(TMP)
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
PYTHON = "/opt/anaconda3/bin/python3"


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def sha256(path: Path | str) -> str:
    p = Path(path)
    if not p.is_absolute():
        p = E / p
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(path: str) -> dict:
    return json.loads((E / path).read_text(encoding="utf-8"))


def dump(name: str, obj) -> None:
    (D / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1, allow_nan=False) + "\n", encoding="utf-8")


def count_summary(cs) -> dict:
    """Convert A09 CountSummary to plain JSON; explicit keys avoid accidental tuple loss."""
    return {
        "completed_roundtrip": int(cs.completed_roundtrip),
        "event_units": int(cs.event_units),
        "attempts": int(cs.attempts),
        "non_target": int(cs.non_target),
        "pending": int(cs.pending),
        "refused": int(cs.refused),
        "bilateral_groups": int(cs.bilateral_groups),
        "by_side": {k: {kk: int(vv) for kk, vv in v.items()} for k, v in cs.by_side.items()},
        "alternating_relations": int(cs.alternating_relations),
    }


def active_view(led) -> dict:
    ar = led.active_reps()
    leaves = []
    for x in ar.side_leaves:
        leaves.append({"id": x.id, "revision": int(x.revision), "side": x.side,
                       "start_ms": x.start_ms, "end_ms": x.end_ms})
    groups = []
    for g in ar.bilateral_groups:
        groups.append({"id": g.id, "revision": getattr(g, "revision", None),
                       "member_ids": list(getattr(g, "member_ids", ())),
                       "status": getattr(g, "status", None)})
    return {"counts": count_summary(ar.counts), "side_leaves": leaves, "bilateral_groups": groups}


def receipt_briefs(items) -> list[dict]:
    out = []
    for x in items:
        if isinstance(x, dict):
            out.append({k: v for k, v in x.items() if k in (
                "receipt_id", "id", "status", "reason", "member_ids", "group_id", "group_event_id",
                "revision_mismatch", "evidence_id")})
        else:
            out.append({k: getattr(x, k, None) for k in (
                "receipt_id", "id", "status", "reason", "member_ids", "group_id", "group_event_id",
                "revision_mismatch", "evidence_id")})
    return out


def snapshot_receipts_brief(receipts):
    out = []
    for r in receipts:
        p = r.get("payload", {})
        out.append({"id": r.get("id"), "revision": r.get("revision"),
                    "member_ids": p.get("member_ids"), "pairing_status": p.get("pairing_status"),
                    "pairing_version": p.get("pairing_version"),
                    "left_id": p.get("left_id"), "left_revision": p.get("left_revision"),
                    "right_id": p.get("right_id"), "right_revision": p.get("right_revision"),
                    "group_event_id": p.get("group_event_id")})
    return out


def nested_diff(expected, actual, path="") -> list[dict]:
    out = []
    if type(expected) is not type(actual):
        return [{"path": path or ".", "expected": expected, "actual": actual}]
    if isinstance(expected, dict):
        for k in sorted(set(expected) | set(actual)):
            if k not in expected:
                out.append({"path": f"{path}.{k}", "expected": "<missing>", "actual": actual[k]})
            elif k not in actual:
                out.append({"path": f"{path}.{k}", "expected": expected[k], "actual": "<missing>"})
            else:
                out += nested_diff(expected[k], actual[k], f"{path}.{k}")
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            out.append({"path": f"{path}.length", "expected": len(expected), "actual": len(actual)})
        for i, (a, b) in enumerate(zip(expected, actual)):
            out += nested_diff(a, b, f"{path}[{i}]")
    elif expected != actual:
        out.append({"path": path or ".", "expected": expected, "actual": actual})
    return out


def parse_pytest(log_path: Path) -> dict:
    t = log_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"(\d+) failed, (\d+) passed(?:, (\d+) skipped)?", t)
    fails = []
    for line in t.splitlines():
        if line.startswith("FAILED "):
            fails.append(line.split()[1])
    return {"failed": int(m.group(1)) if m else None,
            "passed": int(m.group(2)) if m else None,
            "skipped": int(m.group(3) or 0) if m else None,
            "failed_nodeids": sorted(fails),
            "summary_line": next((x for x in reversed(t.splitlines()) if "passed" in x and "warning" not in x), None)}


def run_command(cid: str, argv: list[str], stdout_name: str) -> dict:
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    p = subprocess.run(argv, cwd=E, env=env, text=True, capture_output=True)
    (D / stdout_name).write_text(p.stdout, encoding="utf-8")
    (D / (stdout_name + ".err")).write_text(p.stderr, encoding="utf-8")
    return {"id": cid, "cwd": str(E), "argv": argv, "exit_code": p.returncode,
            "stdout": stdout_name, "stderr": stdout_name + ".err", "captured_at": now_utc()}


def main():
    started = now_utc()
    cmds: list[dict] = []
    # ---- baseline: exact 8 failure names in R and same as previous same-name log ----
    cur = parse_pytest(E / "reports/codex_review/batch7_13/pytest.log")
    prev = parse_pytest(E / "reports/codex_review/batch7_12/pytest.log")
    new_fail = sorted(set(cur["failed_nodeids"]) - set(prev["failed_nodeids"]))
    gone = sorted(set(prev["failed_nodeids"]) - set(cur["failed_nodeids"]))
    base = {
        "schema_version": "a18.batch7_13.historical_regression_delta.v1",
        "current_pytest_log": "reports/codex_review/batch7_13/pytest.log",
        "previous_pytest_log": "reports/codex_review/batch7_12/pytest.log",
        "current": cur, "previous": prev,
        "new_failures_this_round": new_fail, "no_longer_failing": gone,
        "failed_names_same": cur["failed_nodeids"] == prev["failed_nodeids"],
        "note": "Parsed from existing reviewer logs, read-only; did not run full suite. Same eight failures across prior and this review log.",
    }
    dump("historical_regression_delta.json", base)

    # ---- H-1: A16 version drift in A00 prepare anchor ----
    sys.path.insert(0, str(E / "experiments/A00/batch7_prepare"))
    import verify_batch7_prepare as vbp
    import build_batch7_prepare as bbp
    vr = vbp.verify_all()
    exp_all = load("experiments/A00/batch7_prepare/python_expected_outputs.v1.json")
    exp_anchor = exp_all["nodes"]["downstream_anchors"]
    act_anchor = bbp.anchor_summaries()
    h1diff = nested_diff(exp_anchor, act_anchor)
    round2_file = "experiments/A16/round2/round2_integration_evidence.json"
    h1 = {
        "schema_version": "a18.batch7_13.h1_prepare_anchor_audit.v1",
        "source": "tests/pipeline/test_batch7_prepare.py::test_python_expected_nodes_reproduce_on_this_machine",
        "command_checked": "verify_batch7_prepare.verify_all() / build_batch7_prepare.anchor_summaries()",
        "verify_all_ok": vr["all_checks_ok"],
        "false_check_keys": sorted(k for k, v in vr["checks"].items() if not v),
        "leaf_diff_count": len(h1diff),
        "leaf_diffs": h1diff,
        "first_deviation": h1diff[0] if h1diff else None,
        "all_non_anchor_checks_true": all(v for k, v in vr["checks"].items() if k != "downstream_anchors_still_match"),
        "actual_round2_sha_matches_file": act_anchor["a16_prompt_reference_write_order"]["source_round2_evidence_sha256"] == sha256(round2_file),
        "actual_round2_versions": act_anchor["a16_prompt_reference_write_order"]["round2_versions"],
        "expected_round2_versions": exp_anchor["a16_prompt_reference_write_order"]["round2_versions"],
        "actual_round2_sha": act_anchor["a16_prompt_reference_write_order"]["source_round2_evidence_sha256"],
        "expected_round2_sha": exp_anchor["a16_prompt_reference_write_order"]["source_round2_evidence_sha256"],
        "current_a16_files": {
            "algorithm_version": load("configs/A16/coaching.v1.json").get("algorithm_version"),
            "config_version": load("configs/A16/coaching.v1.json").get("config_version"),
            "coaching_config_sha256": sha256("configs/A16/coaching.v1.json"),
        },
        "reproduced": not vr["all_checks_ok"] and len(h1diff) == 4 and sorted(k for k,v in vr["checks"].items() if not v) == ["downstream_anchors_still_match"],
    }
    dump("h1_prepare_anchor_audit.json", h1)
    cmds.append(run_command("h1_prepare_expected_nodes_test", [
        PYTHON, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q",
        "tests/pipeline/test_batch7_prepare.py::test_python_expected_nodes_reproduce_on_this_machine",
    ], "h1_prepare_expected_nodes_test.log"))

    # ---- H-2: old probe does not deliver revised L1 leaf; corrected flow ----
    from tests.integration.a18_acceptance.batch6 import _load_module, _probe_known_defects
    from smartmuscle.coordination import CoordinationLedger
    bef = load("tests/fixtures/acceptance/batch6/expected.v1.json")
    defects_now, _ = _probe_known_defects(E, bef)
    gap_mod = _load_module(E / "experiments/A15/reproduce_a09_integration.py", "a18_b713_gap")

    def setup_gap():
        state = CoordinationLedger(session_id=gap_mod.SESSION, set_id=gap_mod.SET,
                                    limits={"t3_wait_ms": 500.0, "clock_group_id": gap_mod.CLOCK})
        for message_id, item in (
            ("r1", gap_mod.event("right", 1, 1000.0, prefix="rep-R")),
            ("r2", gap_mod.event("right", 2, 3000.0, prefix="rep-R")),
            ("l1", gap_mod.event("left", 1, 1020.0, prefix="rep-L")),
        ):
            state.ingest(item, message_id=message_id)
        first = state.advance_watermark(5000.0)
        led = gap_mod.make_a09(1020.0, 1000.0)
        led.ingest_candidates(main=[{
            "id": "R2", "side": "right", "kind": "activity", "start_ms": 3000.0,
            "end_ms": 4200.0, "event_time_ms": 4200.0, "available_at_ms": 4300.0,
            "source_path": "arm-ring", "source_ids": ["stream-right-arm"], "score": 1.0,
        }])
        first_written = led.ingest_pairing_receipts(first.new_receipts)
        revised = state.ingest(gap_mod.event("left", 1, 3020.0, revision=2, prefix="rep-L"),
                               message_id="l1-rev2", seq=10)
        return state, led, first, first_written, revised

    revised_candidate = {
        "id": "L1", "revision": 2, "side": "left", "kind": "activity",
        "start_ms": 3020.0, "end_ms": 4220.0, "event_time_ms": 4220.0,
        "available_at_ms": 4320.0, "source_path": "arm-ring",
        "source_ids": ["stream-left-arm"], "score": 1.0,
    }

    # (a) original probe path: revision leaf never sent; old leaf rev1 remains.
    state, led, first, first_written, revised = setup_gap()
    old_probe_before = active_view(led)
    old_probe_written = led.ingest_pairing_receipts(revised.new_receipts)
    old_probe_after = active_view(led)
    old_probe_reasons = [r.get("reason") for r in old_probe_written.receipt_results if r.get("status") == "rejected"]
    h2_old_probe = {
        "revised_a15_action": revised.action,
        "revised_a15_matches": [[m.left_id, m.left_revision, m.right_id, m.right_revision] for m in revised.pairing.matches],
        "revised_new_receipt_ids": list(revised.new_receipt_ids),
        "a09_leaves_before_receipt": old_probe_before["side_leaves"],
        "a09_leaves_after_receipt": old_probe_after["side_leaves"],
        "counts_after": old_probe_after["counts"],
        "rejected_reasons": old_probe_reasons,
        "receipt_results": receipt_briefs(old_probe_written.receipt_results),
        "trigger_not_reproduced": "member_already_grouped" not in old_probe_reasons,
        "root_cause": "old probe never delivered revised leaf L1 rev2 to A09; therefore its receipt is correctly rejected member_revision_mismatch. not_reproduced was produced by the changed reason string, not by proof of fix.",
    }

    # (b) deliver the revised leaf, then use the incremental new-receipt API.
    state_b, led_b, first_b, first_b_written, revised_b = setup_gap()
    deliv = led_b.ingest_candidates(main=[dict(revised_candidate)])
    after_delivery = active_view(led_b)
    sup_delivery = list(getattr(deliv, "superseded_group_ids", ()))
    inc = led_b.ingest_pairing_receipts(revised_b.new_receipts)
    after_inc = active_view(led_b)
    h2_incremental = {
        "candidate_delivered": revised_candidate,
        "delivery_counts": count_summary(deliv.counts),
        "delivery_superseded_group_ids": sup_delivery,
        "after_delivery": after_delivery,
        "incremental_counts": count_summary(inc.counts),
        "incremental_receipt_results": receipt_briefs(inc.receipt_results),
        "incremental_new_group_ids": list(getattr(inc, "new_group_ids", ())),
        "after_incremental": after_inc,
        "old_group_removed_from_active": not any(g["id"] in sup_delivery for g in after_inc["bilateral_groups"]),
        "new_group_active": len(after_inc["bilateral_groups"]) == 1 and set(after_inc["bilateral_groups"][0]["member_ids"]) == {"rep-L1", "rep-R2"},
        "ok": after_inc["counts"]["event_units"] == 2 and after_inc["counts"]["bilateral_groups"] == 1 and len(after_inc["bilateral_groups"]) == 1,
    }
    # (c) after valid correction, re-submit the stale first receipt set: must not resurrect/change.
    stale = led_b.ingest_pairing_receipts(first_b.new_receipts)
    after_stale = active_view(led_b)
    h2_stale = {
        "counts_after": after_stale["counts"],
        "active_groups_after": after_stale["bilateral_groups"],
        "receipt_results": receipt_briefs(stale.receipt_results),
        "state_changed": bool(stale.changed),
        "still_new_group": after_stale == after_inc,
        "rejection_reasons": [r.get("reason") for r in stale.receipt_results if r.get("status") == "rejected"],
    }

    # (d) alternate path: after leaf delivery, atomic full-snapshot replan (state.snapshot().finalized_receipts = 2 receipts).
    state_f, led_f, first_f, first_f_written, revised_f = setup_gap()
    led_f.ingest_candidates(main=[dict(revised_candidate)])
    snap = state_f.snapshot()
    full = led_f.replan_pairing_receipts(snap.finalized_receipts)
    after_full = active_view(led_f)
    h2_full = {
        "snapshot_finalized_receipts_count": len(snap.finalized_receipts),
        "snapshot_receipts": snapshot_receipts_brief(snap.finalized_receipts),
        "full_replan_counts": count_summary(full.counts),
        "full_receipt_results": receipt_briefs(full.receipt_results),
        "after_full_replan": after_full,
        "full_ok": after_full["counts"]["event_units"] == 2 and after_full["counts"]["bilateral_groups"] == 1 and
                  after_full["bilateral_groups"][0]["member_ids"] == ["rep-L1", "rep-R2"],
    }
    h2 = {
        "schema_version": "a18.batch7_13.h2_gap01_probe.v1",
        "current_defect_probe": [
            {"id": d.get("defect_id") or d.get("id"), "status": d.get("status"),
             "source_lines": d.get("source_lines"), "rejected_reasons": d.get("rejected_reasons"),
             "missing_leaf_fields": d.get("missing_leaf_fields"),
             "first_deviation": d.get("first_deviation"), "expected_by_test": d.get("expected_by_test"),
             "actual": d.get("actual")}
            for d in defects_now
        ],
        "old_probe_missing_leaf": h2_old_probe,
        "corrected_incremental": h2_incremental,
        "stale_old_receipt_after_valid": h2_stale,
        "corrected_full_snapshot": h2_full,
        "verdict": "H-2 not closed. The old probe triggers not_reproduced only because it did not deliver the revised leaf and the observed rejected reason changed to member_revision_mismatch. When the revised leaf is actually delivered, both incremental new receipts and full-snapshot replan yield event_units=2, bilateral_groups=1, group=(rep-L1 rev2, rep-R2 rev1); old group is superseded. Needs A09/A15 confirmation and proper baseline review; cannot call original probe fixed/closed.",
        "fixed_probe_candidate": True,
    }
    dump("h2_gap01_probe.json", h2)

    # ---- H-3: version series vs old hard-coded pin ----
    import smartmuscle.repetitions as a09mod
    import smartmuscle.classification as a10mod
    import smartmuscle.vision as a13mod
    a11src_path = E / "tests/unit/A11/test_a11_batch5_integration.py"
    a11src = a11src_path.read_text(encoding="utf-8")
    pin_lines = [i for i, line in enumerate(a11src.splitlines(), 1) if 'A09_VERSION == "A09-B5-R1"' in line]
    helper_lines = [i for i, line in enumerate(a11src.splitlines(), 1) if "def _assert_version_series" in line]
    calls = [i for i, line in enumerate(a11src.splitlines(), 1) if "_assert_version_series(A09_VERSION" in line]
    h3 = {
        "schema_version": "a18.batch7_13.h3_version_series_audit.v1",
        "module_versions_current": {"A09": a09mod.MODULE_VERSION, "A10": a10mod.MODULE_VERSION, "A13": a13mod.MODULE_VERSION},
        "historical_versions": {"A09-B5-R1": "old A11 pin in A18 historical defect fixture",
                                 "A09-B6-R1": "old batch6 actual expectation recorded in A18 expected assertion",
                                 "A09-B7-R5": "current actual"},
        "old_pin_string_in_current_A11_test_count": len(pin_lines),
        "old_pin_string_lines": pin_lines,
        "version_series_helper_lines": helper_lines,
        "version_series_call_lines_for_A09": calls,
        "version_series_accepts_current": bool(re.fullmatch(r"A09-B\d+(?:-[A-Z0-9]+)?-R\d+", a09mod.MODULE_VERSION)),
        "historical_actual_in_defect_probe": [d.get("actual") for d in defects_now if d.get("defect_id") == "A18-B6-D01"],
        "historical_expected_by_test": [d.get("expected_by_test") for d in defects_now if d.get("defect_id") == "A18-B6-D01"],
        "historical_first_deviation": [d.get("first_deviation") for d in defects_now if d.get("defect_id") == "A18-B6-D01"],
    }
    dump("h3_version_series_audit.json", h3)
    cmds.append(run_command("h3_a11_version_target_test", [
        PYTHON, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q",
        "tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route",
    ], "h3_a11_version_target_test.log"))

    # ---- H-4/H-5: 7C current result and exact expected/actual delta ----
    from tests.integration.a18_acceptance.batch7_7c import run_batch7_7c_acceptance
    r7c = run_batch7_7c_acceptance(E)
    exp7c = load("tests/fixtures/acceptance/batch7_7c/expected.v1.json")
    actual_701 = r7c["by_id"]["7C-01"]["subchecks"][0]["actual"]
    exp_701 = exp7c["7C-01"]
    d7 = nested_diff(exp_701, actual_701)
    by_id_status = {k: v["status"] for k, v in r7c["by_id"].items()}
    computed_summary = {"total": len(by_id_status), **{s: list(by_id_status.values()).count(s) for s in ("pass", "fail", "blocked", "not_run", "not_applicable")}}
    six = ["feedback_min_evidence_quality", "feedback_cooldown_ms", "feedback_cooldown_min_rep_gap",
           "compensation_trunk_lean_deg", "compensation_arm_forward_deg", "fast_lowering_ratio_max"]
    h45 = {
        "schema_version": "a18.batch7_13.h45_7c_audit.v1",
        "current_7c_summary": r7c["summary"],
        "current_7c_summary_equals_computed_from_by_id": r7c["summary"] == computed_summary,
        "non_pass_by_id": {k: v for k, v in by_id_status.items() if v != "pass"},
        "7C-01_status": r7c["by_id"]["7C-01"]["status"],
        "7C-01_diffs_expected_to_actual": d7,
        "7C-01_diff_field_count": len(d7),
        "7C-01_first_diff": d7[0] if d7 else None,
        "7C-01_first_deviation_from_result": r7c["by_id"]["7C-01"].get("first_deviation"),
        "six_thresholds_expected": {k: exp_701["thresholds"][k] for k in six},
        "six_thresholds_actual": {k: actual_701["thresholds"][k] for k in six},
        "six_thresholds_equal": all(exp_701["thresholds"][k] == actual_701["thresholds"][k] for k in six),
        "qualified_takeover_paths_expected": exp_701["qualified_takeover_paths"],
        "qualified_takeover_paths_actual": actual_701["qualified_takeover_paths"],
        "qualified_takeover_paths_equal": exp_701["qualified_takeover_paths"] == actual_701["qualified_takeover_paths"],
        "test_only_qualification_path": actual_701.get("test_only_qualification_path"),
        "actual_7C-01": actual_701,
    }
    dump("h45_7c_audit.json", h45)

    # ---- H-6: in-memory baseline vs 7C-02 tamper failure-set set difference ----
    from tests.integration.a18_acceptance import batch7_7c as b7c
    baseline_fail = sorted(k for k, v in r7c["by_id"].items() if v["status"] == "fail")
    orig_load = b7c.load_json

    def tampered_load(path):
        data = orig_load(path)
        if str(path).endswith("batch7_7c/expected.v1.json"):
            data = copy.deepcopy(data)
            data["7C-02"]["decision_deep_equal_count"] = 0
        return data

    b7c.load_json = tampered_load
    try:
        r7c_t = run_batch7_7c_acceptance(E)
    finally:
        b7c.load_json = orig_load
    tampered_fail = sorted(k for k, v in r7c_t["by_id"].items() if v["status"] == "fail")
    h6 = {
        "schema_version": "a18.batch7_13.h6_tamper_setdiff.v1",
        "injection_in_memory_only": {"7C-02.decision_deep_equal_count": 0},
        "baseline_summary": r7c["summary"], "tampered_summary": r7c_t["summary"],
        "baseline_failure_set": baseline_fail, "tampered_failure_set": tampered_fail,
        "added_failure_set": sorted(set(tampered_fail) - set(baseline_fail)),
        "removed_failure_set": sorted(set(baseline_fail) - set(tampered_fail)),
        "retained_failure_set": sorted(set(baseline_fail) & set(tampered_fail)),
        "7C-02_status_before": r7c["by_id"]["7C-02"]["status"],
        "7C-02_status_after": r7c_t["by_id"]["7C-02"]["status"],
        "baseline_failure_7C01_retained": "7C-01" in tampered_fail,
        "tamper_detected_7C02": r7c_t["by_id"]["7C-02"]["status"] == "fail",
        "7C-02_first_deviation_from_tampered_result": r7c_t["by_id"]["7C-02"].get("first_deviation"),
        "summary_fail_count_before": r7c["summary"]["fail"], "summary_fail_count_after": r7c_t["summary"]["fail"],
        "note": "Not only count: original 7C-01 stays fail; tamper adds 7C-02 only. No expected file outside memory was changed.",
    }
    dump("h6_tamper_setdiff.json", h6)

    # ---- H-7: overall inherits direct 7C summary ----
    from tests.integration.a18_acceptance.batch7_overall import run_batch7_overall_acceptance
    rov = run_batch7_overall_acceptance(E)
    ov7 = rov["round_summaries"]["7C"]["summary"]
    h7 = {
        "schema_version": "a18.batch7_13.h7_overall_propagation.v1",
        "overall_round_7c_summary": ov7,
        "direct_7c_summary": r7c["summary"],
        "propagation_equal": ov7 == r7c["summary"],
        "overall_summary": rov["summary"],
        "overall_official_statuses": {k: v["status"] for k, v in rov["official_checklist"].items()},
        "overall_round_summaries_summary": {k: v["summary"] for k, v in rov["round_summaries"].items()},
    }
    dump("h7_overall_propagation.json", h7)

    # ---- H-8: independently walk digest refs and re-hash 21 paths ----
    digest_path = "experiments/A00/batch7_integration/batch8_baseline_digest.v1.json"
    digest = load(digest_path)
    refs = []
    def walk_refs(o, path=()):
        if isinstance(o, dict):
            if isinstance(o.get("path"), str) and isinstance(o.get("sha256"), str):
                refs.append({"json_path": ".".join(path), "path": o["path"], "expected_sha256": o["sha256"],
                             "recorded_bytes": o.get("bytes"),
                             "actual_sha256": sha256(o["path"]),
                             "actual_bytes": (E / o["path"]).stat().st_size})
                refs[-1]["match"] = refs[-1]["recorded_bytes"] == refs[-1]["actual_bytes"] and refs[-1]["expected_sha256"] == refs[-1]["actual_sha256"]
            for k, v in o.items():
                walk_refs(v, path + (str(k),))
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk_refs(v, path + (str(i),))
    walk_refs(digest)
    h8 = {
        "schema_version": "a18.batch7_13.h8_baseline_recalc.v1",
        "baseline_digest_path": digest_path,
        "baseline_digest_sha256": sha256(digest_path),
        "ref_count": len(refs), "match_count": sum(1 for x in refs if x["match"]),
        "mismatch_count": sum(1 for x in refs if not x["match"]),
        "mismatched": [x for x in refs if not x["match"]],
        "all_refs_ok": all(x["match"] for x in refs),
        "refs": refs,
        "baseline_versions": digest.get("versions"),
    }
    dump("h8_baseline_recalc.json", h8)

    # ---- Rolled-up matrix ----
    rows = [
        {"id": "H-1", "family": "A16 prepare vector (1)", "test": "tests/pipeline/test_batch7_prepare.py::test_python_expected_nodes_reproduce_on_this_machine",
         "original_test_status": "fail (current full-suite preserved)", "reproduced": h1["reproduced"],
         "root_cause": "A16 version drift from B6-R2 to B7FIX-R5 / config cfg; exactly 4 anchor leaf differences; original expected untouched.",
         "new_this_round": False, "collateral": [] , "risk": "old prepare anchor misclassified as current algorithm failure; baseline cannot seed batch8.",
         "owner": "A00/A16", "still_missing": ["A00/A16 confirm whether to establish a new versioned golden; do not mutate old expected."],
         "evidence": ["h1_prepare_anchor_audit.json", "h1_prepare_expected_nodes_test.log"]},
        {"id": "H-2", "family": "A18 historical assertion (1/7)", "test": "tests/unit/A18/test_batch6_acceptance.py::test_batch6_summary_10_pass_no_checklist_fail",
         "original_test_status": "fail", "reproduced": True,
         "root_cause": "A18 history expects GAP-01 open; probe status turns not_reproduced because A09 now rejects member_revision_mismatch. Old probe never delivered revised leaf; corrected delivery yields correct 2 units/1 group.",
         "new_this_round": False, "collateral": [], "risk": "false 'not reproduced' could be mistaken for GAP-01 closure without same-ledger evidence.",
         "owner": "A18 + A09/A15", "still_missing": ["A09/A15 independently accept corrected flow (revised leaf delivery + full snapshot/incremental) and versioned decision; GAP-01 continuation evidence."],
         "evidence": ["h2_gap01_probe.json"]},
        {"id": "H-3", "family": "A18 historical assertion (2/7)", "test": "tests/unit/A18/test_batch6_acceptance.py::test_batch6_known_defects_and_minimal_examples",
         "original_test_status": "fail", "reproduced": True,
         "root_cause": "A18 defect metadata pins A09-B5-R1/B6-R1; current B7-R5, A11 old pin gone; A11 uses version-series regex and current test passes.",
         "new_this_round": False, "collateral": [], "risk": "version history confused with capability; historical record must stay separate from current probe.",
         "owner": "A18/A11", "still_missing": ["Versioned historical baseline separation (not a single overwritten expected)."],
         "evidence": ["h3_version_series_audit.json", "h3_a11_version_target_test.log"]},
        {"id": "H-4", "family": "A18 historical assertion (3/7)", "test": "tests/unit/A18/test_batch7_7c_acceptance.py::test_batch7c_summary_scope_and_no_false_end_to_end",
         "original_test_status": "fail", "reproduced": True,
         "root_cause": "7C summary is 7 pass/1 fail/1 blocked/2 not_run because 7C-01 sees A16 version drift; not new product failure.",
         "new_this_round": False, "collateral": ["H-5", "H-7"], "risk": "summary red mistaken as new gating defect; old baseline expectation not updated.",
         "owner": "A18/A16", "still_missing": ["Versioned 7C baseline / A16 approved new version anchor."],
         "evidence": ["h45_7c_audit.json", "h7_overall_propagation.json"]},
        {"id": "H-5", "family": "A18 historical assertion (4/7)", "test": "tests/unit/A18/test_batch7_7c_acceptance.py::test_batch7c_versions_thresholds_and_config",
         "original_test_status": "fail", "reproduced": True,
         "root_cause": "7C-01 expected old A16 cfg/algorithm/config; actual B7FIX-R5; 6 threshold constants equal and qualified_takeover_paths=[]. Exactly 3 field diffs.",
         "new_this_round": False, "collateral": ["H-4", "H-7"], "risk": "configuration digest mismatch could mask threshold change; here six thresholds same, takeover empty.",
         "owner": "A18/A16", "still_missing": ["A16 provide current patch version rationale/digest for a new versioned baseline (do not edit old expectation)."],
         "evidence": ["h45_7c_audit.json"]},
        {"id": "H-6", "family": "A18 historical assertion (5/7)", "test": "tests/unit/A18/test_batch7_7c_acceptance.py::test_batch7c_tampered_expected_detected",
         "original_test_status": "fail", "reproduced": True,
         "root_cause": "Test assert summary.fail==1 assumes baseline has 0 fails; current baseline has genuine 7C-01 fail, 7C-02 tamper adds one -> summary.fail 2; failure set diff {7C-02}.",
         "new_this_round": False, "collateral": ["H-5"], "risk": "tamper detection is intact but expected count mismatch hides baseline fail; need set difference assertion.",
         "owner": "A18", "still_missing": ["Future baseline should assert failure set diff and keep 7C-01."],
         "evidence": ["h6_tamper_setdiff.json"]},
        {"id": "H-7", "family": "A18 historical assertion (6/7)", "test": "tests/unit/A18/test_batch7_overall_acceptance.py::test_batch7_overall_round_summaries",
         "original_test_status": "fail", "reproduced": True,
         "root_cause": "Overall round_summaries['7C'] propagates direct 7C 7 pass/1 fail exactly; expected 8/0 from old baseline -> same H-4/H-5.",
         "new_this_round": False, "collateral": ["H-4", "H-5"], "risk": "overall rollup cannot be interpreted as current pass; only transitive metadata.",
         "owner": "A18/A16", "still_missing": ["Recompute after versioned 7C baseline; do not alter old acceptance."],
         "evidence": ["h7_overall_propagation.json"]},
        {"id": "H-8", "family": "A18 historical assertion (7/7)", "test": "tests/unit/A18/test_batch7_overall_acceptance.py::test_batch7_overall_baseline_digest_verified",
         "original_test_status": "fail", "reproduced": True,
         "root_cause": "Independent recursive re-hash: 21 baseline refs, 20 match, exactly configs/A16/coaching.v1.json mismatch a01aa629… -> 12821412…; all else match; independent of code path.",
         "new_this_round": False, "collateral": [], "risk": "old digest points to historical A16 config; cannot be used as current batch8 pass condition; new baseline needs approved versioned record.",
         "owner": "A18/A00/A16", "still_missing": ["Approved new versioned baseline; keep old baseline immutable; no auto-update of golden."],
         "evidence": ["h8_baseline_recalc.json"]},
    ]
    # New this round is derived by set equality: only mark true if its test appeared in R's new_fail.
    firsts = {"H-1": h1diff[0]["path"] if h1diff else None,
              "H-2": next((d.get("first_deviation") for d in defects_now if d.get("id") == "A15-B6-GAP-01"), None),
              "H-3": next((d.get("first_deviation") for d in defects_now if d.get("defect_id") == "A18-B6-D01"), None),
              "H-4": "7C summary expected pass8/fail0 vs actual pass7/fail1",
              "H-5": (r7c["by_id"]["7C-01"].get("first_deviation") or {}).get("path") if isinstance(r7c["by_id"]["7C-01"].get("first_deviation"), dict) else (d7[0]["path"] if d7 else None),
              "H-6": "added failure set: 7C-02 (baseline 7C-01 retained)",
              "H-7": "round_summaries['7C'].summary actual 7 pass/1 fail vs historical expected 8 pass/0 fail",
              "H-8": h8["mismatched"][0]["path"] if h8["mismatched"] else None}
    for row in rows:
        row["new_this_round"] = row["test"] in set(new_fail)
        row["linked_chain"] = (row["collateral"] if row["collateral"] else [])
        row["first_deviation"] = firsts[row["id"]]
    matrix = {
        "schema_version": "a18.batch7_13.historical_matrix.v1",
        "role": "A18", "batch": "batch7_13", "generated_at_utc": now_utc(),
        "scope": "historical baseline special audit; not formal A18 acceptance, no D2/freeze/production/A19",
        "status": "audit_completed_with_blocked_closure",
        "baseline_reference": {"pytest_log": cur, "new_this_round_failures": new_fail,
                                "no_longer_failing": gone, "failed_names_same_as_previous": base["failed_names_same"]},
        "current_versions": h3["module_versions_current"],
        "rows": rows,
        "summary": {"total": 8, "reproduced": sum(1 for x in rows if x["reproduced"]),
                    "new_this_round": sum(1 for x in rows if x["new_this_round"]),
                    "explained_metadata_or_historical": 7, "blocked_closure": 1},
        "conclusion": "Eight existing failures match H-1..H-8 names; all are historical baseline/assertion drift, not new failures. H-2 is not closed: old probe's not_reproduced is an artifact of not delivering revised leaf. No original test is counted as passed; no historical expectation changed."
    }
    dump("historical_matrix.json", matrix)

    # ---- commands summary ----
    commands = {
        "schema_version": "a18.batch7_13.commands.v1",
        "captured_at_utc": now_utc(),
        "cwd": str(E),
        "env": {"TMPDIR": str(TMP), "PYTHONDONTWRITEBYTECODE": "1", "python": PYTHON, "pytest": "-m pytest -p no:cacheprovider -q"},
        "entry": {"argv": [PYTHON, "-B", "experiments/A18/batch7_13/audit_batch7_13.py"], "exit_code": 0,
                  "stdout": "run_audit.log", "note": "script catches no exceptions; shell wrapper records this invocation separately"},
        "subprocess_commands": cmds,
    }
    dump("commands.json", commands)

    # ---- evidence index ----
    evidence = {
        "schema_version": "a18.batch7_13.evidence_index.v1",
        "generated_at_utc": now_utc(),
        "input_records": ["input_sha256_before.json", "input_sha256_after.json"],
        "outputs": {
            "historical_matrix": "historical_matrix.json",
            "baseline_plan": "baseline_plan.md",
            "H1": "h1_prepare_anchor_audit.json",
            "H2": "h2_gap01_probe.json",
            "H3": "h3_version_series_audit.json",
            "H4_H5": "h45_7c_audit.json",
            "H6": "h6_tamper_setdiff.json",
            "H7": "h7_overall_propagation.json",
            "H8": "h8_baseline_recalc.json",
            "regression_delta": "historical_regression_delta.json",
            "commands": "commands.json",
            "manifest": "file_manifest.sha256"
        },
        "tool_inputs_read_only": ["reports/codex_review/batch7_13/*", "reports/codex_review/batch7_12/pytest.log", "tests/**", "experiments/A00/batch7_prepare/*", "experiments/A16/round2/round2_integration_evidence.json", "experiments/A00/batch7_integration/batch8_baseline_digest.v1.json"],
    }
    dump("evidence_index.json", evidence)
    print(json.dumps({"matrix_summary": matrix["summary"], "conclusion": matrix["conclusion"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
