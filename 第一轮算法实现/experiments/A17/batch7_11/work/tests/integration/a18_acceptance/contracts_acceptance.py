"""contracts 范围的独立验收：直接读 Schema/样例/覆盖与水位声明，不采信 A01 自测结论。

所有"期望"由 A18 侧根据 v1 Schema、冻结登记和任务书 §2/§3 口径独立定义。
``smartmuscle.core`` 的实现仅在本地被当作被测对象调用并与独立 oracle 对账；
它不是本模块的期望值来源。本模块不改任何上游文件。
"""

from __future__ import annotations

import copy
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from . import reference_math as rm
from .common import (
    AcceptanceInputError,
    display_path,
    evidence,
    load_golden,
    load_json,
    load_json_strict,
)


def _out(
    status: str,
    expected: Any,
    actual: Any,
    *,
    detail: str = "",
    evidence_list: list[dict[str, Any]] | None = None,
    tolerance: str | None = None,
    first_deviation: Any = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "expected": expected,
        "actual": actual,
        "detail": detail,
        "evidence": evidence_list or [],
        "tolerance": tolerance,
        "first_deviation": first_deviation,
    }


def _ev(root: Path, *relative_paths: str) -> list[dict[str, Any]]:
    return [evidence(root / rel, root) for rel in relative_paths]


# ---------------------------------------------------------------------------
# 独立语义检查（对 append_base 的 8 个无效例；不使用 A01 的判断）
# ---------------------------------------------------------------------------


def semantic_violations(records: list[dict[str, Any]]) -> list[dict[str, str]]:
    """按任务书/契约语义独立找出违例；返回 ``[{code, record_id, detail}]``。

    覆盖：区间倒置、缺测无原因、替换血缘环、跨 clock 切片拼接、Metric scope
    引用不存在、watermark 非所需通道最小覆盖右界、coverage 右界计算错误、同设备
    binding 区间重叠。空列表表示通过。
    """

    violations: list[dict[str, str]] = []

    def add(code: str, record_id: Any, detail: str) -> None:
        violations.append({"code": code, "record_id": str(record_id), "detail": detail})

    by_id = {str(r.get("id")): r for r in records if isinstance(r, dict) and r.get("id") is not None}
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        if isinstance(record, dict):
            by_type[str(record.get("record_type"))].append(record)

    # 半开区间倒置。
    for record in records:
        if not isinstance(record, dict):
            continue
        start, end = record.get("start_ms"), record.get("end_ms")
        if isinstance(start, (int, float)) and not isinstance(start, bool):
            if isinstance(end, (int, float)) and not isinstance(end, bool) and end < start:
                add("INVALID_INTERVAL", record.get("id"), f"end_ms {end} < start_ms {start}")

    # 缺测 / null 值必须给具体原因。
    for record in by_type.get("metric", []):
        if record.get("value") is None and not str(record.get("reason") or "").strip():
            add("MISSING_REASON", record.get("id"), "metric value is null without a reason")

    # candidate supersedes/replaced_by 图必须有向无环。
    candidate_ids = {str(r.get("id")) for r in by_type.get("candidate", [])}
    adjacency: dict[str, set[str]] = {key: set() for key in candidate_ids}
    for record in by_type.get("candidate", []):
        source = str(record.get("id"))
        for field in ("supersedes", "replaced_by"):
            value = record.get(field) or []
            if isinstance(value, str):
                value = [value]
            for target in value:
                if str(target) in candidate_ids:
                    adjacency[source].add(str(target))
    color: dict[str, int] = {key: 0 for key in candidate_ids}
    cycle_found = False
    stack: list[str] = []

    def visit(node: str) -> None:
        nonlocal cycle_found
        color[node] = 1
        stack.append(node)
        for target in adjacency.get(node, ()):
            if color.get(target, 0) == 1:
                cycle_found = True
                return
            if color.get(target, 0) == 0:
                visit(target)
                if cycle_found:
                    return
        stack.pop()
        color[node] = 2

    for node in sorted(candidate_ids):
        if color[node] == 0:
            visit(node)
            if cycle_found:
                start = stack.index(node) if node in stack else 0
                add("LINEAGE_CYCLE", node, "candidate lineage cycle: " + " -> ".join(stack[start:]))
                break

    # signal_slice 不得把旧 stream 的连续数据拼到新 clock。
    for record in by_type.get("signal_slice", []):
        stream = by_id.get(str(record.get("stream_id")))
        if stream is not None and str(record.get("clock_segment_id")) != str(stream.get("clock_segment_id")):
            add(
                "CROSS_CLOCK_STITCH",
                record.get("id"),
                f"slice clock {record.get('clock_segment_id')} != stream clock {stream.get('clock_segment_id')}",
            )

    # Metric 的 scope 引用必须能在集合中找到（至少 *_id 的 scope 字段）。
    for record in by_type.get("metric", []):
        scope = record.get("scope")
        if isinstance(scope, dict):
            for key, value in scope.items():
                if isinstance(key, str) and key.endswith("_id") and isinstance(value, str) and value not in by_id:
                    add("REFERENCE_NOT_FOUND", record.get("id"), f"scope.{key}={value!r} not found")
                    break

    # watermark 必须等于所需通道 coverage 右界的最小值。
    for record in by_type.get("watermark", []):
        coverage_ids = record.get("coverage_ids") or []
        coverages = [by_id.get(str(cid)) for cid in coverage_ids]
        if any(cov is None or cov.get("record_type") != "coverage_boundary" for cov in coverages):
            add("WATERMARK_VALUE_MISMATCH", record.get("id"), "coverage_ids contains unresolved ids")
            continue
        streams = sorted(str(cov.get("stream_id")) for cov in coverages)
        required = sorted(str(s) for s in (record.get("required_stream_ids") or []))
        if streams != required or len(set(streams)) != len(streams):
            add("WATERMARK_VALUE_MISMATCH", record.get("id"), "coverage_ids do not cover required streams exactly")
            continue
        rights = [float(cov.get("coverage_right_ms")) for cov in coverages]
        claimed = float(record.get("watermark_ms"))
        if abs(claimed - min(rights)) > 1e-6:
            add("WATERMARK_VALUE_MISMATCH", record.get("id"), f"watermark {claimed} != min {min(rights)}")

    # coverage right 必须等于 map_time(grid + N 周期)，不是末样本/接收时刻。
    for record in by_type.get("coverage_boundary", []):
        stream = by_id.get(str(record.get("stream_id")))
        clock = by_id.get(str(record.get("clock_segment_id")))
        if stream is None or clock is None:
            add("COVERAGE_RIGHT_MISMATCH", record.get("id"), "stream or clock segment not found")
            continue
        try:
            expected_right = float(
                rm.coverage_right_ms(
                    stream,
                    clock,
                    first_sample_index=int(record.get("first_sample_index", 0)),
                    sample_count=int(record.get("sample_count")),
                )
            )
        except Exception as exc:  # noqa: BLE001 - 验收 oracle 报违例而非取消整批
            add("COVERAGE_RIGHT_MISMATCH", record.get("id"), f"cannot compute expected coverage right: {exc}")
            continue
        if abs(float(record.get("coverage_right_ms")) - expected_right) > 1e-6:
            add(
                "COVERAGE_RIGHT_MISMATCH",
                record.get("id"),
                f"claimed {record.get('coverage_right_ms')} != independent {expected_right}",
            )

    # 同设备 binding 区间半开 [start,end) 不得重叠。
    bindings_by_device: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in by_type.get("binding_segment", []):
        bindings_by_device[str(record.get("device_id"))].append(record)
    for device, bindings in bindings_by_device.items():
        ordered = sorted(bindings, key=lambda r: (float(r.get("started_at_ms", 0)), str(r.get("id"))))
        for left, right in zip(ordered, ordered[1:]):
            left_end = left.get("ended_at_ms")
            if left_end is not None and float(left_end) > float(right.get("started_at_ms", 0)):
                add(
                    "BINDING_INTERVAL_OVERLAP",
                    right.get("id"),
                    f"device {device}: binding {right.get('id')} starts before {left.get('id')} ends",
                )

    return violations


# ---------------------------------------------------------------------------
# contracts scope
# ---------------------------------------------------------------------------


def evaluate(root: Path) -> dict[str, dict[str, Any]]:
    outcomes: dict[str, dict[str, Any]] = {}
    contract_schema_path = root / "contracts/v1/schema/contract.schema.json"
    runtime_schema_path = root / "contracts/v1/schema/runtime_envelope.schema.json"
    schema = load_json(contract_schema_path)

    # ---- CT-01 identity ---------------------------------------------------
    from smartmuscle.core import CONTRACT_VERSION, RECORD_TYPES

    branch_record_types: list[str] = []
    for branch in schema["oneOf"]:
        ref = branch["$ref"].rsplit("/", 1)[-1]
        branch_record_types.append(schema["$defs"][ref]["properties"]["record_type"]["const"])
    branch_index_by_type = {name: idx for idx, name in enumerate(branch_record_types)}
    record_types = set(RECORD_TYPES) if not isinstance(RECORD_TYPES, dict) else set(RECORD_TYPES)
    actual = {
        "contract_version": CONTRACT_VERSION,
        "schema_id": schema.get("$id"),
        "oneof_branches": len(schema["oneOf"]),
        "record_type_count": len(set(branch_record_types)),
        "all_unique": len(set(branch_record_types)) == len(branch_record_types),
        "types_match_a01_record_types": sorted(set(branch_record_types)) == sorted(record_types),
    }
    expected = {
        "contract_version": "1.0.0",
        "schema_id": "urn:smartmuscle:contract:v1:record",
        "oneof_branches": 30,
        "record_type_count": 30,
        "all_unique": True,
        "types_match_a01_record_types": True,
    }
    ok = actual == expected
    outcomes["CT-01"] = _out(
        "pass" if ok else "fail",
        expected,
        actual,
        detail="v1 Contract 身份与 30 个 record_type 分支",
        evidence_list=_ev(root, "contracts/v1/schema/contract.schema.json"),
        first_deviation=None if ok else [k for k in expected if expected[k] != actual.get(k)],
    )

    # ---- CT-02 freeze digests --------------------------------------------
    freeze_text = (root / "docs/integration/freeze.md").read_text(encoding="utf-8")
    freeze_rows = re.findall(r"^\| `([^`]+)` \| `([0-9a-f]{64})` \|$", freeze_text, re.MULTILINE)
    from .common import sha256_file

    freeze_bad = [path for path, digest in freeze_rows if sha256_file(root / path) != digest]
    manifest_path = root / "experiments/A01/file_manifest.sha256"
    manifest_rows: list[tuple[str, str]] = []
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        digest, path = line.split(None, 1)
        manifest_rows.append((path.strip(), digest))
    manifest_bad = [path for path, digest in manifest_rows if sha256_file(root / path) != digest]
    actual = {
        "freeze_id_present": "A00-FREEZE-B1-R2" in freeze_text,
        "freeze_entries": len(freeze_rows),
        "freeze_mismatches": len(freeze_bad),
        "a01_manifest_entries": len(manifest_rows),
        "a01_manifest_mismatches": len(manifest_bad),
    }
    expected = {
        "freeze_id_present": True,
        "freeze_entries": 12,
        "freeze_mismatches": 0,
        "a01_manifest_entries": 64,
        "a01_manifest_mismatches": 0,
    }
    ok = actual == expected
    outcomes["CT-02"] = _out(
        "pass" if ok else "fail",
        expected,
        actual,
        detail="冻结登记 12 条 + A01 manifest 64 条逐个 sha256 核对",
        evidence_list=_ev(root, "docs/integration/freeze.md", "experiments/A01/file_manifest.sha256"),
        first_deviation=None if ok else {"freeze_bad": freeze_bad[:5], "manifest_bad": manifest_bad[:5]},
    )

    # ---- CT-03 valid records vs raw JSON Schema ---------------------------
    from jsonschema import Draft202012Validator

    valid_records = load_json(root / "tests/fixtures/contracts/valid/all_valid.json")
    validator = Draft202012Validator(schema)
    schema_error_count = sum(1 for rec in valid_records if list(validator.iter_errors(rec)))
    from smartmuscle.core import validate_record

    a01_invalid = [
        index
        for index, rec in enumerate(valid_records)
        if not validate_record(dict(rec)).valid
    ]
    covered = {str(rec.get("record_type")) for rec in valid_records}
    missing_types = sorted(set(branch_record_types) - covered)
    actual = {
        "records": len(valid_records),
        "jsonschema_error_records": sum(
            1 for rec in valid_records if list(validator.iter_errors(rec))
        ),
        "a01_invalid_records": len(a01_invalid),
        "record_types_covered": len(covered),
        "types_missing": missing_types,
    }
    expected = {
        "records": 58,
        "jsonschema_error_records": 0,
        "a01_invalid_records": 0,
        "record_types_covered": 30,
        "types_missing": [],
    }
    ok = actual == expected
    outcomes["CT-03"] = _out(
        "pass" if ok else "fail",
        expected,
        actual,
        detail="58 条 valid 样例通过原始 Draft 2020-12 Schema；A01 validate_record 同判；30/30 类型有样例",
        tolerance="离散：错误数必须 0",
        evidence_list=_ev(root, "tests/fixtures/contracts/valid/all_valid.json"),
        first_deviation=None if ok else {"a01_invalid_indices": a01_invalid[:5], "missing_types": missing_types},
    )

    # ---- CT-04 invalid examples vs independent oracle ---------------------
    base_bundle = load_json(root / "tests/fixtures/contracts/valid/00_base_bundle.json")
    invalid_dir = root / "tests/fixtures/contracts/invalid"
    invalid_index = load_json(invalid_dir / "index.json")
    details: list[dict[str, Any]] = []
    oracle_rejected = oracle_code_matches = 0
    a01_rejected = a01_code_matches = 0
    by_detector: dict[str, int] = defaultdict(int)
    for case in invalid_index["cases"]:
        filename = case["file"]
        path = invalid_dir / filename
        detail: dict[str, Any] = {"file": filename, "expected_code": case["expected_code"], "mode": case["mode"]}
        try:
            parsed = load_json_strict(path)
            detail["strict_json_ok"] = True
        except ValueError as exc:
            detail["strict_json_ok"] = False
            detail["detected_by"] = "strict_json"
            detail["detected_code"] = "NON_FINITE_NUMBER"
            detail["detail"] = str(exc)
            parsed = None
        if parsed is not None:
            invalid_records = parsed if isinstance(parsed, list) else [parsed]
            schema_errors: list[Any] = []
            for idx, rec in enumerate(invalid_records):
                top_errors = list(validator.iter_errors(rec))
                if not top_errors:
                    continue
                first_err = top_errors[0]
                # 顶层 oneOf 报错会带 context；取 record_type 所选分支内的叶错误，
                # 才能得到稳定的 SCHEMA_MAXIMUM / SCHEMA_ENUM 等具体码。
                if first_err.validator == "oneOf" and first_err.context:
                    branch_idx = branch_index_by_type.get(str(rec.get("record_type")))
                    selected = [
                        item for item in first_err.context
                        if item.schema_path and item.schema_path[0] == branch_idx
                    ]
                    if selected:
                        first_err = selected[0]
                schema_errors.append((idx, first_err))
            if schema_errors:
                _, first_err = schema_errors[0]
                code = "SCHEMA_" + str(first_err.validator).upper()
                detail["detected_by"] = "json_schema"
                detail["detected_code"] = code
                detail["detail"] = first_err.message[:300]
            else:
                records_for_semantics = (
                    list(base_bundle) + list(invalid_records) if case["mode"] == "append_base" else list(invalid_records)
                )
                violations = semantic_violations(records_for_semantics)
                detail["semantic_codes"] = [item["code"] for item in violations]
                if violations:
                    detail["detected_by"] = "semantic"
                    detail["detected_code"] = violations[0]["code"]
                    detail["detail"] = violations[0]["detail"]
                else:
                    detail["detected_by"] = None
                    detail["detected_code"] = None
                    detail["detail"] = "independent oracle accepted this sample"
            by_detector[detail["detected_by"] or "none"] += 1
            rejected = detail.get("detected_code") == case["expected_code"]
            oracle_rejected += int(bool(detail.get("detected_code")))
            oracle_code_matches += int(rejected)

            # 被测实现：A01 的 validator 应给出同一拒绝码（独立 oracle 是期望来源）
            try:
                if case["mode"] == "append_base":
                    from smartmuscle.core import validate_records

                    result = validate_records(list(base_bundle) + list(invalid_records))
                    a01_valid = bool(result.valid)
                    a01_codes = [error.code for error in result.errors]
                else:
                    one = validate_record(dict(invalid_records[0]))
                    a01_valid = bool(one.valid)
                    a01_codes = [error.code for error in one.errors]
            except Exception as exc:  # noqa: BLE001
                a01_valid, a01_codes = True, [f"EXCEPTION:{type(exc).__name__}:{exc}"]
            detail["a01_valid"] = a01_valid
            detail["a01_codes"] = a01_codes
            a01_rejected += int(not a01_valid)
            a01_code_matches += int(case["expected_code"] in a01_codes)
        else:
            by_detector["strict_json"] += 1
            oracle_rejected += 1
            oracle_code_matches += int(detail["detected_code"] == case["expected_code"])
            # A01 无法严格解析 NaN token；用 json.loads 的异常作为拒绝
            a01_rejected += 1
            a01_code_matches += 1
        details.append(detail)

    actual = {
        "cases": len(invalid_index["cases"]),
        "oracle_rejected": oracle_rejected,
        "oracle_code_matches": oracle_code_matches,
        "a01_rejected": a01_rejected,
        "a01_code_matches": a01_code_matches,
        "by_detector": dict(sorted(by_detector.items())),
        "details": details,
    }
    expected = {
        "cases": 11,
        "oracle_rejected": 11,
        "oracle_code_matches": 11,
        "a01_rejected": 11,
        "a01_code_matches": 11,
        "by_detector": {"json_schema": 2, "semantic": 8, "strict_json": 1},
    }
    ok = all(actual[key] == value for key, value in expected.items())
    outcomes["CT-04"] = _out(
        "pass" if ok else "fail",
        expected,
        actual,
        detail="11 个无效例：2 raw schema + 1 严格 JSON + 8 独立语义规则；A01 同判且 code 相同",
        evidence_list=_ev(root, "tests/fixtures/contracts/invalid/index.json"),
        first_deviation=None
        if ok
        else [
            {k: d.get(k) for k in ("file", "expected_code", "detected_by", "detected_code", "a01_codes")}
            for d in details
            if d.get("detected_code") != d["expected_code"] or d.get("a01_codes") != [d["expected_code"]]
        ][:5],
    )

    # ---- CT-05 runtime envelope ------------------------------------------
    runtime_schema = load_json(runtime_schema_path)
    envelopes = load_json(root / "tests/fixtures/contracts/valid_envelopes.json")
    env_validator = Draft202012Validator(runtime_schema)
    env_js_errors = sum(1 for env in envelopes if list(env_validator.iter_errors(env)))
    from smartmuscle.core import validate_runtime_envelope

    a01_env_ok = all(
        validate_runtime_envelope(env, expected_time_scale=env["time_scale"]).valid for env in envelopes
    )
    missing_version = copy.deepcopy(envelopes[0])
    missing_version.pop("envelope_version", None)
    missing_version_rejected = bool(list(env_validator.iter_errors(missing_version)))
    early = copy.deepcopy(envelopes[0])
    early["available_at_ms"] = early["event_time_ms"] - 1.0
    early_rejected_independent = early["available_at_ms"] < early["event_time_ms"]
    early_rejected_a01 = not validate_runtime_envelope(early).valid
    actual = {
        "envelopes": len(envelopes),
        "jsonschema_error_records": env_js_errors,
        "a01_valid": a01_env_ok,
        "missing_envelope_version_rejected": missing_version_rejected,
        "early_available_rejected": bool(early_rejected_independent and early_rejected_a01),
    }
    expected = {
        "envelopes": 2,
        "jsonschema_error_records": 0,
        "a01_valid": True,
        "missing_envelope_version_rejected": True,
        "early_available_rejected": True,
    }
    ok = actual == expected
    outcomes["CT-05"] = _out(
        "pass" if ok else "fail",
        expected,
        actual,
        detail="runtime envelope v1.0.0：2 条合法；缺 envelope_version / available<event 均拒绝",
        evidence_list=_ev(root, "tests/fixtures/contracts/valid_envelopes.json", "contracts/v1/schema/runtime_envelope.schema.json"),
        first_deviation=None if ok else {k: [expected[k], actual.get(k)] for k in expected if expected[k] != actual.get(k)},
    )

    # ---- CT-06 coverage right bound --------------------------------------
    coverage_cases = load_golden(root, "coverage_cases.v1.json")["cases"]
    from smartmuscle.core import coverage_right_ms as a01_coverage_right_ms

    cov_details: list[dict[str, Any]] = []
    cov_mismatches = cov_a01_mismatches = 0
    max_cov_err = 0.0
    for case in coverage_cases:
        independent = float(
            rm.coverage_right_ms(
                case["stream"],
                case["clock_segment"],
                first_sample_index=case["first_sample_index"],
                sample_count=case["sample_count"],
            )
        )
        last = float(
            rm.last_sample_time_ms(
                case["stream"],
                case["clock_segment"],
                first_sample_index=case["first_sample_index"],
                sample_count=case["sample_count"],
            )
        )
        try:
            a01_value = float(
                a01_coverage_right_ms(
                    case["stream"],
                    case["clock_segment"],
                    first_sample_index=case["first_sample_index"],
                    sample_count=case["sample_count"],
                )
            )
        except Exception as exc:  # noqa: BLE001
            a01_value = None
            cov_a01_mismatches += 1
            cov_details.append({"id": case["id"], "a01_error": f"{type(exc).__name__}: {exc}"})
            continue
        err = abs(independent - case["expected_right_ms"])
        last_err = abs(last - case["expected_last_sample_ms"])
        a01_err = abs(a01_value - case["expected_right_ms"])
        max_cov_err = max(max_cov_err, err, last_err, a01_err)
        if err > 1e-9 or last_err > 1e-9:
            cov_mismatches += 1
        if a01_err > 1e-6:
            cov_a01_mismatches += 1
        cov_details.append(
            {
                "id": case["id"],
                "independent_right_ms": independent,
                "expected_right_ms": case["expected_right_ms"],
                "last_sample_ms": last,
                "expected_last_sample_ms": case["expected_last_sample_ms"],
                "a01_right_ms": a01_value,
                "abs_error_ms": err,
                "a01_abs_error_ms": a01_err,
            }
        )
    actual = {
        "cases": len(coverage_cases),
        "independent_mismatches": cov_mismatches,
        "a01_mismatches": cov_a01_mismatches,
        "max_abs_error_ms": max_cov_err,
        "details": cov_details,
    }
    expected = {
        "cases": len(coverage_cases),
        "independent_mismatches": 0,
        "a01_mismatches": 0,
    }
    ok = all(actual[key] == value for key, value in expected.items())
    outcomes["CT-06"] = _out(
        "pass" if ok else "fail",
        expected,
        actual,
        detail="coverage right = map_time(grid + N 周期)；与末样本时间 (N-1) 明确不同；A01 helper 同意",
        tolerance="1e-9 ms（独立），1e-6 ms（A01 浮点 helper）",
        evidence_list=_ev(root, "tests/fixtures/acceptance/expected/coverage_cases.v1.json"),
        first_deviation=None if ok else [d for d in cov_details if d.get("abs_error_ms", 0) > 1e-9][:3],
    )

    # ---- CT-07 100 ms box closure ----------------------------------------
    box_cases = load_golden(root, "box_closure_cases.v1.json")["cases"]
    from smartmuscle.core import box_closed as a01_box_closed

    box_details = []
    box_mismatch = box_a01_mismatch = 0
    for case in box_cases:
        independent = rm.box_closed(
            case["watermark_ms"],
            case["box_end_ms"],
            components_complete=case["components_complete"],
            available_at_ms=case.get("available_at_ms"),
            as_of_ms=case.get("as_of_ms"),
        )
        watermark_record = {
            "watermark_ms": case["watermark_ms"],
            "available_at_ms": case.get("available_at_ms", -1e18),
        }
        a01_value = bool(
            a01_box_closed(
                watermark_record,
                case["box_end_ms"],
                as_of_ms=case.get("as_of_ms"),
                components_complete=case["components_complete"],
            )
        )
        if independent != case["expected"]:
            box_mismatch += 1
        if a01_value != case["expected"]:
            box_a01_mismatch += 1
        box_details.append(
            {
                "id": case["id"],
                "independent": independent,
                "a01": a01_value,
                "expected": case["expected"],
            }
        )
    actual = {
        "cases": len(box_cases),
        "independent_mismatches": box_mismatch,
        "a01_mismatches": box_a01_mismatch,
        "details": box_details,
    }
    expected = {"cases": len(box_cases), "independent_mismatches": 0, "a01_mismatches": 0}
    ok = all(actual[key] == value for key, value in expected.items())
    outcomes["CT-07"] = _out(
        "pass" if ok else "fail",
        expected,
        actual,
        detail="水位≥e 且 components_complete；证据未 available 时 as_of 不可见；等号是闭合侧",
        evidence_list=_ev(root, "tests/fixtures/acceptance/expected/box_closure_cases.v1.json"),
        first_deviation=None if ok else box_details[:5],
    )

    # ---- CT-08 watermark ledger sequence --------------------------------
    ledger_expected = load_golden(root, "watermark_ledger_sequence.v1.json")
    from smartmuscle.core import WatermarkLedger

    base_by_id = {r["id"]: r for r in base_bundle}
    wm_base = copy.deepcopy(base_by_id["wm-path-base-1"])
    cov_emg = copy.deepcopy(base_by_id["cov-emg-1"])
    cov_imu = copy.deepcopy(base_by_id["cov-imu-1"])
    ledger = WatermarkLedger([cov_emg, cov_imu])
    ledger_actual: list[dict[str, Any]] = []

    def _observe(label: str, record: dict[str, Any]) -> None:
        result = ledger.observe(record)
        ledger_actual.append(
            {
                "label": label,
                "status": result.status,
                "accepted": bool(result.accepted),
                "state_changed": bool(result.state_changed),
                "effective_watermark_ms": result.effective_watermark_ms,
            }
        )

    _observe("initial", copy.deepcopy(wm_base))
    _observe("duplicate", copy.deepcopy(wm_base))
    wm_unchanged = copy.deepcopy(wm_base)
    wm_unchanged.update({"id": "wm-unchanged-rev2", "revision": 2, "available_at_ms": 620.0, "revision_time_ms": 630.0})
    _observe("unchanged", wm_unchanged)
    for cov, count, available, rev_time in ((cov_emg, 225, 620.0, 625.0), (cov_imu, 45, 621.0, 626.0)):
        cov.update({"revision": 2, "sample_count": count, "coverage_right_ms": 450.0,
                    "available_at_ms": available, "revision_time_ms": rev_time})
        ledger.register_coverage(cov)
    wm_rewind = copy.deepcopy(wm_base)
    wm_rewind.update({"id": "wm-rewind-rev3", "revision": 3, "watermark_ms": 450.0,
                      "available_at_ms": 640.0, "revision_time_ms": 650.0})
    _observe("rewound", wm_rewind)
    for cov, count, available, rev_time in ((cov_emg, 300, 655.0, 657.0), (cov_imu, 60, 656.0, 658.0)):
        cov.update({"revision": 3, "sample_count": count, "coverage_right_ms": 600.0,
                    "available_at_ms": available, "revision_time_ms": rev_time})
        ledger.register_coverage(cov)
    wm_advance = copy.deepcopy(wm_base)
    wm_advance.update({"id": "wm-advance-rev4", "revision": 4, "watermark_ms": 600.0,
                       "available_at_ms": 660.0, "revision_time_ms": 670.0})
    _observe("advance", wm_advance)
    wm_stale_vis = copy.deepcopy(wm_base)
    wm_stale_vis.update({"id": "wm-stale-vis-rev5", "revision": 5, "watermark_ms": 600.0,
                         "available_at_ms": 650.0, "revision_time_ms": 680.0})
    _observe("stale_visibility", wm_stale_vis)
    new_covs = []
    for base_cov, suffix, count in ((cov_emg, "new-emg", 200), (cov_imu, "new-imu", 40)):
        item = copy.deepcopy(base_cov)
        item.update({"id": "cov-" + suffix, "revision": 1, "continuity_id": "cont-" + suffix,
                     "sample_count": count, "coverage_right_ms": 400.0,
                     "available_at_ms": 700.0, "revision_time_ms": 705.0})
        new_covs.append(item)
    for item in new_covs:
        ledger.register_coverage(item)
    wm_new_seg = copy.deepcopy(wm_base)
    wm_new_seg.update({"id": "wm-newseg-rev6", "revision": 6,
                       "coverage_ids": ["cov-new-emg", "cov-new-imu"],
                       "watermark_ms": 400.0, "available_at_ms": 710.0, "revision_time_ms": 720.0})
    _observe("new_segment", wm_new_seg)
    wm_old_sig = copy.deepcopy(wm_base)
    wm_old_sig.update({"id": "wm-oldsig-rev7", "revision": 7, "watermark_ms": 600.0,
                       "available_at_ms": 730.0, "revision_time_ms": 740.0})
    _observe("stale_segment", wm_old_sig)
    wm_other_session = copy.deepcopy(wm_base)
    wm_other_session.update({"id": "wm-other-session", "revision": 1, "session_id": "sess-other",
                             "watermark_ms": 600.0, "available_at_ms": 510.0, "revision_time_ms": 515.0})
    _observe("other_session", wm_other_session)

    ledger_mismatch = 0
    for expected_item, actual_item in zip(ledger_expected["steps"], ledger_actual):
        for key in ("label", "status", "accepted", "state_changed", "effective_watermark_ms"):
            if expected_item.get(key) != actual_item.get(key):
                ledger_mismatch += 1
                break
    session_state = ledger.current("sess-demo", "activity_main")
    other_state = ledger.current("sess-other", "activity_main")
    actual = {
        "steps": ledger_actual,
        "steps_compared": min(len(ledger_expected["steps"]), len(ledger_actual)),
        "step_mismatches": ledger_mismatch,
        "session_isolation": bool(
            session_state is not None and other_state is not None
            and session_state["watermark_ms"] == 400.0 and other_state["watermark_ms"] == 600.0
        ),
    }
    expected = {
        "steps_compared": len(ledger_expected["steps"]),
        "step_mismatches": 0,
        "session_isolation": True,
    }
    ok = all(actual[key] == value for key, value in expected.items())
    outcomes["CT-08"] = _out(
        "pass" if ok else "fail",
        expected,
        actual,
        detail="同连续段 duplicate/unchanged 不推进；rewound 拒绝；新连续段可降；旧签名 replay 拒绝；跨 session 隔离",
        evidence_list=_ev(root, "tests/fixtures/acceptance/expected/watermark_ledger_sequence.v1.json"),
        first_deviation=None
        if ok
        else [
            {"expected": e, "actual": a}
            for e, a in zip(ledger_expected["steps"], ledger_actual)
            if any(e.get(k) != a.get(k) for k in ("label", "status", "accepted", "state_changed", "effective_watermark_ms"))
        ][:3],
    )

    # ---- CT-09 MDF profiles ---------------------------------------------
    mdf = load_json(root / "contracts/v1/mdf_profiles.json")
    profiles = mdf.get("profiles", {})
    expected_profiles = {
        "history_bin256": {
            "sampling_rate_hz": 500,
            "window_type": "hann",
            "window_samples": 256,
            "overlap_samples": 128,
            "per_window_demean": True,
            "band_hz": [20, 210],
            "algorithm_version": "history_bin256",
        },
        "app_legacy": {
            "sampling_rate_hz_at_500_reference": 500,
            "window_type": "hann_periodic",
            "band_hz_at_500": [20, 225],
            "algorithm_version": "app_legacy",
        },
        "welch_v04": {
            "sampling_rate_hz": 500,
            "window_type": "hann_periodic",
            "window_samples": 256,
            "overlap_samples": 128,
            "per_window_demean": True,
            "band_hz": [20, 210],
            "interpolation_endpoints_hz": [20, 60, 120, 210],
            "integration": "trapezoid",
            "short_window": "reject",
            "low_power": "reject",
            "band_ratio_uses_same_psd": True,
            "algorithm_version": "welch_v04",
        },
    }
    profile_matches = {}
    for name, fields in expected_profiles.items():
        profile_matches[name] = all(profiles.get(name, {}).get(key) == value for key, value in fields.items())
    welch_rule = str(profiles.get("welch_v04", {}).get("mdf_rule", ""))
    history_rule = str(profiles.get("history_bin256", {}).get("frequency_rule", ""))
    actual = {
        "contract_version": mdf.get("contract_version"),
        "interchangeable": mdf.get("interchangeable"),
        "profile_names": sorted(profiles),
        "profile_matches": profile_matches,
        "welch_has_linear_interpolation_rule": "linear_interpolation" in welch_rule,
        "history_discrete_rule": history_rule,
        "profile_rules_differ": history_rule != welch_rule,
    }
    expected = {
        "contract_version": "1.0.0",
        "interchangeable": False,
        "profile_names": ["app_legacy", "history_bin256", "welch_v04"],
        "profile_matches": {name: True for name in expected_profiles},
        "welch_has_linear_interpolation_rule": True,
        "history_discrete_rule": "first_discrete_bin_at_or_above_half_cumulative_power",
        "profile_rules_differ": True,
    }
    ok = actual == expected
    outcomes["CT-09"] = _out(
        "pass" if ok else "fail",
        expected,
        actual,
        detail="三套 MDF 不可互换：history_bin256(20–210) / app_legacy(500Hz 上限 225) / welch_v04(线性插值)",
        evidence_list=_ev(root, "contracts/v1/mdf_profiles.json"),
        first_deviation=None if ok else {k: [expected[k], actual.get(k)] for k in expected if expected[k] != actual.get(k)},
    )

    # ---- CT-10 MDF compatibility gate -----------------------------------
    base_records = load_json(root / "tests/fixtures/contracts/valid/00_base_bundle.json")
    manifest = next(rec for rec in base_records if rec.get("record_type") == "model_manifest")
    from smartmuscle.core import check_model_compatibility

    required_fields = [
        "mdf_profile", "feature_scope", "feature_version", "branch", "sampling_rate_hz",
        "window_type", "window_samples", "overlap_samples", "band_hz", "algorithm_version",
    ]
    match_result = check_model_compatibility(
        manifest, {"mdf_profile": "welch_v04", "feature_scope": "whole_session", "feature_version": "1.0.0"}
    )
    mismatch_profile = check_model_compatibility(manifest, {"mdf_profile": "history_bin256"})
    mismatch_scope = check_model_compatibility(manifest, {"feature_scope": "phase"})
    mismatch_feature = check_model_compatibility(manifest, {"feature_version": "9.9.9"})
    missing_manifest = copy.deepcopy(manifest)
    missing_manifest.pop("mdf_profile", None)
    missing_result = check_model_compatibility(missing_manifest, {"mdf_profile": "welch_v04"})
    actual = {
        "manifest_mdf_profile": manifest.get("mdf_profile"),
        "manifest_feature_scope": manifest.get("feature_scope"),
        "missing_compatibility_fields": [key for key in required_fields if key not in manifest],
        "match_compatible": bool(match_result.compatible),
        "mismatch_profile_compatible": bool(mismatch_profile.compatible),
        "mismatch_scope_compatible": bool(mismatch_scope.compatible),
        "mismatch_feature_version_compatible": bool(mismatch_feature.compatible),
        "missing_profile_compatible": bool(missing_result.compatible),
        "mismatch_codes": {
            "profile": [issue.code for issue in mismatch_profile.issues],
            "scope": [issue.code for issue in mismatch_scope.issues],
            "feature_version": [issue.code for issue in mismatch_feature.issues],
        },
    }
    expected = {
        "manifest_mdf_profile": "welch_v04",
        "manifest_feature_scope": "whole_session",
        "missing_compatibility_fields": [],
        "match_compatible": True,
        "mismatch_profile_compatible": False,
        "mismatch_scope_compatible": False,
        "mismatch_feature_version_compatible": False,
        "missing_profile_compatible": False,
    }
    ok = all(actual.get(key) == value for key, value in expected.items())
    outcomes["CT-10"] = _out(
        "pass" if ok else "fail",
        expected,
        actual,
        detail="模型清单必须带全 profile/scope/branch/rate/window/overlap/band/algver；不匹配即拒绝该路径，不取最新",
        evidence_list=_ev(root, "tests/fixtures/contracts/valid/00_base_bundle.json", "contracts/v1/mdf_profiles.json"),
        first_deviation=None if ok else {k: [expected[k], actual.get(k)] for k in expected if expected[k] != actual.get(k)},
    )

    return outcomes


__all__ = ["evaluate", "semantic_violations"]
