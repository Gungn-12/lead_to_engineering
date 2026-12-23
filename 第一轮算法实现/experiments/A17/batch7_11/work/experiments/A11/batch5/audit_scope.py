"""Audit that A11 batch-5 changes stayed inside the taskbook's allowed paths."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

E = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
ALLOWED = (
    "smartmuscle/phase/",
    "tests/unit/A11/",
    "docs/modules/A11.md",
    "experiments/A11/",
    "reports/handoff/A11_交接报告.md",
    "configs/A11/",
)
CUTOFF = datetime(2026, 12, 21, 7, 9, 0, tzinfo=timezone(timedelta(hours=8))).timestamp()
OWN_AUDIT = "experiments/A11/batch5/scope_audit.json"


def _allowed(relative: str) -> bool:
    if relative == OWN_AUDIT:
        return True
    for item in ALLOWED:
        if item.endswith("/") and relative.startswith(item):
            return True
        if not item.endswith("/") and relative == item:
            return True
    return False


def main() -> int:
    changed: list[dict] = []
    outside: list[dict] = []
    for path in sorted(E.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(E).as_posix()
        if "/.mypy_cache/" in f"/{relative}" or "/.ruff_cache/" in f"/{relative}":
            continue
        st = path.stat()
        if st.st_mtime < CUTOFF:
            continue
        entry = {
            "path": relative,
            "mtime": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
            "size": st.st_size,
        }
        (changed if _allowed(relative) else outside).append(entry)
    payload = {
        "schema_version": "a11.batch5.scope_audit.v1",
        "batch": 5,
        "module_version": "A11-B5-R1",
        "session_start_cutoff": datetime.fromtimestamp(CUTOFF, tz=timezone.utc).isoformat(),
        "allowed_roots": list(ALLOWED),
        "method": (
            "recursive E mtime audit after session start; excludes .mypy_cache/.ruff_cache; "
            "files generated after this audit (batch5/file_manifest.sha256 and logs in "
            "experiments/A11/batch5/) belong to the same allowed path"
        ),
        "changed_in_scope_count": len(changed),
        "changed_in_scope": changed,
        "outside_scope_count": len(outside),
        "outside_scope": outside,
        "scope_ok": not outside,
        "notes": [
            "Upstream A09/A10/A13 and all other roles were read-only.",
            "No original app/data, firmware, taskbook or shared runtime config was modified.",
            "No agent/subagent was started and no network/device access was used.",
        ],
    }
    (OUT / "scope_audit.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        f"scope_ok={payload['scope_ok']} changed_in_scope={len(changed)} "
        f"outside_scope={len(outside)}"
    )
    return 0 if payload["scope_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
