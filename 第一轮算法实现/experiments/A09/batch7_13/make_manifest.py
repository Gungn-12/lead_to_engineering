"""Write file_manifest.sha256 for batch7_13 A09 outputs (exclude manifest and tmp)."""

from __future__ import annotations

import hashlib
from pathlib import Path

D = Path(__file__).resolve().parent


def main():
    rows = []
    for path in sorted(D.rglob("*")):
        rel = path.relative_to(D)
        if not path.is_file() or rel.parts[0] == "tmp" or rel.name == "file_manifest.sha256":
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append((digest, rel.as_posix()))
    (D / "file_manifest.sha256").write_text(
        "".join(f"{digest}  {rel}\n" for digest, rel in rows), encoding="utf-8"
    )
    print(f"wrote {D / 'file_manifest.sha256'} ({len(rows)} files)")


if __name__ == "__main__":
    main()
