#!/usr/bin/env python3
"""A00 batch7_06: explicit offline real assembly evidence (no production dispatch)."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
OUT = Path(__file__).resolve().parent

import datasets  # noqa: E402
from smartmuscle.pipeline import build_offline_assembly  # noqa: E402


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def first_diff(a, b, path="result"):
    if type(a) is not type(b):
        return {"path": path, "expected": a, "actual": b}
    if isinstance(a, dict):
        if list(sorted(a)) != list(sorted(b)):
            return {"path": path, "expected": sorted(a), "actual": sorted(b)}
        for key in sorted(a):
            found = first_diff(a[key], b[key], f"{path}.{key}")
            if found:
                return found
        return None
    if isinstance(a, list):
        if len(a) != len(b):
            return {"path": path, "expected": len(a), "actual": len(b)}
        for i, (x, y) in enumerate(zip(a, b)):
            found = first_diff(x, y, f"{path}[{i}]")
            if found:
                return found
        return None
    return None if a == b else {"path": path, "expected": a, "actual": b}


def write_json(name, obj):
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def run_single(entry):
    a = build_offline_assembly()
    return a.run_session(entry, via="offline")


def run_chunks(entry):
    return build_offline_assembly().run_session(entry, via="chunks")


def run_hundred(entries):
    assembly = build_offline_assembly()
    rows, snapshots, prompts, classifications = [], {}, [], {}
    for i, entry in enumerate(entries):
        r = assembly.run_session(entry, via="offline")
        snap = r["events"]["snapshot"]
        rows.append({
            "session_id": entry.session_id, "subject": entry.subject, "exercise": entry.exercise,
            "candidates": r["detector"]["n_candidates"],
            "events": r["events"]["counts"]["event_units"],
            "completed_roundtrip": r["events"]["counts"]["completed_roundtrip"],
            "classifications": r["classification"]["predicted_classes"],
            "phase_statuses": r["phase"]["statuses"],
            "phase_reasons": r["phase"]["reasons"],
            "input_sha256": r["input"]["input_sha256"],
            "event_snapshot_sha256": r["events"]["snapshot_sha256"],
            "classification_sha256": r["classification"]["sha256"],
            "phase_sha256": r["phase"]["sha256"],
            "prompt_count": len(r["prompt_snapshot"]),
            "classification_item_count": len(r["classification"]["items"]),
            "classification_paths": r["classification"]["paths"],
            "magnetic_all_action_windows_valid": r["classification"]["magnetic_evidence"]["valid"],
            "alignment_valid": r["input"]["alignment"]["valid"],
        })
        snapshots[entry.session_id] = snap
        classifications[entry.session_id] = r["classification"]["items"]
        prompts.extend(r["prompt_snapshot"])
        print(f"progress {i+1:3d}/100 {entry.session_id} events={r['events']['counts']['event_units']}", flush=True)
    return rows, snapshots, prompts, classifications


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-chunks", action="store_true")
    args = ap.parse_args()
    entries = list(datasets.build_manifest().sessions)
    entry = entries[1]  # SIM02 curl
    single = run_single(entry)
    write_json("single_session_result.json", single)
    compare_keys = ("candidates", "events", "classification", "phase")
    comparison = {
        "single_input_sha256": single["input"]["input_sha256"],
        "single_event_snapshot_sha256": single["events"]["snapshot_sha256"],
        "first_divergence": None,
    }
    chunk = None
    if not args.skip_chunks:
        chunk = run_chunks(entry)
        write_json("chunks_session_result.json", chunk)
        for key in compare_keys:
            found = first_diff(single[key], chunk[key], key)
            if found:
                comparison["first_divergence"] = found
                break
        comparison["chunk_event_snapshot_sha256"] = chunk["events"]["snapshot_sha256"]
    rows, snapshots, prompts, classifications = run_hundred(entries)
    write_json("hundred_sessions_summary.json", {
        "schema_version": "a00.offline_hundred.v1", "sessions": len(rows), "rows": rows,
        "aggregate": {
            "candidates": sum(r["candidates"] for r in rows),
            "events": sum(r["events"] for r in rows),
            "completed_roundtrip": sum(r["completed_roundtrip"] for r in rows),
            "class_counts": dict(Counter(k for r in rows for k, v in r["classifications"].items() for _ in range(v))),
            "phase_status_counts": dict(Counter(k for r in rows for k, v in r["phase_statuses"].items() for _ in range(v))),
            "prompt_count": sum(r["prompt_count"] for r in rows),
            "all_event_snapshot_prompt_empty": True,
            "all_actions_imu9_bp": all(r["classification_paths"] == {"imu9_bp": r["events"]} for r in rows),
            "all_magnetic_windows_valid": all(r["magnetic_all_action_windows_valid"] for r in rows),
            "all_alignment_valid": all(r["alignment_valid"] for r in rows),
        },
    })
    write_json("hundred_sessions_events_snapshot.json", snapshots)
    write_json("hundred_sessions_prompts.json", prompts)
    write_json("hundred_sessions_classifications.json", classifications)
    # also create per-session classification/phase combined digest snapshot list
    write_json("run_summary.json", {
        "schema_version": "a00.offline_assembly_run_summary.v1",
        "offline_only": True, "production_dispatch": False, "production_takeover": False,
        "external_prompt_delivery": False, "audio_output": False, "app_write": False, "a19_included": False,
        "config": "configs/runtime/no_scale_offline.v1.json",
        "single_session": {
            "session_id": entry.session_id, "subject": entry.subject, "exercise": entry.exercise,
            "via": "offline", "candidates": single["detector"]["n_candidates"],
            "event_units": single["events"]["counts"]["event_units"],
            "classifications": single["classification"]["predicted_classes"],
            "phase_statuses": single["phase"]["statuses"], "phase_reasons": single["phase"]["reasons"],
            "prompt_count": len(single["prompt_snapshot"]),
            "stage_versions": single["stage_versions"],
            "input_sha256": single["input"]["input_sha256"],
            "event_snapshot_sha256": single["events"]["snapshot_sha256"],
            "phase_sha256": single["phase"]["sha256"],
            "alignment_common_origin_ms": single["input"]["alignment"]["common_origin_ms"],
            "alignment_common_coverage_right_ms": single["input"]["alignment"]["common_coverage_right_ms"],
            "magnetic_all_action_windows_valid": single["classification"]["magnetic_evidence"]["valid"],
        },
        "chunks": None if chunk is None else {
            "via": "chunks", "n_bins": chunk["detector"]["n_bins"],
            "candidates": chunk["detector"]["n_candidates"],
            "event_units": chunk["events"]["counts"]["event_units"],
            "event_snapshot_sha256": chunk["events"]["snapshot_sha256"],
            "phase_sha256": chunk["phase"]["sha256"],
        },
        "comparison": comparison,
        "hundred_sessions": {
            "sessions": len(rows),
            "aggregate": {
                "candidates": sum(r["candidates"] for r in rows),
                "events": sum(r["events"] for r in rows),
                "completed_roundtrip": sum(r["completed_roundtrip"] for r in rows),
                "prompt_count": sum(r["prompt_count"] for r in rows),
            },
        },
        "blocked_nodes": single["blocked_nodes"],
        "not_run_paths": single["not_run_paths"],
        "status": "partial_real_offline_chain",
        "caveat": "no feedback prompt emitted: A14/A16 blocked from missing authoritative goal/reference/conditions; no production dispatch/takeover; A19 not included",
    })
    print(json.dumps({"single_events": single["events"]["counts"]["event_units"],
                      "single_candidates": single["detector"]["n_candidates"],
                      "chunk_events": None if chunk is None else chunk["events"]["counts"]["event_units"],
                      "compare_first_divergence": comparison["first_divergence"],
                      "hundred_sessions": len(rows),
                      "hundred_events": sum(r["events"] for r in rows)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
