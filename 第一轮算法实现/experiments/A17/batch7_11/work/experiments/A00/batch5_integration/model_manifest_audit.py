#!/usr/bin/env python3
"""A00-B5-I1: independent audit of A10 B5 model snapshot and freeze manifest."""

from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.core import validate_record  # noqa: E402

OUT = Path(__file__).resolve().parent / "model_manifest_audit.json"


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    root_path = E / "models/A10/manifest.v2.json"
    root = _json(root_path)
    deployment_rel = root["families"]["deployment_backup_emg_flex_whole_session"][
        "manifest"
    ]
    deployment_path = E / deployment_rel
    deployment = _json(deployment_path)
    entries = deployment["entries"]
    roles = Counter(item["role"] for item in entries)
    bad_weights: list[str] = []
    bad_cards: list[str] = []
    a01_present = 0
    a01_valid = 0
    new_hashes: set[str] = set()
    for item in entries:
        if _sha(E / item["weights"]) != item["weights_sha256"]:
            bad_weights.append(item["model_id"])
        new_hashes.add(item["weights_sha256"])
        card = _json(E / item["card"])
        if (
            card.get("weights_sha256") != item["weights_sha256"]
            or card.get("model_id") != item["model_id"]
            or card.get("model_version") != item["model_version"]
            or card.get("feature_spec", {}).get("feature_version")
            != item["feature_version"]
            or card.get("feature_spec", {}).get("mdf_profile") != "welch_v04"
            or card.get("feature_spec", {}).get("feature_scope") != "whole_session"
        ):
            bad_cards.append(item["model_id"])
        manifest = card.get("a01_model_manifest")
        if manifest is not None:
            a01_present += 1
            a01_valid += int(validate_record(manifest).valid)

    # Independently verify the preserved 105 old weights against their old
    # family manifests, rather than trusting only training_audit flags.
    old_root = _json(E / "models/A10/manifest.json")
    old_hashes: set[str] = set()
    old_bad: list[str] = []
    old_entry_count = 0
    for family_name in ("auto_segment_imu", "given_segment_historical"):
        family = old_root["families"][family_name]
        manifest = _json(E / family["manifest"])
        manifest_ok = _sha(E / family["manifest"]) == family["sha256"]
        if not manifest_ok:
            old_bad.append(family_name + "::manifest")
        for item in manifest["entries"]:
            old_entry_count += 1
            if _sha(E / item["weights"]) != item["weights_sha256"]:
                old_bad.append(item["model_id"])
            old_hashes.add(item["weights_sha256"])

    family_checks: dict[str, Any] = {}
    for name, family in root["families"].items():
        manifest_path = E / family["manifest"]
        family_checks[name] = {
            "models": family["models"],
            "manifest_sha256_matches": _sha(manifest_path) == family["sha256"],
            "manifest": family["manifest"],
        }
    freeze = _json(E / "models/A10/FREEZE-B5-R1.json")
    freeze_bad: list[str] = []
    for artifact in freeze["critical_artifacts"]:
        path = E / artifact["path"]
        if not path.is_file():
            freeze_bad.append(artifact["path"] + "::missing")
            continue
        if _sha(path) != artifact["sha256"] or path.stat().st_size != artifact["bytes"]:
            freeze_bad.append(artifact["path"])

    config = _json(E / root["config"]["path"])
    end_side = _json(E / "models/A10/end_side_input_contract.v1.json")
    deploy_family = root["families"]["deployment_backup_emg_flex_whole_session"]
    end_side_reference = deploy_family["end_side_input_contract"]
    config_ok = (
        _sha(E / root["config"]["path"]) == root["config"]["sha256"]
        and config.get("config_version") == "A10-CFG-B5-R1"
    )
    end_side_ok = (
        _sha(E / end_side_reference["path"]) == end_side_reference["sha256"]
    )
    overlap = old_hashes & new_hashes
    payload = {
        "audit": "A00-B5-I1 A10 B5 model/manifest audit",
        "all_ok": bool(
            root["model_count"] == 126
            and sum(family["models"] for family in root["families"].values()) == 126
            and family_checks["auto_segment_imu"]["models"] == 63
            and family_checks["given_segment_historical"]["models"] == 42
            and family_checks["deployment_backup_emg_flex_whole_session"]["models"] == 21
            and all(item["manifest_sha256_matches"] for item in family_checks.values())
            and len(entries) == 21
            and roles == {"loso": 20, "full": 1}
            and not bad_weights
            and not bad_cards
            and a01_present == a01_valid == 21
            and not freeze_bad
            and old_entry_count == 105
            and not old_bad
            and len(old_hashes) == 105
            and len(new_hashes) == 21
            and not overlap
            and config_ok
            and end_side_ok
        ),
        "root_manifest": "models/A10/manifest.v2.json",
        "root_sha256": _sha(root_path),
        "root_model_count": root["model_count"],
        "root_module_version": root["module_version"],
        "families": family_checks,
        "deployment_backup": {
            "manifest": deployment_rel,
            "sha256": _sha(deployment_path),
            "model_version": deployment["model_version"],
            "model_count": deployment["model_count"],
            "roles": dict(roles),
            "feature_version": deployment["feature_spec"]["feature_version"],
            "feature_scope": deployment["feature_spec"]["feature_scope"],
            "mdf_profile": deployment["feature_spec"]["mdf_profile"],
            "weights_bad": bad_weights,
            "card_link_bad": bad_cards,
            "a01_model_manifest_present": a01_present,
            "a01_model_manifest_valid": a01_valid,
        },
        "old_105": {
            "count": old_entry_count,
            "distinct_weight_hashes": len(old_hashes),
            "mismatches": old_bad,
        },
        "new_vs_old_weight_overlap": sorted(overlap),
        "freeze_id": freeze["freeze_id"],
        "freeze_critical_artifacts": len(freeze["critical_artifacts"]),
        "freeze_critical_bad": freeze_bad,
        "config_ok": config_ok,
        "end_side_input_contract_ok": end_side_ok,
        "config_version": config["config_version"],
        "end_side_contract_schema": end_side.get("schema_version"),
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"all_ok": payload["all_ok"], "models": root["model_count"],
                      "freeze_bad": len(freeze_bad)}, ensure_ascii=False))
    return 0 if payload["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

