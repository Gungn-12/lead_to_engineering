"""Write experiments/A09/file_manifest.sha256 for the A09-owned deliverables."""

from __future__ import annotations

import hashlib
from pathlib import Path

E = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "file_manifest.sha256"
ROOTS = [
    "smartmuscle/repetitions",
    "tests/unit/A09",
    "configs/A09",
    "experiments/A09",
]
FILES = ["docs/modules/A09.md", "reports/handoff/A09_交接报告.md"]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    paths: list[Path] = []
    for root in ROOTS:
        base = E / root
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            if path.name == ".DS_Store" or path.resolve() == OUT.resolve():
                continue
            paths.append(path)
    for relative in FILES:
        paths.append(E / relative)
    lines = []
    for path in sorted(set(paths)):
        lines.append(f"{_sha256(path)}  {path.relative_to(E).as_posix()}")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(lines)} hashes to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
