#!/usr/bin/env python3
"""A00-B7-I1: preserve digest-only batch-seven evidence for batch-eight diff."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

E = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ref(rel: str) -> dict[str, object]:
    p = E / rel
    return {"path": rel, "bytes": p.stat().st_size, "sha256": sha(p)}


def tree_digest(root_rel: str) -> dict[str, object]:
    root = E / root_rel
    files = sorted(p for p in root.rglob("*") if p.is_file())
    lines = "\n".join(
        f"{p.relative_to(E).as_posix()}  {sha(p)}" for p in files
    ) + "\n"
    return {
        "root": root_rel,
        "files": len(files),
        "sha256_of_sorted_path_sha256_list": hashlib.sha256(
            lines.encode("utf-8")
        ).hexdigest(),
    }


def main() -> int:
    bundle_index = json.loads((E / "models/bundles/bundle_index.json").read_text())
    source_models = json.loads(
        (E / "experiments/A00/batch7_prepare/frozen_source_models.v1.json").read_text()
    )
    status = json.loads(
        (E / "experiments/A00/batch7_prepare/contract_dependency_status.v1.json").read_text()
    )
    payload = {
        "schema_version": "a00.batch7.batch8_baseline_digest.v1",
        "owner": "A00",
        "integration_id": "A00-B7-I1",
        "created_on": "2026-12-21",
        "purpose": "Digest-only baseline for batch-8 comparison; no new performance claim and no A19/scale input.",
        "contract": {
            "version": status["contract"]["version"],
            "freeze_tag": status["contract"]["freeze_tag"],
            "key_files": {
                p: ref(p)["sha256"]
                for p in (
                    "contracts/v1/INTERFACES.md",
                    "contracts/v1/OBJECT_DICTIONARY.md",
                    "contracts/v1/VERSIONING.md",
                    "contracts/v1/mdf_profiles.json",
                    "contracts/v1/schema/contract.schema.json",
                    "contracts/v1/schema/runtime_envelope.schema.json",
                )
            },
            "contract_tree": tree_digest("contracts/v1"),
        },
        "inputs": {
            "fixed_replay": ref(
                "experiments/A00/batch7_prepare/fixed_replay_input.v1.json"
            ),
            "python_expected_outputs": ref(
                "experiments/A00/batch7_prepare/python_expected_outputs.v1.json"
            ),
            "frozen_source_models": ref(
                "experiments/A00/batch7_prepare/frozen_source_models.v1.json"
            ),
            "contract_dependency_status": ref(
                "experiments/A00/batch7_prepare/contract_dependency_status.v1.json"
            ),
            "fixed_replay_input_sha256_in_expected_pointer": True,
        },
        "parameters": {
            "A17_7a": ref("configs/A17/7a.config.json"),
            "A17_7b": ref("configs/A17/7b.config.json"),
            "A17_7c": ref("configs/A17/7c.config.json"),
            "A16_threshold_source": ref("configs/A16/coaching.v1.json"),
            "configs_A17_tree": tree_digest("configs/A17"),
        },
        "models": {
            "bundle_index": ref("models/bundles/bundle_index.json"),
            "bundle_count": bundle_index["bundle_count"],
            "fixture_count": bundle_index["fixture_count"],
            "exported_bundles": [
                {
                    "bundle_id": b["bundle_id"],
                    "manifest_path": b["manifest_path"],
                    "manifest_sha256": b["manifest_sha256"],
                    "forest_sha256": b["forest_sha256"],
                    "evidence_level": b["evidence_level"],
                    "deployable": b["deployable"],
                }
                for b in bundle_index["exported_bundles"]
            ],
            "source_inventory_classification": source_models["classification_summary"],
            "source_inventory_verification": source_models["verification"],
            "a05_unavailable": bundle_index["a05_unavailable"],
            "offline_lookahead_banned_from_t1": True,
        },
        "outputs": {
            "7a_parity": ref("experiments/A00/batch7_integration/rerun_7a_parity.json"),
            "7b_parity": ref("experiments/A00/batch7_integration/rerun_7b_parity.json"),
            "7c_parity": ref("experiments/A00/batch7_integration/rerun_7c_parity.json"),
            "7c_mode": ref("experiments/A00/batch7_integration/rerun_7c_mode.json"),
            "node_tests": ref("experiments/A00/batch7_integration/node_tests.log"),
            "python_all": ref("experiments/A00/batch7_integration/pytest_all.log"),
            "python_excluding_stale": ref(
                "experiments/A00/batch7_integration/pytest_all_excluding_a11_stale.log"
            ),
            "python_a17": ref("experiments/A00/batch7_integration/pytest_a17.log"),
            "A17_file_manifest_7c": ref(
                "experiments/A17/7c/file_manifest_7c.sha256"
            ),
            "A17_w_unchanged_7c": ref(
                "experiments/A17/7c/w_unchanged_7c.json"
            ),
            "no_scale_chain_audit": ref(
                "experiments/A00/batch7_integration/no_scale_chain_audit.json"
            ),
            "integration_audit": ref(
                "experiments/A00/batch7_integration/integration_audit.json"
            ),
        },
        "versions": {
            "A17_final": "A17-B7C-R1",
            "A17_7a": "A17-B7A-R1",
            "A17_7b": "A17-B7B-R1",
            "A16_threshold_source": "A16-CFG-B6-R2",
            "contract": "1.0.0",
            "python": status["python"]["version"],
            "node": status["node"]["version"],
            "a19_included": False,
            "scale_input_present": False,
        },
        "scope_note": "Batch 7 is the no-scale baseline. Batch 8 must compare to these digests; A19 is not included and must not alter mainline results when disabled.",
    }
    dst = HERE / "batch8_baseline_digest.v1.json"
    dst.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "written": str(dst.relative_to(E)),
        "bundle_count": payload["models"]["bundle_count"],
        "fixture_count": payload["models"]["fixture_count"],
        "contract_version": payload["contract"]["version"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
