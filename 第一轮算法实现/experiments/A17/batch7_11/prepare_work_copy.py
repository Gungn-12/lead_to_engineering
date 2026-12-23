#!/usr/bin/env python3
"""Build D/work as a full isolated copy for Node + pytest (batch7_11).

- Copy source, tests, fixtures, models symlink only (read-only), reports (read-only),
  experiments (minus D itself and all old work self-links).
- Scratch directories become real writable D-local copies, never symlinks to E.
- No copying of D itself; old work symlink trees are excluded.
"""
from __future__ import annotations
import json, os, shutil
from pathlib import Path

E = Path(__file__).resolve().parents[3]
D = E / "experiments/A17/batch7_11"
WORK = D / "work"


def ignore_experiments(src, names):
    p = Path(src)
    out = set()
    if "work" in names:
        out.add("work")  # old work self-link trees
    if p == E / "experiments/A17" and "batch7_11" in names:
        out.add("batch7_11")  # D itself
    if p == E / "experiments/A17/batch7_10" and "05_训练数据与评估" in names:
        out.add("05_训练数据与评估")
    return out


def main():
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    for child in E.iterdir():
        name = child.name
        if name in (".DS_Store", ".mypy_cache", ".ruff_cache", "experiments"):
            continue
        if name == "models":
            (WORK / name).symlink_to(child, target_is_directory=True)
            continue
        dst = WORK / name
        if child.is_dir():
            shutil.copytree(child, dst, symlinks=True)
        else:
            shutil.copy2(child, dst)
    shutil.copytree(E / "experiments", WORK / "experiments", symlinks=True, ignore=ignore_experiments)

    # read-only external dataset dependency for node test 09 (E/work/../05...)
    link = D / "05_训练数据与评估"
    target = E.parent / "05_训练数据与评估"
    if link.is_symlink() or link.exists():
        if link.is_symlink() or link.is_file(): link.unlink()
        else: shutil.rmtree(link)
    link.symlink_to(target, target_is_directory=True)

    # preflight: all scratch output targets exist as real files in D (not symlinks).
    targets = {
        "node_repair1_scratch": WORK / "experiments/A17/repair1/test_scratch",
        "node_round2_scratch": WORK / "experiments/A17/round2/test_scratch",
        "node_round3_scratch": WORK / "experiments/A17/round3/test_scratch",
        "pytest_7a": WORK / "experiments/A17/repair1/test_scratch/pytest_7a",
        "pytest_7b": WORK / "experiments/A17/repair1/test_scratch/pytest_7b",
        "pytest_7c": WORK / "experiments/A17/repair1/test_scratch/pytest_7c",
        "pytest_round2": WORK / "experiments/A17/round2/test_scratch/pytest_round2",
        "pytest_round3": WORK / "experiments/A17/round3/test_scratch/pytest_round3",
        "node_node02": WORK / "experiments/A17/repair1/test_scratch/node_02_parity",
        "node_06_7b": WORK / "experiments/A17/repair1/test_scratch/node_06_7b",
        "node_08_7c": WORK / "experiments/A17/repair1/test_scratch/node_08_7c",
        "node_10_round2": WORK / "experiments/A17/round2/test_scratch/node_10_round2",
        "node_11_round3": WORK / "experiments/A17/round3/test_scratch/node_11_round3",
    }
    audit = {"work": str(WORK), "all_targets_in_D": True, "targets": {}}
    for k, p in targets.items():
        p.mkdir(parents=True, exist_ok=True)
        rp = Path(os.path.realpath(p))
        ok = str(rp).startswith(str(D) + os.sep)
        audit["targets"][k] = {"path": str(p), "realpath": str(rp), "in_D": ok, "is_symlink": p.is_symlink()}
        audit["all_targets_in_D"] = audit["all_targets_in_D"] and ok and not p.is_symlink()
    # entire work must not contain any symlink to E scratch
    bad_links = []
    for p in WORK.rglob("*"):
        if p.is_symlink():
            tgt = str(p.resolve())
            if "/experiments/A17/repair1/test_scratch" in tgt or "/experiments/A17/round2/test_scratch" in tgt or "/experiments/A17/round3/test_scratch" in tgt:
                bad_links.append(str(p))
    audit["bad_scratch_links"] = bad_links
    audit["all_targets_in_D"] = audit["all_targets_in_D"] and not bad_links
    (D / "after/isolation_preflight.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"work": str(WORK), "all_targets_in_D": audit["all_targets_in_D"], "bad_links": bad_links}))
    if not audit["all_targets_in_D"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
