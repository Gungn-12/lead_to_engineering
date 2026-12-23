# A16 · batch7_13 · 版本、配置与准备向量差异（只读证据核验）

角色：A16。工作根：`/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`。
来源（只读）：`reports/codex_review/batch7_13/A00集成复核验收.md`、`anchor.log`、
`audit.json`、`experiments/A00/batch7_12/historical_failures.json`、本轮任务
`reports/parallel13/a16.md` 及清单内相关输入。未改源码、配置、测试、旧实验、
公共契约、任务书、其他角色或正式验收基线。所有输出在 D 内；`TMPDIR=D/tmp`。

## 结论（A16 侧事实）

- **H-1**：本轮独立调 `anchor_summaries()` 并自己递归 diff，准备向量 anchor
  相对旧 expected 恰好 4 个叶差：`round2_versions.algorithm/config/module` 三项
  （A16-B6-R2 → A16-B7FIX-R5 / A16-CFG-B6-R2 → A16-CFG-B7FIX-R5）及
  `source_round2_evidence_sha256`（8c98… → 00f5…）。没有其他 anchor leaf 差。
  证据 `anchor_recheck.json`。
- **H-4/H-5/H-7**：7C-01 的 6 个引用阈值（min evidence quality 0.6、
  cooldown 8000ms、cooldown min rep gap 1、trunk lean 15°、arm forward 25°、
  fast lowering ratio 0.8）全部相等；A16 算法版本、配置版本、配置摘要三项不等；
  `qualified_takeover_paths` 两边都空。7C summary 的 A18 记录为 total11 pass7
  fail1 blocked1 not_run2（这是 A18 观察，不是 A16 formal rerun）。证据
  `seven_c01_recheck.json`、`historical_fact_basis.json`。
- **H-8**：对 batch8 baseline digest 的 21 个 path+sha256 引用逐个重算：
  **20 匹配、1 不符、0 缺失**；唯一不符为 `configs/A16/coaching.v1.json`
  （旧 a01aa… → 现 128214…）。证据 `baseline_refs_recheck.json`。
- **版本矩阵**：旧 `A16-B6-R2` / `A16-CFG-B6-R2` / 旧 config sha a01aa… /
  旧 round2 evidence sha 8c98…；现 `A16-B7FIX-R5` /
  `A16-CFG-B7FIX-R5` / config sha 128214… / round2 evidence sha 00f5…；
  contract 仍 1.0.0。旧完整 config 与旧 round2 evidence 原文件不在当前 worktree，
  只能确认记录的版本/摘要和 7C 六个阈值；**没有用当前配置回填旧配置**，也不从
  六阈值相等推导所有行为等价。B7 的行为变化已有分轮定向证据（`version_matrix.json`
  的 `behaviour_change_evidence`）。
- **独立阈值探针**：磁盘当前配置的六阈值与 7C expected / A17 7c.config 全等；
  在内存副本把 `feedback_min_evidence_quality` 由 0.6 改为 0.61，能检测出
  `feedback_min_evidence_quality` 差异；磁盘 config sha256 前后不变。
  证据 `threshold_probe.json`。

## 实际运行（从 E；`/opt/anaconda3/bin/python3 -B`；`PYTHONDONTWRITEBYTECODE=1`，TMPDIR=D/tmp）

主要入口（全部退出码、stdout/stderr、起止时间见 `commands.json` 及 `commands/`）：

```bash
export TMPDIR="$PWD/experiments/A16/batch7_13/tmp" PYTHONDONTWRITEBYTECODE=1
/opt/anaconda3/bin/python3 -B experiments/A16/batch7_13/recompute_anchor_and_7c.py
/opt/anaconda3/bin/python3 -B experiments/A16/batch7_13/check_baseline_refs.py
/opt/anaconda3/bin/python3 -B experiments/A16/batch7_13/threshold_probe.py
/opt/anaconda3/bin/python3 -B experiments/A16/batch7_13/build_version_matrix.py
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q tests/unit/A16/test_a16_config_conditions.py
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q tests/unit/A16/test_a16_feedback.py tests/unit/A16/test_a16_reference.py tests/unit/A16/test_a16_reference_ledger.py tests/unit/A16/test_a16_ledger_flow.py
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q tests/unit/A16/test_a16_batch7_06_review_repair.py tests/unit/A16/test_a16_batch7_04_review_repair.py tests/unit/A16/test_a16_batch7_03_review_repair.py tests/unit/A16/test_a16_batch7_02_review_repair.py tests/unit/A16/test_a16_batch7_review_hardening.py tests/unit/A16/test_a16_round2_integration.py
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q tests/unit/A16/ --junitxml=experiments/A16/batch7_13/pytest_junit.xml
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q tests/unit/A14/ tests/unit/A13/ tests/unit/A15/
# 也可一次编排：/opt/anaconda3/bin/python3 -B experiments/A16/batch7_13/run_validation.py
```

实测计数（详见 `test_summary.json`；分组与全套重叠，不能相加）：
config `10 passed`；feedback/reference/ledger `58 passed`；B7 修复相关
`82 passed`；**A16 全套 190 passed / 0 failed / 0 skipped**（0.58s，JUnit
tests=190）；上游 A14/A13/A15 相关回归 **207 passed**。全部命令 exit 0（10 条）。

- 副作用审阅：先 grep A16 tests 的写文件调用（无命中），pytest 用
  `-p no:cacheprovider`，Python `-B` + `PYTHONDONTWRITEBYTECODE=1`，TMPDIR 指到 D/tmp。
  源文件未改；`source_snapshot.sha256` 的 17 个输入在全部命令后
  `shasum -a 256 -c` 仍全 OK（`commands/10_source_snapshot_after_check.stdout`）。
- 仅新增 D 证据与 `reports/handoff/A16_交接报告.md` 末尾一节；历史证据未改。
  未跑全库、A18 正式验收、A00 基线改写、D2、冻结、生产接管、A19、真机、联网/安装或其它 Agent。

## 文件说明

- `version_matrix.json`：旧/新版本、config/round2 evidence 摘要、来源、限制、
  六阈值对比、B7 行为改变证据、保留历史/建议新基线字段。
- `anchor_recheck.json`、`seven_c01_recheck.json`、`baseline_refs_recheck.json`：
  独立复算及逐项预期/实际/首差。
- `threshold_probe.json`：阈值相等与内存注入差异负对照。
- `historical_fact_basis.json`：H-1/H-4..H-8 的 A16 事实依据（A18 观察已标明为继承）。
- `test_summary.json` / `pytest_junit.xml`：测试结果与 JUnit。
- `commands.json`、`commands/`：精确命令、cwd、时间、退出码、原始 stdout/stderr。
- `commands/..stdout/stderr`：原输出；`source_snapshot.sha256`、`coaching_tree.sha256`：
  输入与 `smartmuscle/coaching` 源树的 SHA-256。
- `recompute_anchor_and_7c.py`、`check_baseline_refs.py`、`threshold_probe.py`、
  `build_version_matrix.py`、`run_validation.py`：可复跑的只读脚本。
- `result_for_codex.json`：机器可读汇总（role/batch/status/passed/failed/blocked/
  uncovered/evidence/next_owner/commands 等）。

## 未覆盖与下一步

旧 B6-R2 完整 config 与 round2 证据字节当前不可得；只能确认记录的摘要、版本标签、
anchor 四个叶差和 7C 六个阈值。不能全字段逐项比较，不能据六阈值相等声称所有行为
等价。未运行 A18 正式验收/全库/刷新基线；新版本化 anchor 与 7C/batch8 基线应由
A00/A18 复核后另建，旧预期与历史失败保留。无生产、A19 或真机结论。
