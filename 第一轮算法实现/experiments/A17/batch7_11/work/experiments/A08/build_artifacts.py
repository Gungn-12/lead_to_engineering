#!/usr/bin/env python3
"""A08 收尾产物：抽样表、特征规范、模型清单与给 A09 的主路/独立 FLEX 候选样例。

只写 experiments/A08/ 与 models/A08/。候选来自 **LOSO-SIM05 留出 fold** 的
真实重训因果模型在保存 CSV 数据上的因果回放（available_at 是 coverage_right
假设，不是实测到达延迟）。不是推断性标签，不进行最终计数。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.detection import (
    CAUSAL_STREAMING, MODES, OFFLINE_BASELINE, MODE_COMPONENTS,
    DetectorState, DetectorStateError,  # noqa: F401
    candidate_to_contract, causal_candidates_from_probabilities,
    feature_spec, feature_version, global_sample_indices, load_detector_model,
    load_or_build_dataset, table_summary,
)
from smartmuscle.detection.config import config_summary
from smartmuscle.core import validate_record


OUT = ROOT / "experiments" / "A08"
SPECS = ROOT / "models" / "A08" / "specs"


def _write_json(p: Path, obj: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def build_sampling() -> dict[str, Any]:
    table = global_sample_indices()
    np.save(OUT / "sampling_indices.npy", table.astype(np.int32))
    summary = table_summary(table)
    summary["sessions_csv_line_for_row_0"] = 2
    summary["sessions_csv_line_for_row_99"] = 101
    summary["definition"] = (
        "default_rng(20261130) created once over sessions.csv original 100-row order; "
        "per session sort(rng.choice(3600,240,replace=False)); depends only on counts and seed"
    )
    _write_json(OUT / "sampling_summary.json", summary)
    return summary


def build_feature_specs() -> dict[str, Any]:
    out = {
        "schema_version": "a08.feature_spec.v1",
        "module_version": "A08-B3-R1",
        "contract_version": "1.0.0",
        "rest_reference": {
            "emg": "median of first 50 bin RMS (500 Hz, 50 samples/bin), µV",
            "imu": "median over first 50 bin accel means (100 Hz, 10 samples/bin), axis-wise m/s^2",
            "flex": "median of first 250 raw ADC points together (50 Hz, 5 samples/bin = 50 bins)",
            "causal_scope": "rebuilt from first 50 closed bins of each continuous segment; warmup until ready",
        },
        "profiles": {},
    }
    for profile in (OFFLINE_BASELINE, CAUSAL_STREAMING):
        out["profiles"][profile] = {
            "feature_version": feature_version(profile),
            "modes": {mode: feature_spec(profile, mode) for mode in MODES},
        }
    _write_json(OUT / "feature_spec.json", out)
    SPECS.mkdir(parents=True, exist_ok=True)
    _write_json(SPECS / "feature_spec.json", out)
    return out


def _collect_cards() -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    for p in sorted((ROOT / "models" / "A08").rglob("model_card.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        model_path = p.parent / "model.joblib"
        actual = hashlib.sha256(model_path.read_bytes()).hexdigest() if model_path.exists() else None
        expected = (d.get("files") or {}).get("model_sha256") or d.get("file_sha256")
        d["_card_path"] = str(p.relative_to(ROOT))
        d["_model_path"] = str(model_path.relative_to(ROOT))
        d["_sha_ok"] = bool(actual is not None and actual == expected)
        d["_sig"] = d.get("training", {}).get("fold_id")
        parts = model_path.relative_to(ROOT / "models" / "A08").parts
        d["_kind"] = "deployment_full" if "deployment_full" in parts else "loso"
        cards.append(d)
    return cards


def build_manifests(summary: dict[str, Any]) -> None:
    cfg = config_summary()
    cards = _collect_cards()
    problems = [c["_model_path"] for c in cards if not c["_sha_ok"]]
    by_profile: dict[str, list[dict[str, Any]]] = {}
    for c in cards:
        by_profile.setdefault(c["profile"], []).append(c)
    for profile, ps in by_profile.items():
        entries = []
        for c in ps:
            entries.append({
                "model_id": c["model_id"],
                "model_version": c["model_version"],
                "profile": c["profile"],
                "mode": c["mode"],
                "fold_id": c.get("training", {}).get("fold_id"),
                "kind": c["_kind"],
                "feature_version": c["feature_version"],
                "dimension": c.get("dimension"),
                "thresholds": c.get("thresholds"),
                "model_path": c["_model_path"],
                "card_path": c["_card_path"],
                "file_sha256": c.get("file_sha256"),
                "model_sha256_verifies": c["_sha_ok"],
                "streaming_eligible": c.get("streaming_eligible"),
                "future_feature_offsets_present": c.get("future_feature_offsets_present"),
            })
        man = {
            "schema_version": "a08.model_manifest.v1",
            "module_version": "A08-B3-R1",
            "contract_version": "1.0.0",
            "profile": profile,
            "feature_version": feature_version(profile),
            "model_kind": "activity_detector",
            "runtime": "python_reference",
            "feature_scope": "window",
            "feature_spec": "specs/feature_spec.json",
            "model_count": len(entries),
            "loso_model_count": sum(1 for e in entries if e["kind"] == "loso"),
            "deployment_full_model_count": sum(1 for e in entries if e["kind"] == "deployment_full"),
            "fold_count": 20,
            "modes": MODES,
            "sampling": summary,
            "config": {"config_version": cfg.get("config_version"),
                       "config_sha256": cfg.get("config_sha256"),
                       "parameters": cfg.get("parameters")},
            "entries": entries,
            "sha256_validation": {"checked": len(entries), "failed": len(problems)},
            "notes": [
                "offline_baseline models use future +2/+4-bin features; NEVER load into T1 DetectorState",
                "causal_streaming models use only -8..0-bin trailing features; warmup 50 bins; fit per fold (loso) or all 100 (deployment_full)",
                "loso metrics were computed only with the held-out 5 sessions; deployment_full is not evaluated",
                "A08 does not write final repetition counts or classification labels",
            ],
        }
        _write_json(ROOT / "models" / "A08" / profile / "1.0.0" / "manifest.json", man)
    root_manifest = {
        "schema_version": "a08.root_manifest.v1",
        "module_version": "A08-B3-R1",
        "contract_version": "1.0.0",
        "profiles": {p: {
            "manifest": f"models/A08/{p}/1.0.0/manifest.json",
            "model_count": len(v),
            "loso_models": sum(1 for c in v if c["_kind"] == "loso"),
            "deployment_full_models": sum(1 for c in v if c["_kind"] == "deployment_full"),
            "feature_version": feature_version(p),
        } for p, v in by_profile.items()},
        "sampling": summary,
        "config": {"config_version": cfg.get("config_version"),
                   "config_sha256": cfg.get("config_sha256")},
        "feature_spec": "models/A08/specs/feature_spec.json",
        "sha_validation": {"total_cards": len(cards), "failed": len(problems)},
    }
    _write_json(ROOT / "models" / "A08" / "manifest.json", root_manifest)
    print(f"[artifacts] model cards {len(cards)}, sha failures {len(problems)}")


def build_a09_candidates() -> None:
    ds = load_or_build_dataset()
    fold_id = "LOSO-SIM05"
    session_id = "sess-3c65dc096f480ffd"
    idx = next(i for i, s in enumerate(ds.sessions) if s.session_id == session_id)
    sess = ds.sessions[idx]
    for mode, fname in (("emg_imu_flex", "a09_candidates_main.json"),
                        ("flex", "a09_candidates_flex.json")):
        mdir = ROOT / "models" / "A08" / CAUSAL_STREAMING / "1.0.0" / "loso" / fold_id / mode
        model = load_detector_model(mdir)
        F = ds.window_features(CAUSAL_STREAMING, mode, idx)
        p = np.asarray(model.positive_probability(F), dtype=np.float64)
        active, cands = causal_candidates_from_probabilities(
            p, model.thresholds, mode=mode,
            warmup_bins=int(model.training.get("warmup_bins") or 50),
            session_id=session_id, model_id=model.model_id,
        )
        records = []
        for c in cands:
            rec = candidate_to_contract(c)
            vr = validate_record(rec, record_type="candidate")
            assert vr.valid, vr.errors
            records.append(rec)
        payload = {
            "schema_version": "a08.a09_candidate_sample.v1",
            "module_version": "A08-B3-R1",
            "contract_version": "1.0.0",
            "evidence_level": "retrained_causal_streaming_replay_coverage_right_assumed",
            "profile": CAUSAL_STREAMING,
            "mode": mode,
            "fold_id": fold_id,
            "model_id": model.model_id,
            "model_card": str((mdir / "model_card.json").relative_to(ROOT)),
            "session_id": session_id,
            "subject": sess.subject,
            "exercise": sess.exercise,
            "warmup_bins": int(model.training.get("warmup_bins") or 50),
            "thresholds": model.thresholds,
            "availability_basis": "coverage_right_assumed_from_csv_no_real_arrival_log",
            "candidate_count": len(cands),
            "interval_set_ms": [[c.start_ms, c.end_ms] for c in cands],
            "candidates": [c.to_dict() for c in cands],
            "contract_candidate_records": records,
            "a09_usage": {
                "final_counting_owner": "A09",
                "countable_in_a08": False,
                "note": "每个 contract candidate 的 status=tentative, countable=false；A09 需自行确认/拆分/计数",
            },
        }
        _write_json(OUT / fname, payload)
        print(f"[artifacts] wrote {fname}: {len(cands)} candidates mode={mode}")


def main() -> int:
    summary = build_sampling()
    build_feature_specs()
    build_manifests(summary)
    build_a09_candidates()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
