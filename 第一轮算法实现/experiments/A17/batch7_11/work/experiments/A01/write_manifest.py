"""Write the A01-owned file manifest (excluding the manifest itself)."""

from __future__ import annotations

import hashlib
from pathlib import Path


E = Path(__file__).resolve().parents[2]
OUT = E / "experiments" / "A01" / "file_manifest.sha256"
CHECK_LOG = E / "experiments" / "A01" / "manifest_check.log"
ROOTS = [
    E / "contracts" / "v1",
    E / "smartmuscle" / "core",
    E / "tests" / "fixtures" / "contracts",
    E / "tests" / "unit" / "A01",
    E / "experiments" / "A01",
    E / "configs" / "A01",
]
SINGLE_FILES = [
    E / "docs" / "modules" / "A01.md",
    E / "reports" / "handoff" / "A01_交接报告.md",
]


def main() -> None:
    files: set[Path] = set(SINGLE_FILES)
    for root in ROOTS:
        for path in root.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts and path not in {OUT, CHECK_LOG}:
                files.add(path)
    lines = []
    for path in sorted(files, key=lambda item: item.relative_to(E).as_posix()):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.relative_to(E).as_posix()}")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT} with {len(lines)} files")


if __name__ == "__main__":
    main()
