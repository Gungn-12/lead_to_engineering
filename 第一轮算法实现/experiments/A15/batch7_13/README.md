# A15 batch7_13 · 配对生产端与完整回执快照验证

## 结论摘要

本目录是任务 `reports/parallel13/a15.md` 的 A15 第 7 批定向验证交付，输出目录 D 为
`experiments/A15/batch7_13/`。**只做验证，不改源码、配置、正式测试、公共契约、台账或复核材料。**

- **状态：`completed_with_findings`**（验证已完成；有 1 个低严重度 A15 diagnostics 缺陷未修、
  1 个已知 GAP-02 上下文阻断）。
- **probe 分项：42 个检查 = 38 passed / 4 failed / 1 blocked / 5 uncovered**。
  4 个 failed 是同一根因 **A15-B7-13-F01**（修订后 `requires_replay` note 在无操作上粘滞）。
- **7 个 case、92 个逐步状态**，真实调用 A15-B6-R1 `CoordinationLedger` 与
  **A09-B7-R5 `RepetitionLedger`**（均内存、合成向量）。
- **指定 A15 三文件：19 passed / 0 failed / 0 skipped（0.20s）**；额外 A09
  `test_pairing_revision.py` 定向：**40 passed / 0 failed / 0 skipped（0.29s）**。
  **未跑全库/正式 A18/D2/冻结/takeover/A19**，符合任务限定。
- 核心成功路径：A09 先同步 rev2 叶，再用 A15 `snapshot().finalized_receipts` 完整
  `replan_pairing_receipts`，从旧 `L1@1+R1@1` 原子切到新 `L1@2+R2@1`；`rep-R1` 不参与新组；
  旧组进入 `superseded_bilateral_groups`；重放及逆序快照不改变计数/通知；旧快照被陈旧守卫
  拒绝，不复活旧关系。A09 最终 `completed_roundtrip=3 / event_units=2 / bilateral_groups=1`。
- 旧叶上直接默认追加 `new_receipts` **不能**更新配对：rejected `member_revision_mismatch`，
  旧组仍活跃、units=2；但 `accepted_evidence_ids` 非空，随后同步 rev2 叶可触发 A09 自动
  重算收敛。消费顺序见 `caller_sequence.md`。

## 证据等级、输入与范围

**合成 + 真实代码离线调用**：R/history_probe 的同一合成上下文/向量，非实测设备、非真实
视频/校准、非在线因果、非端到端。输入文件：

- `session_id=sess-a15-integration`、`set_id=set-a15-integration`、
  `clock_group_id=clock-a15-integration`、`t3_wait_ms=500.0`；
- 左右上臂上下文是测试包装的合成独立标定/参考：`calibration_id=cal-{left,right}-upper-arm`、
  `calibration_version=synthetic-v1`、`reference_id=ref-{left,right}-upper-arm`；
  不是 A04/binding 生产适配（GAP-02）。
- `R1=[1000,2200)`、`R2=[3000,4200)`、`L1 v1=[1020,2220)`；A15 依次
  `r1,r2,l1`，`watermark=5000 ms`，随后 `L1 v2=[3020,4220)`，消息 `l1-rev2`、`seq=10`。
- 与旧 history probe 的差异：上述向量/消息/水位完全相同；A09 base 也按旧寻法先建 L1+R1
  再建 R2；新建的只有本轮场景账套及显式 `revision` 字段=1（是 A09 默认值，语义相同）与
  `replan/replace_existing` 等验证步骤。没有改旧探针/期望文件。

已读取的只读材料：`reports/codex_review/batch7_13/A00集成复核验收.md`、
`reports/codex_review/batch7_13/history_probe.{py,json}`、
`experiments/A00/batch7_12/historical_failures.json`、旧 A15 任务书、A15 交接报告末节、
A15 `state.py/pairing.py/models.py` 与指定三测试、A09 配对修订测试/当前 ledger 实现和文档相关节、
`experiments/A15/reproduce_a09_integration.py`。所有只读输入的前后 SHA-256 在
`input_sha256_before.json` / `input_sha256_after.json`；两者相等。未读取并行会话半成品输出，
未调用其他 Agent，未联网/安装/登录/读写凭证/操作虚拟机。

## 最重要的判定

### 1. GAP-01 的正确闭环路径已验证

`leaf_then_snapshot` / `pairing_trace.json`：

1. A15 在 watermark=5000 的完整 finalized 收据：
   paired `rep-L1@1+rep-R1@1`（id `ev-a15-bil-72d584...`, version
   `A15-B6-R1:3454530f...`）和 unpaired `rep-R2`（id `...a4b3168c...`）。A09 初始写入后
   `completed_roundtrip=3,event_units=2,bilateral_groups=1`，old group
   `bil-bg-a15-72d584...`。
2. A15 收 rev2 → `revision_updated`；新 finalized 为 paired `rep-L1@2+rep-R2@1`
   （id `ev-a15-bil-6f9e99...`, version `A15-B6-R1:8ef0558...`）+ unpaired `rep-R1`
   （id `...23e3aea...`）；新 `new_receipt_ids` 与 `snapshot().finalized_receipts` 全量一致。
3. A09 先 `ingest_candidates(main=[L1 rev2, 3020..4220])`：旧组
   `superseded_bilateral_groups` revision2/status=superseded；**counts 暂为 units=3/groups=0**，
   三叶仍 countable。
4. A09 `replan_pairing_receipts(list(A15.snapshot().finalized_receipts))`（等价
   `ingest_pairing_receipts(..., replace_existing=True)`）：**changed=True；units=2；
   completed_roundtrip=3；groups=1；成员 id 与 revision 为 `rep-L1@2,rep-R2@1`；
   group.pairing_version=A15 finalized version；R1 仅 unpaired，不活跃于组**。
   旧组保留在 superseded 历史；旧 paired和旧 unpaired receipt id 进入
   `superseded_pairing_receipt_ids`；一条 `pairing_replan` notice，affected=`rep-L1,rep-R2`、
   earliest=3000 ms。

### 2. legacy_append 和重复/陈旧场景的真实结果

- `legacy_append`：A09 仍是 rev1 叶时默认 `ingest_pairing_receipts(revised.new_receipts)`：
  `changed=False`、**paired rev2 被拒 `member_revision_mismatch`**（不是旧错误
  `member_already_grouped`）、旧组 L1@1+R1@1 与 units=2 保持；`accepted_evidence_ids` 却含
  新两张证据。不能把 `changed=False` 当未收到证据，也不能把此步当作配对成功。
- `duplicate`：同一完整快照重放（原序/逆序）`changed=False`，A09 active/retired/counts/
  notices 可观察状态不变；A15 同 message_id 重放 `duplicate_message`、同内容换新消息号
  `duplicate_event`、均 `changed=False`, `new_receipt_ids=[]`, snapshot 相同；重复读 snapshot
  `to_dict` 相同；同水位重放 `changed=False` 无新 receipt；水位 5100 无新成熟时无新 receipt。
- `stale`：新组生效后送旧完整快照（`replan` 与 `replace_existing=True`）均原子拒绝、
  `changed=False`、`notes=stale_pairing_snapshot_rejected:stale_pairing_snapshot_version`，
  状态/组/计数不变；默认追加旧截图也不复活旧组；A15 晚到旧 rev1 为
  `stale_revision, changed=False, out_of_order=True`、没有新 receipt，叶仍 L1@2/version V2。

### 3. 本轮发现（未修；本轮只能验证并报告）

**A15-B7-13-F01（低严重度，A15 production diagnostics）**：在一次改变匹配成员的 T4 revision
之后，后续重复/旧修订/重复水位等**无操作** update 的 `notes` 仍包含
`requires_replay: prior matched receipt membership changed`（虽然 `changed=False`、
`new_receipt_ids=[]`、snapshot 未变）。根因线索：`_emitted_matches` 累积了旧和新匹配，
从未清理旧成员，之后每次 `_update` 比较都再次追加该 note。最小输入就是本目录共同向量
（先 rev2，再重放同一消息 `/` 同内容新消息号 `/` 旧 rev1晚到 `/` 同水位5000）。
分项 expected=`contains_requires_replay:false`、actual=true 的精确首差在
`pairing_trace.json` 的 4 个 `B7-13-F01-*` checks；实际 notes 在对应步骤的
`accepted.a15.notes`。影响是误导消费端以为每次 no-op 都要重放；**不影响**
`receipt_ids/pairing_version/counts`。未修改源码，建议下一授权实现批由 A15 决定是否修。

**观察，不是计数失败**：

- **OBS-01 全局版本 churn**：A15 `pairing_version` 按整个 finalized 快照计算。watermark 2720
  时只有 L1@1+R1@1（version `...09ec...`, receipt `...1f6035...`）；4700 时无关 R2 也成熟，
  同成员对的 version 变回 `...3454...`、receipt 变 `...72d584...`，并多一张 R2 unpaired。
  若每级都 replan，A09 在 4700 将旧2720组 supersede(revision2) 再建同成员新组，但
  `completed_roundtrip=3,event_units=2,active_groups=1` 稳定，没有重复计次。
  消费方不能假设同成员 group id/pairing_version 跨成熟阶段不变；需核对成员 id+revision 和 A09
  计数，接受可能多一条 `pairing_replan` notice；或等全部成熟后只提交一次。
- **OBS-02 draft≠finalized**：未设 watermark 时 `snapshot.pairing.matches` 已有候选，但
  `finalized_pairing=None`、receipts=[]；2700/2720 的 draft 与 finalized version 不同。
  只可消费 `finalized_pairing/finalized_receipts`；不要用 `snapshot.pairing.receipts` 或 draft
  version；`finalized_receipts` 为空不等于可发空快照撤配，需确认 `finalized_pairing is not None`。
- **OBS-03 顺序/`changed` 语义**：先旧叶默认追加被拒但新证据已存，随后同步rev2叶可使A09自动
  重算收敛到新组（未调 replan）；此后 full replan 返回 changed=False、无新notice，但
  `superseded_pairing_receipt_ids` 会从空补成旧两张。`changed=False` 不能理解为所有可观察
  字段逐字节相同。正常路径应坚持先叶后 full snapshot replan，不依赖偶然自动收敛。

### 4. GAP-02 仍 blocked；uncovered

- **GAP-02 blocked（1项）**：本轮上下文是测试包装的 `body_site/calibration_id/
  calibration_version/reference_id/clock_group_id` 合成字段；A09 `to_dict()` 本身仍没有，
  也没有生产 binding/校准适配器。建议 A00/A04/A09/A15；不能默认填或把两份记录共享标定。
- uncovered 5 类：真实设备/视频、A00 runtime 在线、GAP-02 生产 adapter、A09/A15 真实持久存储、
  A18正式验收/D2/冻结/takeover/A19；未运行。
- 历史 `experiments/A15/unresolved_interface_gap.json` 是 B6 时同一旧追加复现；对 B7-R5 的
  新 replan 路径已过时，不应据它宣布 GAP-01 仍 open；本目录 `pairing_trace.json` 的
  `legacy_append` 仍复现 old-leaf 追加被拒，但正确的 `leaf_then_snapshot` 已成功。

## 复现命令、环境与实际退出码

从 E 执行；环境：macOS、`/opt/anaconda3/bin/python3` **3.13.9**、pytest **8.4.2**、
jsonschema（A01 校验未在本轮重点）已有；所有命令 `TMPDIR` 设为本目录 `tmp` 的绝对路径、
`PYTHONDONTWRITEBYTECODE=1`、`python -B`、pytest `-p no:cacheprovider -q`。未新增依赖/安装。

```bash
cd /Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现
TMPDIR="$PWD/experiments/A15/batch7_13/tmp" \
PYTHONDONTWRITEBYTECODE=1 \
/opt/anaconda3/bin/python3 -B experiments/A15/batch7_13/run_validation.py \
  > experiments/A15/batch7_13/logs/run_validation.stdout.txt \
  2> experiments/A15/batch7_13/logs/run_validation.stderr.txt
# 实际 runner exit 0（验证完成，不表示全断言通过）；精确 machine records:
# experiments/A15/batch7_13/command_records.json
```

runner 内实际启动的命令（完整 argv/cwd/exit/stdout/stderr/sha 见 `command_records.json`）：

| id | 实际结果 | 退出码 |
|---|---|---:|
| `pytest_a15_required_three_files` | **19 passed in 0.20s**, 0 failed/0 skipped | 0 |
| `pytest_a09_pairing_revision_targeted` | **40 passed in 0.29s**, 0 failed/0 skipped（不是全库/A09整套） | 0 |
| `a15_batch7_13_probe` | 42 checks = 38 pass / 4 fail（同一 F01）；7 cases / 92 steps | **2**（预期保留失败） |
| `verify_artifact_structure` | artifact integrity **22/22**; only structure, not scientific pass | 0 |

`run_validation.py` 对每个命令保存 `stdout_path/stderr_path`（`logs/*.stdout.txt`,
`logs/*.stderr.txt`）、JUnit（规定三文件 `logs/pytest_a15_required.xml`、A09
`logs/pytest_a09_pairing_revision.xml`）、真实采样起止时间、workdir、环境 override、输出摘要。
runner exit0 只表示取证完成；probe exit2 是刻意保留的失败断言，**不能把 probe 写成全过**。
`readonly_inputs_unchanged=true`；全输入前后 SHA256 相等。`artifact_checks.json` 22/22 仅说明
产物结构/计数/必要案例/回溯一致与测试计数无误，不是功能全通过或 A18 独立验收。

单元测试首轮/最终保留历史：`probe_pairing_production.py` 首轮 36/6 有 2 个是我方断言字段
类型误写（`notes_contains`期望字符串实际bool；`old_group_superseded`期望ID实际bool），
更正期望类型后 38/4（仅 F01），未改产品/断言方向或删除测试；`verify_evidence.py` 首轮
expected测试条数误从 A09整套文档取134，该文件实测40通过，更正为40后22/22。
首轮/二轮 raw 日志和 trace 保存在 `logs/probe_iter1*`、`logs/probe_iter2*`、
`logs/verify_iter1*`、`logs/run_validation_iter1*`；详见 `validation_iteration_history.json`。

## 文件索引

| 路径（本目录） | 内容 |
|---|---|
| `pairing_trace.json` | **主证据**：7 case ×92 step 每行有要求的 case, step, leaf_ids_revisions, matches, pairing_version, receipt_ids, accepted, rejected_reasons, active_groups, retired_groups, counts, notices, source；另有 finalized_matches/version, pending, notes, new_groups/new_notices, null_reasons 等；顶层有 receipt_catalog 完整回执、42项 checks expected/actual/first_difference、observations、findings、blocked、uncovered |
| `probe_pairing_production.py` | 复跑上述 trace 的脚本；新初始化每 case，同 case 同账本 |
| `run_validation.py` / `command_records.json` | 运行指定测试/探针/完整性校验，完整命令时间/退出码/stdout/stderr SHA；runner 实际 stdout/stderr 在 `logs/run_validation.*` |
| `input_sha256_before.json` / `input_sha256_after.json` | 36 个只读输入前后64位哈希，逐项一致 |
| `verify_evidence.py` / `artifact_checks.json` | 22项产物结构/步骤字段/null原因/失败集合/Junit计数验证；不是功能验收 |
| `result_for_codex.json` | role/batch/status/passed/failed/blocked/uncovered/evidence/next_owner/commands 机读交付；状态 `completed_with_findings` |
| `caller_sequence.md` | 消费前置、同步有效叶→full snapshot replan顺序、失败恢复/上下文缺口、已验证 vs 建议、A09计数归属 |
| `validation_iteration_history.json` | 首轮/二轮 probe 与 verify 的首差、误期望修正、最终结果；未删改原日志 |
| `logs/` | 真实 pytest stdout/stderr/JUnit（19与40）、probe stdout/stderr、verify stdout/stderr、迭代历史；无占位或回填 |
| `file_manifest.sha256` | 本目录 D（本文件及所有最终证据）的逐文件 SHA-256，排除清单自身与 `tmp/` |

**未修改任何生产源码、配置、测试、旧 evidence、公共契约、任务书或其他角色文件。**
唯一 D 外写入是任务授权的读取后仅追加 `reports/handoff/A15_交接报告.md` 末节；本目录生成物之外
不写结果。临时文件全部在 `experiments/A15/batch7_13/tmp/`，清单排除 tmp。

只读检查发现 `smartmuscle/coordination/__pycache__/` 和 `experiments/A15/__pycache__/` 的
mtime 为 **09:12:24**，早于本轮首次 `glob/read` 的 09:16 及本轮任何 Python 调用；不是本轮写入，
按只读边界未删除、未修改。本轮所有 Python 调用用 `-B`/`PYTHONDONTWRITEBYTECODE=1`、pytest
`-p no:cacheprovider`，`TMPDIR` 仅指向 D/tmp；D 内 manifest 无 tmp。
