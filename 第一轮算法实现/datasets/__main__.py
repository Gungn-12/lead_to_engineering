"""A03 数据集命令行：生成 manifest / LOSO 折清单（只写指定输出文件）。

示例::

    python3 -B -m datasets manifest --root <D> --out experiments/A03/batch2/manifest_v1.json
    python3 -B -m datasets splits   --root <D> --out experiments/A03/batch2/loso_splits_v1.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .manifest import build_manifest, write_manifest
from .splits import loso_splits, write_splits
from .labels import label_summary
from .isolation import build_inference_manifest


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python3 -m datasets", description="A03 dataset manifest and LOSO folds")
    sub = p.add_subparsers(dest="command", required=True)
    for name, help_text in (("manifest", "build labeled manifest"), ("splits", "build LOSO split manifest")):
        sp = sub.add_parser(name, help=help_text)
        sp.add_argument("--root", required=False, default=None, help="dataset root D or E")
        sp.add_argument("--out", required=False, default=None)
    a = sub.add_parser("summary", help="manifest/LOSO/label summary (no file write)")
    a.add_argument("--root", default=None)
    args = p.parse_args(argv)

    manifest = build_manifest(args.root)
    if args.command == "manifest":
        data = manifest.to_dict()
        if args.out:
            write_manifest(manifest, args.out)
            print(json.dumps({"written": str(Path(args.out)), "manifest_digest": manifest.manifest_digest, "session_count": len(manifest)}, ensure_ascii=False))
        else:
            print(manifest.summary_json())
    elif args.command == "splits":
        sp = loso_splits(manifest)
        if args.out:
            write_splits(sp, args.out)
            print(json.dumps({"written": str(Path(args.out)), "fold_count": sp.fold_count, "session_count": sp.session_count}, ensure_ascii=False))
        else:
            print(sp.to_json())
    elif args.command == "summary":
        out = {
            "manifest_digest": manifest.manifest_digest,
            "summary": dict(manifest.summary),
            "labels": label_summary(manifest),
            "inference_manifest_digest": build_inference_manifest(manifest)["descriptor_digest"],
            "inference_input_count": len(build_inference_manifest(manifest)["inputs"]),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
