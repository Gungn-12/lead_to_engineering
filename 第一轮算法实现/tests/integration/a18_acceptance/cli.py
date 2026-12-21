"""A18 独立验收 CLI。

从 E 执行::

    PYTHONDONTWRITEBYTECODE=1 python3 -B -m tests.integration.a18_acceptance \
        --scope contracts baseline --out reports/acceptance/A18_batch2_round1
    PYTHONDONTWRITEBYTECODE=1 python3 -B -m tests.integration.a18_acceptance --scope all

退出码：0 = 已选 scope 无 fail/blocked（not_run 会明确列出，不算通过）；
1 = 至少一项 fail 或 blocked；2 = 用法错误或验收输入缺失。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .common import ACCEPTANCE_VERSION, SCOPE_ORDER, AcceptanceInputError
from .runner import run_acceptance, write_outputs


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -B -m tests.integration.a18_acceptance",
        description="A18 SmartMuscle independent acceptance (contracts/baseline/causal/integration/parity/support)",
    )
    parser.add_argument(
        "--scope",
        nargs="+",
        action="extend",
        metavar="NAME",
        default=None,
        help="一个或多个 scope：contracts baseline causal integration parity support，或 all（默认 all）",
    )
    parser.add_argument("--root", default=None, help="工程根 E（默认由本文件位置推导）")
    parser.add_argument("--data-root", default=None, help="D: 五动作成品数据与评估（默认 E 的上级）")
    parser.add_argument("--research-root", default=None, help="R: 算法研究与复算（默认 E 的上级）")
    parser.add_argument("--out", default=None, metavar="DIR", help="把 result.json / summary.md / defects.json 写到此目录")
    parser.add_argument("--json", action="store_true", help="在 stdout 追加完整 JSON 结果")
    parser.add_argument("--list-scopes", action="store_true", help="打印六个 scope 后退出")
    parser.add_argument("--version", action="version", version=ACCEPTANCE_VERSION)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.list_scopes:
        print("\n".join(SCOPE_ORDER))
        return 0
    try:
        result = run_acceptance(
            args.root,
            args.scope,
            data_root=args.data_root,
            research_root=args.research_root,
        )
        written: list[Path] = []
        if args.out:
            written = write_outputs(result, args.out)
    except AcceptanceInputError as exc:
        print(f"A18 acceptance input error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"A18 acceptance input missing: {exc}", file=sys.stderr)
        return 2

    print(f"A18 independent acceptance {result['acceptance_version']} · rule {result['rule_version']}")
    for scope in result["selected_scopes"]:
        sr = result["scopes"][scope]
        c = sr["summary"]
        print(
            f"  {scope:12s} {sr['status_zh']} ({sr['status']}): total={c['total']} pass={c['pass']} "
            f"fail={c['fail']} blocked={c['blocked']} not_run={c['not_run']} na={c['not_applicable']}"
        )
    t = result["totals"]
    print(
        f"  TOTAL checks={t['checks']} pass={t['pass']} fail={t['fail']} blocked={t['blocked']} "
        f"not_run={t['not_run']} not_applicable={t['not_applicable']} defects={result['defect_count']} "
        f"exit_code={result['exit_code']}"
    )
    for scope in result["selected_scopes"]:
        sr = result["scopes"][scope]
        if sr["status"] == "not_run":
            print(f"  not_run[{scope}]: " + "；".join(sr.get("missing_upstream") or [])[:600])
    if args.out:
        for path in written:
            print(f"  wrote {path}")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["exit_code"])


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
