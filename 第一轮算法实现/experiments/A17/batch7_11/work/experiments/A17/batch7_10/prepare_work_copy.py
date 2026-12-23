#!/usr/bin/env python3
"""Create a shallow isolated Node test workspace under D/work.

- deployment/ is copied so import.meta.url resolves under D (old hard-coded
  scratch paths then land under D/work, not E).
- read-only trees are symlinked; repair1/test_scratch is a fresh D-local dir.
- D itself is not copied (no recursion).
"""
from pathlib import Path
import shutil
import sys

E = Path(__file__).resolve().parents[3]
D = E / "experiments/A17/batch7_10"
WORK = D / "work"
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir(parents=True)

for child in E.iterdir():
    if child.name in ("deployment", "experiments", ".DS_Store"):
        continue
    (WORK / child.name).symlink_to(child, target_is_directory=child.is_dir())

shutil.copytree(E / "deployment", WORK / "deployment")

wexp = WORK / "experiments"
wexp.mkdir()
for child in (E / "experiments").iterdir():
    if child.name == "A17":
        continue
    (wexp / child.name).symlink_to(child, target_is_directory=True)
wa17 = wexp / "A17"
wa17.mkdir()
for child in (E / "experiments/A17").iterdir():
    if child.name == "repair1":
        continue
    (wa17 / child.name).symlink_to(child, target_is_directory=True)
wr1 = wa17 / "repair1"
wr1.mkdir()
for child in (E / "experiments/A17/repair1").iterdir():
    if child.name == "test_scratch":
        continue
    (wr1 / child.name).symlink_to(child, target_is_directory=child.is_dir())
(wr1 / "test_scratch").mkdir()
print(WORK)
