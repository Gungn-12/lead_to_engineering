"""Write SHA-256 of every A15-owned delivered file; excludes itself and check log."""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TARGETS = [
    ROOT / "smartmuscle/coordination",
    ROOT / "configs/A15",
    ROOT / "tests/unit/A15",
    ROOT / "docs/modules/A15.md",
    ROOT / "experiments/A15",
    ROOT / "reports/handoff/A15_交接报告.md",
]
EXCLUDED = {
    HERE / "file_manifest.sha256",
    HERE / "logs/manifest_check.log",
}


def main():
    paths = []
    for target in TARGETS:
        if target.is_file():
            paths.append(target)
        elif target.is_dir():
            paths.extend(item for item in target.rglob("*") if item.is_file())
    paths = sorted(set(paths) - EXCLUDED)
    lines = []
    for path in paths:
        relative = path.relative_to(ROOT).as_posix()
        value = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{value}  {relative}")
    (HERE / "file_manifest.sha256").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    print(f"manifest entries: {len(lines)}")


if __name__ == "__main__":
    main()
