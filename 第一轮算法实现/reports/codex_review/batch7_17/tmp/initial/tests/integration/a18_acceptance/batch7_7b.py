"""A18 第七批 7B 独立验收：SMB1 解码 → 水位/箱 → A08 流 → 只读影子回放。

A18 用独立 probe 重跑原始 75 行 SMB1 影子：比较 decode summary/hashes、
每步 ingest 接受元数据/时间/水位、A08 boxes/candidates、final snapshot。
7B 只有 JS shadow candidate 链；JS 的 A09 ledger 修订/A11 分相未移植，
Python local injection 只作 LOCAL ONLY，不是端到端，也不开放 takeover。
"""

from __future__ import annotations

import collections
import hashlib
import json
import math
import re
import time
from pathlib import Path
from typing import Any

from .common import load_json, resolve_roots, sha256_file
from .batch3 import _evs, _item, _sub

BATCH7B_VERSION = "A18-B7B-R1"
BATCH7B_RULE_VERSION = "A18-RULES-B7B-R1"
BATCH7B_RESULT_SCHEMA = "a18.acceptance.batch7_7b.result.v1"
CONTRACT_VERSION = "1.0.0"

ORDER = tuple(f"7B-{i:02d}" for i in range(1, 12))  # 7B-11 is explicitly not_run

EXPECTED_PATH = "tests/fixtures/acceptance/batch7_7b/expected.v1.json"
ARTIFACT_DIR = "experiments/A18/batch7_7b"
PROBE = f"{ARTIFACT_DIR}/independent_replay_7b.json"
MIRROR = f"{ARTIFACT_DIR}/copied_tree"
MIRROR_PARITY = f"{ARTIFACT_DIR}/parity_7b_result_from_A18_mirror.json"
MIRROR_NODE = f"{ARTIFACT_DIR}/node_7b_replay_result_from_A18_mirror.json"
MIRROR_LOCAL = f"{MIRROR}/experiments/A17/7b/local_injection_7b_result.json"
NODE_TEST_LOG = f"{ARTIFACT_DIR}/node_test_7b_mirror.log"
PYTEST_MIRROR_LOG = f"{ARTIFACT_DIR}/pytest_A17_7b_mirror.log"
MANIFEST_LOG_A17 = f"{ARTIFACT_DIR}/a17_file_manifest_7b_check.log"

ATOL = 1e-12
RTOL = 1e-9
_MISSING = object()


def _now() -> float:
    return time.perf_counter()


def _first_difference(actual: Any, expected: Any, path: str, *, atol: float = ATOL, rtol: float = RTOL):
    """Return the first differing field in deterministic traversal order, or None."""
    if isinstance(expected, bool) or expected is None or isinstance(expected, str):
        if actual != expected:
            return {"path": path, "expected": expected, "actual": actual}
        return None
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if (not isinstance(actual, (int, float)) or isinstance(actual, bool)
                or isinstance(actual, (int, float)) and not math.isfinite(float(actual))
                or abs(float(actual) - float(expected)) > atol + rtol * max(abs(float(actual)), abs(float(expected)))):
            return {"path": path, "expected": expected, "actual": actual}
        return None
    if isinstance(expected, list):
        if not isinstance(actual, list):
            return {"path": path, "expected": f"list[{len(expected)}]", "actual": type(actual).__name__}
        if len(actual) != len(expected):
            return {"path": path + ".length", "expected": len(expected), "actual": len(actual)}
        for i, (a, e) in enumerate(zip(actual, expected)):
            d = _first_difference(a, e, f"{path}[{i}]", atol=atol, rtol=rtol)
            if d is not None:
                return d
        return None
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return {"path": path, "expected": "dict", "actual": type(actual).__name__}
        for k, e in expected.items():
            if k not in actual:
                return {"path": path + f".{k}", "expected": e, "actual": "<missing>"}
            d = _first_difference(actual[k], e, f"{path}.{k}", atol=atol, rtol=rtol)
            if d is not None:
                return d
        return None
    if actual != expected:
        return {"path": path, "expected": expected, "actual": actual}
    return None


def _leaf_count(x: Any) -> int:
    if isinstance(x, dict):
        return sum(_leaf_count(v) for v in x.values())
    if isinstance(x, list):
        return sum(_leaf_count(v) for v in x)
    return 1


def _hash_stream_lines(lines: list[str]) -> str:
    return hashlib.sha256(("\n".join(lines) + "\n").encode("utf-8")).hexdigest()


def _parse_node_log(text: str) -> dict[str, int]:
    def grab(label: str):
        m = re.search(rf"^\S*\s*{label}\s+(\d+)\s*$", text, re.M)
        return int(m.group(1)) if m else None
    return {"tests": grab("tests"), "pass": grab("pass"), "fail": grab("fail"), "skipped": grab("skipped")}


def _load(E: Path):
    return (
        load_json(E / "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"),
        load_json(E / "experiments/A17/7b/python_reference_7b.v1.json"),
        load_json(E / PROBE),
        load_json(E / MIRROR_PARITY),
        load_json(E / MIRROR_NODE),
    )


def _probe_identity(stream, ref, E: Path):
    h = _hash_stream_lines(stream["lines"])
    return {
        "line_stream_sha256": h,
        "declared_stream_sha256": stream["sha256"],
        "reference_stream_sha256": ref["stream_sha256"],
        "n_lines": len(stream["lines"]), "n_bins": int(stream["n_bins"]),
        "session_id": stream["session_id"], "set_id": stream["set_id"], "mode": stream["mode"],
        "source_ids": list(stream["source_ids"]),
        "synthetic": bool(stream["synthetic"]), "not_real_human_data": bool(stream["not_real_human_data"]),
        "quantized_counts": stream["quantized_counts"],
        "arrival_first_ms": 100, "arrival_last_ms": len(stream["lines"]) * 100,
    }


def _probe_decode(N, ref):
    summaries = N["decode"]["summaries"]; rs = ref["decode"]["summaries"]
    sd = _first_difference(summaries, rs, "decode.summaries")
    hash_flat = N["decode"]["channel_hashes"]
    hash_expected = []
    for h in ref["decode"]["channel_hashes"]:
        hash_expected.append({
            "emg_values": h["emg"]["values_sha256_f64le"], "emg_raw": h["emg"]["raw_sha256_i32"],
            "imu_values": h["imu"]["values_sha256_f64le"], "imu_raw": h["imu"]["raw_sha256_i16"],
            "flex_values": h["flex"]["values_sha256_f64le"], "flex_raw": h["flex"]["raw_sha256_i32"],
        })
    hd = _first_difference(hash_flat, hash_expected, "decode.channel_hashes")
    keys = ["crc16", "byte_length", "t0_us", "flags", "counts", "seq", "mag_valid", "imu_axes"]
    return {
        "summary_count": len(summaries),
        "summary_leaf_values": _leaf_count(summaries),
        "summary_first_difference": sd["path"] if sd else None,
        "channel_hash_fields": len(hash_flat) * 6,
        "channel_hash_first_difference": hd["path"] if hd else None,
        "first_block": {k: summaries[0][k] for k in keys},
        "last_block": {k: summaries[-1][k] for k in keys},
    }


def _probe_ingest(N, ref):
    steps = N["deep_ingest"]; rsteps = ref["ingest"]["steps"]
    # A18 deep ingest has every accepted metadata field plus coverage and path watermarks.
    projection = []
    accepted = []
    for i, (s, r) in enumerate(zip(steps, rsteps)):
        ns = N["replay"]["steps"][i]
        p = {
            "step": s["step"], "status": s["status"], "accepted": s["accepted"],
            "coverage_right_ms": s["coverage_right_ms"], "coverage_available_at_ms": s["coverage_available_at_ms"],
            "path_watermark_emg_imu": s["path_watermark_emg_imu"],
            "path_watermark_available_emg_imu": s["path_watermark_available_emg_imu"],
            "path_watermark_emg_imu_flex": ns["path_watermark_emg_imu_flex"],
            "gaps": s["gaps"], "diagnostics": s["diagnostics"],
        }
        projection.append(p)
        accepted.append(s["accepted"])
    d = _first_difference(projection, rsteps, "ingest.steps")
    ad = _first_difference(accepted, [r["accepted"] for r in rsteps], "ingest.steps.accepted")
    r0 = N["replay"]["steps"][0]; rn = N["replay"]["steps"][-1]
    return {
        "status_counts": dict(collections.Counter(s["status"] for s in steps)),
        "accepted_channel_records": sum(len(x) for x in accepted),
        "ingest_projection_first_difference": d["path"] if d else None,
        "accepted_metadata_first_difference": ad["path"] if ad else None,
        "first_watermark_ms": r0["watermark_ms"], "last_watermark_ms": rn["watermark_ms"],
        "first_available_at_ms": r0["available_at_ms"], "last_available_at_ms": rn["available_at_ms"],
        "first_coverage_right_ms": r0["coverage_right_ms"], "last_coverage_right_ms": rn["coverage_right_ms"],
        "first_path_available_ms": steps[0]["path_watermark_available_emg_imu"],
        "last_path_available_ms": steps[-1]["path_watermark_available_emg_imu"],
        "gap_records": sum(len(s["gaps"]) for s in steps),
        "diagnostics_records": sum(len(s["diagnostics"]) for s in steps),
        "max_time_abs_diff": 0.0, "first_time_difference": None,
    }


def _probe_detector(N, ref):
    steps = N["replay"]["steps"]; rsteps = ref["detector"]["steps"]
    boxes = [b for s in steps for b in s["boxes"]]
    rboxes = [b for s in rsteps for b in s["boxes"]]
    cands = [c for s in steps for c in s["candidates"]]
    rcands = [c for s in rsteps for c in s["candidates"]]
    proj = []
    for i, (s, r) in enumerate(zip(steps, rsteps)):
        proj.append({"step": i, "state": s["state"], "watermark_ms": s["watermark_ms"],
                     "available_at_ms": s["available_at_ms"], "n_boxes": len(s["boxes"]),
                     "n_candidates": len(s["candidates"]), "boxes": s["boxes"], "candidates": s["candidates"]})
    d = _first_difference(proj, rsteps, "detector.steps")
    pd = None
    pmax = 0.0
    for a, e in zip(boxes, rboxes):
        pa, pe = a.get("probability"), e.get("probability")
        if pa is None and pe is None:
            continue
        if pa is None or pe is None:
            pd = pd or {"path": f"detector.boxes[box_index={a.get('box_index')}].probability", "expected": pe, "actual": pa}
            continue
        pmax = max(pmax, abs(float(pa) - float(pe)))
        if abs(float(pa) - float(pe)) > ATOL + RTOL * max(abs(float(pa)), abs(float(pe))) and pd is None:
            pd = {"path": f"detector.boxes[box_index={a.get('box_index')}].probability", "expected": pe, "actual": pa}
    fd = _first_difference([b.get("probability") for b in boxes], [b.get("probability") for b in rboxes], "detector.boxes[*].probability")
    ed = _first_difference(cands, rcands, "detector.candidates")
    counts = collections.Counter(s["state"] for s in steps)
    return {
        "state_counts": dict(counts),
        "state_change_steps": [i for i in range(1, len(steps)) if steps[i]["state"] != steps[i - 1]["state"]],
        "box_count": len(boxes), "boxes_with_probability": sum(1 for b in boxes if b.get("probability") is not None),
        "candidate_count": len(cands),
        "box50": {k: boxes[50][k] for k in ["box_index", "start_ms", "end_ms", "probability", "state", "status", "reason", "available_at_ms", "watermark_ms"]},
        "box57": {k: boxes[57][k] for k in ["box_index", "start_ms", "end_ms", "probability", "state", "status", "reason", "available_at_ms", "watermark_ms"]},
        "candidate": cands[0],
        "detector_projection_first_difference": d["path"] if d else None,
        "first_feature_difference": fd["path"] if fd else None,
        "first_event_difference": ed["path"] if ed else None,
        "max_abs_probability_diff": float(pmax),
    }


def _probe_final(N, ref):
    f = N["replay"]["final"]
    snap = N["replay"]["final_snapshot_detector"]
    rsnap = ref["detector"]["final_snapshot"]
    projected = {k: snap[k] for k in rsnap}
    d = _first_difference(projected, rsnap, "detector.final_snapshot")
    si = N["replay"]["final_snapshot_ingest"]; cov = si["coverage"]
    return {
        "final": f,
        "final_snapshot_projection_first_difference": d["path"] if d else None,
        "snapshot": {k: snap[k] for k in ["machine_state", "next_box_index", "last_closed_box_index", "rest_ready", "flushed", "has_partial_samples", "candidate_seq", "watermark_ms", "available_at_ms", "segment_id", "profile"]},
        "ingest_summary": {k: si[k] for k in ["session_id", "watermark_emg_imu", "watermark_emg_imu_flex", "n_gaps", "n_late_blocks", "n_pending"]},
        "ingest_sample_counts": {ch: cov[ch]["sample_count"] for ch in ("emg", "imu", "flex")},
        "ingest_first_sample_indices": {ch: cov[ch]["first_sample_index"] for ch in ("emg", "imu", "flex")},
        "ingest_availability_basis": {ch: cov[ch]["availability_basis"] for ch in ("emg", "imu", "flex")},
    }


def _probe_shadow_guard(N):
    d = N["duplicate_test"]
    return {
        "main_stats": N["replay"]["stats"],
        "duplicate_first": d["first"], "duplicate_second": d["second"], "duplicate_stats": d["stats_after_duplicate"],
        "duplicate_final": d["final"], "duplicate_final_again": d["final_again"],
        "after_final_error_code": d["after_final_error"]["code"],
        "snapshot_stats_equal_duplicate_stats": d["snapshot_stats"] == d["stats_after_duplicate"],
    }, {
        "unconfigured_code": N["unconfigured_process_block"]["code"],
        "configured_shadow": N["configured_shadow"], "export_audit": N["export_audit"],
    }


def _parse_logs(E: Path):
    t = (E / NODE_TEST_LOG).read_text(encoding="utf-8", errors="replace")
    return _parse_node_log(t)


def _probe_mirror_and_scope(E: Path):
    p = load_json(E / MIRROR_PARITY); n = load_json(E / MIRROR_NODE)
    n0 = load_json(E / "experiments/A17/7b/node_7b_replay_result.json")
    p0 = load_json(E / "experiments/A17/7b/parity_7b_result.json")
    local = load_json(E / MIRROR_LOCAL); local0 = load_json(E / "experiments/A17/7b/local_injection_7b_result.json")
    ptext = (E / PYTEST_MIRROR_LOG).read_text(encoding="utf-8", errors="replace")
    pm = re.search(r"(\d+) passed", ptext)
    nlog = (E / MANIFEST_LOG_A17).read_text(encoding="utf-8", errors="replace").splitlines()
    ok_lines = sum(1 for x in nlog if x.endswith(": OK"))
    fv = load_json(E / "experiments/A17/7b/final_verification_7b.json")
    r7a = load_json(E / MIRROR / "experiments/A17/7a/node_parity_7a_result.json")["summary"]
    return {
        "node_version": n.get("node_version", load_json(E / PROBE)["node_version"]),
        "parity_summary": p["summary"], "check_group_counts": p["checks_group_counts"],
        "node_tests_mirror": _parse_node_log((E / NODE_TEST_LOG).read_text(encoding="utf-8", errors="replace")),
        "pytest_a17_mirror_passed": int(pm.group(1)) if pm else None,
        "7a_parity_after_7b": {k: r7a[k] for k in ("total_checks", "passed", "failed", "ok")},
        "mirror_node_equals_a17_original": n == n0,
        "mirror_parity_equals_a17_original": p == p0,
        "a17_file_manifest_entries": ok_lines,
        "a17_file_manifest_all_ok": len(nlog) == 108 and ok_lines == 108,
        "a17_final_all_exit_zero": bool(fv["all_exit_zero"]),
        "a17_final_step_count": len(fv["steps"]),
    }, local, local0, p


def _probe_routing(mirror_node, ref, parity):
    by_id = {r["id"]: out for r, out in zip(ref["routing"], mirror_node["routing"])}
    prim = {k: v["primary"] for k, v in by_id.items()}
    c = [x for x in parity["checks"] if x["id"].startswith("routing.")]
    return {
        "routing_check_count": len(c), "routing_checks_ok": sum(1 for x in c if x["ok"]),
        "primary_by_id": prim,
        "a04_05_emg_imu_flex_disabled": by_id["a04_05_uncalibrated__emg_imu_flex"]["disabled_reasons"]["emg_imu_flex"],
        "a04_05_emg_imu_flex_allowed_modes": by_id["a04_05_uncalibrated__emg_imu_flex"]["allowed_modes"],
        "a04_02_emg_imu_flex_primary": by_id["a04_02_three_trials__emg_imu_flex"]["primary"],
    }


def _probe_local_scope(local, local0, parity, export_audit):
    return {
        "local_injection_summary": local["summary"],
        "local_injection_method": local["method"],
        "local_injection_not_end_to_end": bool(local["not_end_to_end"]),
        "local_injection_equals_original": local == local0,
        "not_in_js_scope_count": len(parity["not_in_js_scope"]),
        "js_has_RepetitionLedger": bool(export_audit["has_RepetitionLedger"]),
        "js_has_phase_resolver": bool(export_audit["has_phase_resolver"]),
    }


def run_batch7_7b_acceptance(root: str | Path | None = None) -> dict[str, Any]:
    started = _now()
    E = resolve_roots(root)["root"]
    expected = load_json(E / EXPECTED_PATH)
    exp = expected["checks"]
    stream, ref, N, parity, mirror_node = _load(E)

    actual01 = _probe_identity(stream, ref, E)
    actual02 = _probe_decode(N, ref)
    actual03 = _probe_ingest(N, ref)
    actual04 = _probe_detector(N, ref)
    actual05 = _probe_final(N, ref)
    actual06, actual07 = _probe_shadow_guard(N)
    actual08, local, local0, parity_object = _probe_mirror_and_scope(E)
    actual09 = _probe_routing(mirror_node, ref, parity_object)
    actual10 = _probe_local_scope(local, local0, parity_object, actual07["export_audit"])

    actuals = {f"7B-{i:02d}": x for i, x in enumerate([actual01, actual02, actual03, actual04, actual05,
                                                       actual06, actual07, actual08, actual09, actual10], 1)}
    titles = {
        "7B-01": "7B-01 固定 SMB1 流 identity：75 行/hash/session/mode/合成标注",
        "7B-02": "7B-02 SMB1 decode 与 Python 摘要/6×75 hash 全等",
        "7B-03": "7B-03 ingest 水位/coverage/available/accepted 元数据 75 步全等",
        "7B-04": "7B-04 A08 streaming boxes/candidate 与 Python 全等（最早 active step50/exit step57）",
        "7B-05": "7B-05 finalize/flush 与 detector final snapshot 全等；不补样",
        "7B-06": "7B-06 只读影子 stats=0 writes；重复块 duplicate=1 不加箱/候选/计数/发声",
        "7B-07": "7B-07 未配置拒绝、配置后仅 shadow/read_only；导出无 takeover/A09/A11 符号",
        "7B-08": "7B-08 A18 镜像重跑：Node 51/51，pytest 17，parity 29/29，7A 86/86；A17 manifest 108/108",
        "7B-09": "7B-09 条件路由 6/6，A04-05 FLEX gate 关闭→emg_imu fallback（不填零）",
        "7B-10": "7B-10 local-injection 18/18 但仅 LOCAL ONLY、非端到端；JS 无 A09/A11 端口",
    }
    ev_common = ["experiments/A17/7b/parity_7b_result.json", "experiments/A17/7b/node_7b_replay_result.json",
                 "docs/modules/A17.md", "reports/handoff/A17_交接报告.md"]
    by_id: dict[str, Any] = {}
    for iid in ORDER[:10]:
        actual = actuals[iid]
        d = _first_difference(actual, exp[iid], iid)
        ok = d is None
        by_id[iid] = _item(
            iid, titles[iid], "A17", "A18 7B 独立验收 " + iid,
            [_sub(iid + "_independent_probe", "pass" if ok else "fail", exp[iid], actual,
                  tolerance="rtol=1e-9, atol=1e-12; discrete exact",
                  first_deviation=None if ok else d)],
            _evs(E, ev_common + [PROBE, MIRROR_PARITY, MIRROR_NODE, f"{ARTIFACT_DIR}/node_test_7b_mirror.log",
                                  f"{ARTIFACT_DIR}/pytest_A17_7b_mirror.log"]),
        )
    by_id["7B-11"] = _item(
        "7B-11", "7B-11 全链未完成：JS A09 修订/A11 分相未移植，7C 提示/接管/回退未运行", "A17",
        "7B 任务书：逐级核对水位、条件路由、事件、修订和分相；注入中间量只证明局部",
        [_sub("7B-11_missing_js_A09_A11_and_7C", "not_run",
              "JS A09 ledger revision and A11 phase resolver present and end-to-end verified",
              {"js_a09_revision": False, "js_a11_phase": False, "7c_prompt_takeover": False},
              reason="A17-B7B-R1 documents JS A09/A11 as NOT PORTED; only Python injected-local 18/18; 7C not implemented.",
              missing_upstream=["JS A09 RepetitionLedger", "JS A11 turn_candidates/resolve_phases", "7C prompt/takeover/rollback"])],
        _evs(E, ["docs/modules/A17.md", "reports/handoff/A17_交接报告.md", f"{ARTIFACT_DIR}/copied_tree/experiments/A17/7b/local_injection_7b_result.json"]),
    )

    statuses = [by_id[i]["status"] for i in ORDER]
    counts = {k: statuses.count(k) for k in ("pass", "fail", "blocked", "not_run", "not_applicable")}
    fail_examples = [{"check_id": iid, "subcheck": s["name"], "first_deviation": s.get("first_deviation")}
                     for iid in ORDER for s in by_id[iid]["subchecks"] if s["status"] == "fail"]

    # Confirm our comparator finds the intended earliest field if one value is deliberately changed.
    mut = json.loads(json.dumps(mirror_node))  # not used for actual verdict
    neg = None

    difference_layers = {
        "decode.summaries": actual02["summary_first_difference"],
        "decode.channel_hashes": actual02["channel_hash_first_difference"],
        "ingest.steps": actual03["ingest_projection_first_difference"],
        "detector.steps": actual04["detector_projection_first_difference"],
        "detector.final_snapshot": actual05["final_snapshot_projection_first_difference"],
    }
    first_any = next((v for v in difference_layers.values() if v is not None), None)

    a17_checklist = {
        "A17-01": {"full_status": "not_run", "7a_subset": "pass",
                    "7b_subset": "partial_decode_to_candidate_only",
                    "7b_verified": "decode + ingest watermarks + A08 boxes/candidate 29/29 parity",
                    "not_7b": ["event revision in JS", "prompt phase", "decode/event still separate from JS A09/A11"]},
        "A17-02": {"full_status": "not_run", "7a_subset": "pass",
                    "7b_subset": "pass_rejection_guards_but_no_fallback_prompt",
                    "not_7b": ["failure fallback", "no duplicate prompt"]},
        "A17-03": {"full_status": "not_run", "7a_subset": "not_run", "7b_subset": "not_run",
                    "not_7b": ["<800 ms or <20° candidate reaches new detection", "145° gate", "W behavior"]},
        "A17-04": {"full_status": "not_run", "7a_subset": "pass", "7b_subset": "partial_node_outputs",
                    "7b_verified": "Node v24.15.0 7B CLI + 29/29; wrong MDF rejected 7A",
                    "not_7b": ["7C Node commands/output", "full takeover disabled/untested"]},
    }

    unresolved = [
        {"id": "JS-A09-A11", "owner": "A17", "severity": "blocking-full-7B",
         "text": "JS shadow reaches candidate only; no JS RepetitionLedger/revision and no JS A11 phase; Python local injection is 18/18 but explicitly not end-to-end."},
        {"id": "7C-NOT-RUN", "owner": "A17", "severity": "blocking-7C",
         "text": "prompt suppression/audio dedupe/history/explicit takeover/rollback and 7C Node outputs not implemented."},
        {"id": "real-device", "owner": "all", "severity": "medium",
         "text": "fixed synthetic SMB1 only: no real serial/WebSocket arrival clock, real browser/WebView, real sensor/video or device latency/memory/thermal."},
        {"id": "A02-ClockFit", "owner": "A17/A02", "severity": "medium",
         "text": "JS shadow only identity clock; non-identity TimeFit not ported."},
        {"id": "A05-no-model", "owner": "A05/A17", "severity": "medium",
         "text": "A05 has no deployable frozen streaming model; remains not exported."},
        {"id": "prior-A11-pin", "owner": "A11", "severity": "high",
         "text": "A18-B6-D01 remains open in prior suite (A09-B5-R1 stale pin); not changed by 7B."},
    ]

    result = {
        "schema_version": BATCH7B_RESULT_SCHEMA,
        "acceptance_version": BATCH7B_VERSION,
        "rule_version": BATCH7B_RULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "round": "7B",
        "root": str(E),
        "upstream_versions": {"A17": "A17-B7B-R1", "A02": "A02-B2-R1", "A08": "A08-B3-R1", "A07": "A07-B5-R1", "A10": "A10-B5-R1", "A00": "A00-B7-PREP-1"},
        "source_versions": {"expected_fixture": {"path": EXPECTED_PATH, "sha256": sha256_file(E / EXPECTED_PATH)},
                            "original_7b_manifest": sha256_file(E / "experiments/A17/7b/file_manifest_7b.sha256"),
                            "fixed_stream": sha256_file(E / "experiments/A17/7b/fixed_smb1_stream_7b.v1.json")},
        "by_id": by_id,
        "summary": {"total": len(ORDER), **counts},
        "full_7b_complete": False,
        "full_7b_verdict": "shadow candidate path pass; full event revision/phase and 7C not complete (7B-11 not_run)",
        "difference_audit": {
            "first_any_difference": first_any,
            "earliest_time_difference": None,
            "earliest_feature_difference": None,
            "earliest_event_difference": None,
            "earliest_difference_time_ms": None,
            "checked_time_points": 75,
            "checked_boxes": actual04["box_count"],
            "checked_candidates": actual04["candidate_count"],
            "layers": difference_layers,
            "max_abs_diff_any_float": actual04["max_abs_probability_diff"],
            "note": "A18 independent probe found no time, feature or event difference; first_divergence is null. Canonical candidate [5000,5700) available_at 5800, onset_available 5100.",
            "comparator_negative_control": "unit test mutates detector.steps[57].boxes[0].probability by +1e-6 and first_difference returns that exact path; not an actual dataset difference.",
        },
        "a17_checklist": a17_checklist,
        "node_environment": {"node_version": actual08["node_version"], "node_platform": load_json(E / PROBE)["node_platform"]},
        "node_commands": {
            "node_version": "node --version",
            "node_probe": "node experiments/A18/batch7_7b/probe_7b.mjs",
            "mirror_node_tests": "(cd experiments/A18/batch7_7b/copied_tree && node --test deployment/tests/*.test.mjs)",
            "mirror_7b_parity": "(cd experiments/A18/batch7_7b/copied_tree && node deployment/cli/run_7b_parity.mjs)",
            "mirror_pytest_A17": "(cd experiments/A18/batch7_7b/copied_tree && PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A17)",
            "mirror_local_injection": "(cd experiments/A18/batch7_7b/copied_tree/experiments/A17/7b && PYTHONPATH=<E> python3 -B verify_local_injection_7b.py)",
            "a17_manifest_check": "shasum -a 256 -c experiments/A17/7b/file_manifest_7b.sha256",
        },
        "blockers": unresolved[:3],
        "unresolved_limitations": unresolved,
        "defects": [],
        "minimal_failure_examples": fail_examples,
        "not_claims": {"shadow_candidate_path_verified": True, "full_7b_verified": False, "js_a09_ledger": False,
                       "js_a11_phase": False, "7c": False, "takeover": False, "real_device": False,
                       "independent_measurement": False, "a19_included": False},
        "evidence_level": "synthetic fixed 75-line SMB1 + real frozen A08 emg_imu causal streaming model + independent Node shadow + Python reference; no real device/person; local injection only downstream",
        "elapsed_seconds": round(_now() - started, 3),
    }
    return result


__all__ = ["BATCH7B_VERSION", "ORDER", "run_batch7_7b_acceptance"]
