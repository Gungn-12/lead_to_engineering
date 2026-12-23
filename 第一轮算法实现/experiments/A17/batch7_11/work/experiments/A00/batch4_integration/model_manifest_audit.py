#!/usr/bin/env python3
"""A00-B4-I1 independent hash/structure audit of A05/A10 model manifests."""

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


def _json(rel: str) -> Any:
    return json.loads((E / rel).read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _a05() -> dict[str, Any]:
    result: dict[str, Any] = {}
    for label, rel in (
        ("given", "models/A05/given_segment/1.0.0/manifest.json"),
        ("auto", "models/A05/auto_segment/1.0.0/manifest.json"),
    ):
        manifest = _json(rel)
        artifacts = list(manifest["artifacts"]) + list(
            manifest["research_full_artifacts"]
        )
        bad_model: list[str] = []
        bad_card: list[str] = []
        card_boundaries: Counter[str] = Counter()
        for item in artifacts:
            if _sha(E / item["model_path"]) != item["model_sha256"]:
                bad_model.append(item["model_id"])
            if _sha(E / item["card_path"]) != item["card_sha256"]:
                bad_card.append(item["model_id"])
            card = json.loads((E / item["card_path"]).read_text(encoding="utf-8"))
            card_boundaries[str(card.get("boundary_source"))] += 1
        keys = ("boundary_source", "streaming_eligible", "production_deployed")
        applicable = manifest.get("applicable_path", {})
        result[label] = {
            "ok": bool(
                len(manifest["artifacts"]) == 60
                and len(manifest["research_full_artifacts"]) == 3
                and not bad_model
                and not bad_card
                and applicable.get("streaming_eligible") is False
            ),
            "manifest": rel,
            "model_version": manifest["model_version"],
            "module_version": manifest["module_version"],
            "delivery_version": manifest.get("delivery_version"),
            "feature_version": manifest["feature_spec"]["feature_version"],
            "boundary_source": manifest.get("boundary_source"),
            "loso_fold_artifacts": len(manifest["artifacts"]),
            "research_full_artifacts": len(manifest["research_full_artifacts"]),
            "model_sha_mismatches": bad_model,
            "card_sha_mismatches": bad_card,
            "card_boundary_counts": dict(card_boundaries),
            "applicable_path": {key: applicable.get(key) for key in keys},
        }
    return {
        "ok": all(item["ok"] for item in result.values()),
        "manifests": result,
    }


def _a10() -> dict[str, Any]:
    root = _json("models/A10/manifest.json")
    family_results: dict[str, Any] = {}
    all_bad: list[str] = []
    for family_name, family in root["families"].items():
        rel = family["manifest"]
        manifest = _json(rel)
        entries = list(manifest["entries"])
        role_counts = Counter(item["role"] for item in entries)
        bad: list[str] = []
        feature_bad: list[str] = []
        a01_present = 0
        a01_valid = 0
        for item in entries:
            card = _json(item["card"])
            if _sha(E / item["weights"]) != item["weights_sha256"]:
                bad.append(item["model_id"] + "::weights")
            if (
                card.get("weights_sha256") != item["weights_sha256"]
                or card.get("model_id") != item["model_id"]
                or card.get("mode") != item["mode"]
                or card.get("model_version") != item["model_version"]
            ):
                bad.append(item["model_id"] + "::card-link")
            card_feature = card.get("feature_spec", {}).get("feature_version")
            if card_feature != item["feature_version"]:
                feature_bad.append(item["model_id"])
            if card.get("a01_model_manifest") is not None:
                a01_present += 1
                a01_valid += int(
                    validate_record(card["a01_model_manifest"]).valid
                )
        expected_loso = family["loso_models"]
        expected_full = family["full_models"]
        ok = (
            not bad
            and not feature_bad
            and len(entries) == family["models"]
            and role_counts.get("loso", 0) == expected_loso
            and role_counts.get("full", 0) == expected_full
            and _sha(E / rel) == family["sha256"]
        )
        family_results[family_name] = {
            "ok": bool(ok),
            "manifest": rel,
            "models": len(entries),
            "roles": dict(role_counts),
            "manifest_sha256_matches_root": _sha(E / rel) == family["sha256"],
            "weight_sha_mismatches": [name for name in bad if name.endswith("::weights")],
            "card_link_mismatches": [
                name for name in bad if name.endswith("::card-link")
            ],
            "feature_version_mismatches": feature_bad,
            "a01_model_manifest_cards": a01_present,
            "a01_model_manifest_valid": a01_valid,
            "modes": sorted({item["mode"] for item in entries}),
            "feature_versions": sorted({item["feature_version"] for item in entries}),
        }
        all_bad.extend(bad + feature_bad)
    return {
        "ok": bool(
            all_bad == []
            and sum(item["models"] for item in family_results.values())
            == root["model_count"]
            == 105
        ),
        "root_manifest": "models/A10/manifest.json",
        "root_model_count": root["model_count"],
        "families": family_results,
        "root_config": root["config"],
        "root_config_sha_matches": _sha(E / root["config"]["path"])
        == root["config"]["sha256"],
        "deployment_backup": root["deployment_backup"],
    }


def _file_manifest_counts() -> dict[str, Any]:
    names = {
        "A10": "experiments/A00/batch4_integration/A10_manifest_check.log",
        "A11": "experiments/A00/batch4_integration/A11_manifest_check.log",
        "A05_batch4": "experiments/A00/batch4_integration/batch4_manifest_check.log",
    }
    result: dict[str, Any] = {}
    for role, rel in names.items():
        lines = (E / rel).read_text(encoding="utf-8").splitlines()
        result[role] = {
            "log": rel,
            "ok": all(line.endswith(": OK") for line in lines),
            "files": len(lines),
        }
    # A09 did not deliver a self-owned file_manifest.sha256 at integration time.
    result["A09"] = {
        "file_manifest_present": (E / "experiments/A09/file_manifest.sha256").exists(),
        "note": "A09 did not provide a top-level delivery file manifest; A00 snapshot covers it.",
    }
    return result


def main() -> int:
    a05 = _a05()
    a10 = _a10()
    files = _file_manifest_counts()
    payload = {
        "audit": "A00-B4-I1 model/file manifest audit",
        "all_ok": bool(a05["ok"] and a10["ok"]),
        "a05": a05,
        "a10": a10,
        "file_manifests": files,
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"all_ok": payload["all_ok"],
                      "a05": a05["ok"], "a10": a10["ok"]}, ensure_ascii=False))
    return 0 if payload["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
