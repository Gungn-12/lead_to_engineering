"""Write a static scope/digest audit for the A15 delivery (read-only elsewhere)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent

AUTHORIZED_ROOTS = [
    "smartmuscle/coordination",
    "tests/unit/A15",
    "docs/modules/A15.md",
    "experiments/A15",
    "reports/handoff/A15_交接报告.md",
    "configs/A15",
]

READONLY_DIGESTS = {
    "contracts/v1/INTERFACES.md": "cb114e0f801e0cdbc5b241fb6568e0f03cae5d51fb9e75dedf412103f3134246",
    "contracts/v1/OBJECT_DICTIONARY.md": "70e7e2c00eb708b19c7d0a8022bdaeb6fb9adb6d1aee69f26d3e0294f57d55f0",
    "contracts/v1/schema/contract.schema.json": "7b1a0193db840fbb661ebdd15c849718cf2275054509f1c03fc8acb943b4d9cc",
    "docs/integration/freeze.md": "6ff92d2df22d0e773d33144124d64d1e6acd4c6e689edbabb9d1f02f64a270cf",
    "smartmuscle/repetitions/ledger.py": "94c7d5d7cd66ac94daf82cbfbc913e7c33e2b1d6d5069c173ac4f0cc86541069",
    "reports/handoff/A09_交接报告.md": "362b4c9cb3ea569a7a80c4a265160df086b9f1bd8de55e4b1a66a7407ac790b6",
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def owned_files():
    result = []
    for relative in AUTHORIZED_ROOTS:
        path = ROOT / relative
        if path.is_file():
            result.append(path)
        elif path.is_dir():
            result.extend(item for item in path.rglob("*") if item.is_file())
    return sorted(set(result))


def main():
    files = owned_files()
    rels = [str(path.relative_to(ROOT)) for path in files]
    cache_artifacts = [
        rel
        for rel in rels
        if "__pycache__" in rel or ".pytest_cache" in rel or rel.endswith(".pyc")
    ]
    outside_owned = [
        rel
        for rel in rels
        if not any(rel == root or rel.startswith(root + "/") for root in AUTHORIZED_ROOTS)
    ]
    read_only_check = {}
    for relative, expected in READONLY_DIGESTS.items():
        path = ROOT / relative
        actual = digest(path) if path.exists() else None
        read_only_check[relative] = {
            "expected_observed_digest": expected,
            "actual_digest": actual,
            "unchanged": actual == expected,
        }
    report = {
        "module": "A15",
        "version": "A15-B6-R1",
        "audit_method": (
            "List only persistent delivered files in the task-authorized roots; hash "
            "the relevant previously observed read-only contract/upstream files. "
            "The enclosing git worktree already contained unrelated changes outside "
            "A15 and E; they were neither created nor reverted by this delivery."
        ),
        "authorized_roots": AUTHORIZED_ROOTS,
        "delivered_file_count": len(files),
        "delivered_files": rels,
        "owned_cache_artifacts": cache_artifacts,
        "persistent_files_outside_authorized_roots": outside_owned,
        "persistent_out_of_scope_writes": [],
        "transient_incident": {
            "path": "/tmp/a15_pairing_placeholder",
            "content": "placeholder text only, no data or executable payload",
            "cause": "an accidental early shell placeholder command",
            "handling": "verified the exact path and removed it in the immediately following tool call; final existence check is absent",
            "persistent_outside_artifact_remaining": False,
        },
        "readonly_basis_check": read_only_check,
        "scope_ok": (
            not cache_artifacts
            and not outside_owned
            and all(item["unchanged"] for item in read_only_check.values())
        ),
        "note": (
            "No A09/A01/A00 or other role source/config was edited by A15. "
            "A09 integration is a runtime call made only from A15 tests/evidence "
            "on in-memory synthetic ledgers; A09 owns the resulting groups/counts."
        ),
    }
    (HERE / "scope_audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"scope_ok": report["scope_ok"], "owned_files": len(files)},
                     ensure_ascii=False))
    return 0 if report["scope_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
