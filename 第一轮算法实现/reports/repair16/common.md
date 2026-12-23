# SmartMuscle 第七批 · repair16 跨水位配对快照顺序

仅本轮，工程根 E 为 /Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现。以下相对 E。本角色 D = experiments/本角色大写编号/batch7_16。A00 牵头，A15 产生配对建议，A09 独占关系与计数。共享工作区，仅 Codex 向三个已有会话分发与验收。先核实已有进展再续做，禁止调用、发送给其他代理或覆盖并行改动。任务书优先于历史背景。

先读 reports/codex_review/batch7_16/A09补修独立验收.md、reports/codex_review/batch7_14/pair.py 中 delayed、experiments/A15/batch7_13/caller_sequence.md、本人交接末节及 00_任务管理/DeepSeek任务书/本人编号*.md 的职责段，核对实际代码与相关旧测试。遵循 A00 在 experiments/A00/batch7_16/contract.md 发布的本轮集成约定。禁止改动 contracts/v1、旧探针、旧测试预期及既有配置、阈值、黄金、模型、旧证据、Codex 材料与任务书。不改变业务归属、公共契约或生产开关。仅允许向后兼容的本地 Python 扩展。禁止 Git 写入、联网、安装、登录、读取凭证、外发、虚拟机、真机、原 App 操作及全库 pytest。不启动 D2、A18 正式复验、冻结、生产接管或 A19。GAP-02 使用明确标注的合成上下文，不宣称关闭。

## 共同验收

修前从 E 运行 /opt/anaconda3/bin/python3 -B reports/codex_review/batch7_14/pair.py 保存现场结果。已知 2700 ms 时仅 R1 成熟，5000 ms 时 L1/R1 成组，R2 单独，units=2。完整提交 5000 后迟到的 2700（成员修订仍一致）未见版误撤组变 3，已见版保持 2。两入口 replan_pairing_receipts 及 ingest_pairing_receipts(..., replace_existing=True) 都要修好。原 pair.py 的 watermark 向量全部保持 2→2，不能只修新入口或避开旧探针。拒绝有明确原因，changed=False，accepted_evidence_ids 为空，组、叶、证据、历史、退休、通知、计数及顺序状态均不变。禁止特判 ID、时间、根据哈希大小或靠已见历史猜顺序。覆盖不同时间、改名、顺序反转、重复、同水位合法修订、重置后低水位及旧代迟到、切组/场、未结算与真正撤配、混合或缺损输入。先同步叶再交完整快照。保留默认增量、显式 [] 撤配、合法单侧未配对、恢复及幂等、修订和矛盾拒绝、A15 重放提醒静默语义。明确裸旧输入可保证的范围，不虚构缺失的顺序信息。
实跑 reports/codex_review/batch7_15/verify.py（不加 --saved），19/19 是旧回归，watermark_observation_only 须另外判定。保留历史 8 失败，不碰旧断言。A09、A15 可用本地严格契约夹具独立工作，另一端未完成时说明所测版本、交 A00 收口；不要等待对方完成才交付。

## 证据与权限

先建 D/tmp，TMPDIR 为其绝对路径，PYTHONDONTWRITEBYTECODE=1，/opt/anaconda3/bin/python3 -B，pytest 用 -m pytest -p no:cacheprovider -q --tb=short。从 E 运行，先审阅副作用。只运行本角色安全定向测试和只读探针，可能写旧文件的命令禁用或只在 D 内无回写链接的临时副本运行。不执行旧 run.sh 或 mirror.py。所有新增输出和临时文件限 E。除本人任务明确路径，仅能写 D 和追加 reports/handoff/本人编号_交接报告.md。先保存起始时间、本角色相关源码和旧测试摘要、修前反例，新增回归，最小实现，修后验证。阶段性落盘，保存命令/cwd、退出码、stdout、stderr、前后摘要、改动与缺口，D/README.md 和 result_for_codex.json（role、batch、status、passed、failed、blocked、uncovered、evidence、commands、next_owner）。明确个人结果与联合实测差异。最后追加交接，再生成 D/file_manifest.sha256，路径相对 E，含本人改动和证据，排除本清单和 tmp，实核一致。不得收录其他角色在变文件。中文如实报告后停止。
