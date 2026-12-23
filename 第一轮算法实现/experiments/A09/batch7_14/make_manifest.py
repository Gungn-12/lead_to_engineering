"""Write file_manifest.sha256 relative to E (exclude manifest and tmp)."""

from __future__ import annotations

import hashlib
from pathlib import Path

D = Path(__file__).resolve().parent
ROOT = D.parents[2]


def main():
    rows = []
    for path in sorted(D.rglob("*")):
        rel_d = path.relative_to(D)
        if not path.is_file() or rel_d.parts[0] == "tmp" or rel_d.name == "file_manifest.sha256":
            continue
        rel_e = path.relative_to(ROOT).as_posix()
        rows.append((hashlib.sha256(path.read_bytes()).hexdigest(), rel_e))
    (D / "file_manifest.sha256").write_text(
        "".join(f"{digest}  {rel}\n" for digest, rel in rows), encoding="utf-8"
    )
    print(f"wrote {D / 'file_manifest.sha256'} ({len(rows)} files, relative to E)")


if __name__ == "__main__":
    main()
