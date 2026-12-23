# SmartMuscle 新对话交接 · 第七批 A09 单角色补修

请接手 SmartMuscle 第一轮算法实现。你是 Codex 总控和独立验收人，用户使用可读写本地工作区的 DeepSeek Harness 各角色会话完成实现。请用中文工作，直接检查磁盘和实际运行结果，不需要我复述历史。收到本交接后先检查 A09 本轮交付状态，已完成就直接独立验收。若我发了更具体的新要求，按新要求处理。

## 当前任务

- 项目根为 /Users/huangleran/Desktop/lead_to_engineering，唯一产物根 E 为 /Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现。下文路径均相对 E。所有新增文件、报告、脚本、隔离副本、临时文件、日志都放在 E 内。算法总参照在项目根 06_算法研究与复算/SmartMuscle_完整算法模型与高水平文献参照.md，按需只读。总体进度可查 E/00_任务管理/ 下总控、分批进度表、验收清单、全过程操作指南。以最新验收证据校正旧计划，体重秤部分靠后。
- 2026-12-23 12:05 已在宿主机 DeepSeek Harness 的 lead_to_engineering → a09 原会话分发一次，界面显示第 11 轮进行中，已读取 repair15 任务并检查 A15 空回执。只发了 A09。发送原文为 “Read and execute your assigned task now. Use glob */reports/repair15/a09.md”。这是启动记录，交付是否完成要重新检查。不要重复发送、并行另开 A09 或唤起 A15。
- 本轮任务书为 reports/repair15/a09.md，交付目录 D 为 experiments/A09/batch7_15，交接报告为 reports/handoff/A09_交接报告.md 末节。注意 reports/codex_review/batch7_15（下称 R）是补修前的 Codex 验收基线。D 和 R 同号但用途不同，R 的 verify.json 是修前失败结果，永远保留。
- 先读本轮任务书、R/A09与A15补修验收.md、R/verify.py、R/extra.py、D/README.md、D/result_for_codex.json、D/file_manifest.sha256 和交接末节。若 D 缺文件，先检查进度及会话状态。运行中不要打断或提前判失败，可在本次验收中等待交付并复查。若已经中断，说明最后进度和缺件，给出原会话续做建议，不擅自重发。若已有更新批次或验收，先核对最新证据，避免重复工作。
- 用户习惯说“验收”时由 Codex 独立复跑、报告结论和下一步，不代写实现，不自行外发。用户明确要求分发时才操作指定角色的 DeepSeek Harness，沿用现有角色会话，核对项目、选中行、输入框、消息回显和启动状态。无需分发台。遵守工作区 AGENTS.md，涉及宿主与 VM、UI 共享等操作前先按要求读 hlr-vm-guard 并说明执行端、数据流和配置影响。项目本轮不需要 VM、安装、登录或改配置。

## 上轮结论与本轮判据

A15 已通过连续修订、撤配、重置及重复提醒验证。A09 上一轮过期修订问题已修复。上轮专项 15/15，定向 423/423，全库 1641 通过、8 个历史失败。另有扩展检查 16/19 通过。三个失败都是人为构造的 A09 完整替换输入，尚未观察到正常 A15 产生这样的矛盾。第七批尚未整体放行。

1. clear_member_ids 和 clear_member_ids_fresh_id 将旧右回执的 member_ids 清空，但角色表仍指向旧成员，旧批混合与换新 ID 单发都导致撤组，event_units 从 1 变 2。修前 smartmuscle/repetitions/ledger.py 约第 501 行对空列表过早通过。
2. paired_plus_unpaired 在同一快照同时声明某成员已配对、未配对，即便修订一致、计数未变也要整批拒绝。
3. 检查 replan_pairing_receipts 和 ingest_pairing_receipts(..., replace_existing=True)，正反顺序、换侧或改名、新证据 ID、当前修订仍矛盾等变体。拒绝有明确原因，changed=False、无新 accepted_evidence_ids，活动叶、组、证据、计数、退休记录、历史、通知均不变。合法 [] 撤配、无成员 trace、当前合法未配对、恢复、重复快照幂等和默认增量路径要保留。避免按特定 ID 特判或把全部空记录禁掉。

## 独立验收步骤

1. 确认交付稳定，核验 D 清单相对 E 的路径和 SHA-256，检查新增回归、修前失败与修后通过证据、源码范围、旧测试和交接历史。R/reviewed.sha256 是上次 598 个受检文件的参考，逐项解释预期改动，另查新增文件。修前 ledger.py 摘要以 1ba15932 开头，A15 state.py 以 9e88a931 开头。不要执行未核查的交付脚本。
2. 验收新产物放 reports/codex_review/batch7_16，若已占用先查证已有验收与版本。所有历史报告、日志和验收脚本只读。使用 /opt/anaconda3/bin/python3 -B，PYTHONDONTWRITEBYTECODE=1，TMPDIR 指向新验收目录内 tmp，pytest 关闭缓存。以下为从 E 实跑的命令，分别留存 stdout、stderr 和退出码。不要加 --saved。

```sh
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_15/extra.py
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_15/verify.py
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_14/verify.py
```

3. 必须确认 verify.py 实跑退出 0，19/19、failed 为空，含 prior_15 与 A15 两项。核对 extra.py 中 A09 的 16 组共 64 行及每项拒绝前后状态。用独立变体检查修复，查阅测试和实现，防止只满足给定探针。上轮 15 项仍应全通过。
4. 在 E 内新建隔离副本做定向和全库回归，避免测试回写旧实验。可参考 R/mirror.py 和 run.sh 的布局，为新目录适配复制范围并补齐需要的 batch7_15 脚本，核验链接和写入路径。不要原地运行旧 run.sh 或 mirror.py。以下从隔离副本的第一轮算法实现根运行，保存 JUnit XML、日志和退出码到新报告目录。

```sh
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q --tb=short tests/unit/A09 tests/unit/A15 tests/unit/A16 tests/unit/A11/test_a11_batch5_integration.py
/opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider -q --tb=short
```

5. 对照 R/full.xml、R/pytest.log、R/target.xml 逐项比对用例名、失败原因和旧用例状态。新增测试使通过数可上升。历史八项要单列，不能仅凭数量相同判定无回归。结束时复核工作树和证据未被验收污染。输出中文验收报告，给结论、复现证据、测试统计、残余风险、可点击绝对路径和下一步。若有影响本轮目标的缺陷，给最小复现和针对性补修建议，区分既定范围与额外观察。

## 放行边界

本轮通过仅表示 A09 这次补修通过。下一步建议由 A00 牵头与 A09、A15 联合复核跨水位乱序。先送 5000 ms 完整快照，再送此前未见的 2700 ms 成熟子集，成员修订号相同仍可能计数 2→3，已见的旧快照对照为 2→2。该项在 verify.py 中为 watermark_observation_only，本轮单列，后续明确调用顺序、重置和完整快照边界。A15-B6-GAP-02 的标定、参考与 clock_group_id 包装上下文仍需独立跟踪。历史 8 项也未消除。更早的衔接依据见 reports/codex_review/batch7_14/五角色并行核验验收.md。

本轮不启动 D2、正式 A18 复验、冻结、生产接管、真机或 A19。不要把合成输入下的接口通过解释为真实硬件或全链路验收通过。下一步以用户后续指令为准。
