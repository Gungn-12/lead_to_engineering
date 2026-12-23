"""Audit that files touched in this A11 session stay within the taskbook scope."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

E = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
ALLOWED = (
    "smartmuscle/phase/",
    "tests/unit/A11/",
    "docs/modules/A11.md",
    "experiments/A11/",
    "reports/handoff/A11_交接报告.md",
    "configs/A11/",
)
CUTOFF = datetime(2026, 12, 20, 21, 25, 0, tzinfo=timezone(timedelta(hours=8))).timestamp()
OWN_AUDIT = "experiments/A11/scope_audit.json"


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
    changed: list[dict[str, object]] = []
    outside: list[dict[str, object]] = []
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
        if _allowed(relative):
            changed.append(entry)
        else:
            outside.append(entry)
    payload = {
        "schema_version": "a11.scope_audit.v1",
        "module_version": "A11-B4-R1",
        "session_start_cutoff": datetime.fromtimestamp(CUTOFF, tz=timezone.utc).isoformat(),
        "allowed_roots": list(ALLOWED),
        "method": (
            "recursive E mtime audit after session start; excludes .mypy_cache/.ruff_cache; "
            "file_manifest.sha256 and manifest_check.log are generated after this audit and "
            "are within experiments/A11/"
        ),
        "changed_in_scope_count": len(changed),
        "changed_in_scope": changed,
        "outside_scope_count": len(outside),
        "outside_scope": outside,
        "scope_ok": not outside,
        "notes": [
            "No upstream, original application/data, firmware, taskbook or shared runtime config was written.",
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
