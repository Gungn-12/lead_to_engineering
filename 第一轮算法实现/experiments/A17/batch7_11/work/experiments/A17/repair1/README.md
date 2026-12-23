# A17 第七批返修第一轮 · 证据目录（A17-B7C-REPAIR1）

对应 `reports/codex_review/batch7_01/第七批独立核验.md` S1–S4 与 probes.mjs。
**只做 A17 第一轮；未执行 A17 第二轮；生产 takeover 仍关闭。**

## 目录

| 路径 | 内容 |
|---|---|
| `before/probes_node_before.json` | 修改前复现；与复核 `probes_node.json` 逐字节相同 |
| `before/source_hashes_before.json` | 修复前源文件/复核 probes SHA-256 |
| `before/file_manifest_7c_before.sha256` | 旧 7C 137 项清单备份（原清单保留于 `../7c/`） |
| `after/probes_node_after.json` | 修复后同 probe 重跑（S1–S4 全部关闭） |
| `after/7a/*` | 7A parity 86/86、real threshold 9/9、first-divergence demo |
| `after/7b/*` | 7B parity 29/29、local injection 18/18（LOCAL ONLY） |
| `after/7c/*` | 7C prompt parity 23/23、mode 30/30（testOnly 夹具） |
| `after/node_test_repair1.log` | Node 74 tests / 74 pass（含 09 回归 9 条） |
| `after/pytest_repair1.log/.xml` | pytest 22 passed |
| `after/replay100_after.json` | 100 场影子回放，与复核旧 replay100.json 全等 |
| `after/loss_80ms_compare.json` | 80ms 正常 vs 丢包（drop index 100）对照 |
| `after/final_verification_repair1.json` | 全部 exit code / 计数 / before→after / 旧清单比对 |
| `after/w_unchanged_repair1.json` | W 5 文件未变；两个未应用 patch dry-run exit 0 |
| `finalize_repair1.py` | 重跑全部检查并重建清单（输出均写本目录） |
| `loss_80ms_compare.mjs`, `replay100_repair1.mjs` | 80ms 对照 / 百场脚本副本 |
| `file_manifest_repair1.sha256` | 本轮 211 项全量清单 |
| `test_scratch/` | 测试隔离输出（路径由 `A17_EVIDENCE_DIR` 约定） |

## 复现（从 E）

```bash
node reports/codex_review/batch7_01/probes.mjs                # stdout 存 after/probes_node_after.json
node --test deployment/tests/*.test.mjs                        # 74/74
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A17/ -q  # 22 passed
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A17/repair1/finalize_repair1.py
```

CLI 均支持 `A17_EVIDENCE_DIR=<dir>` 输出目录；默认仍指旧位置。测试自身固定写
`repair1/test_scratch/…`，**不覆盖 7A/B/C 旧证据**。

## 修复摘要

- **S1** `RuntimeModeController.#qualifiedPaths` 私有 Set；任何非空 iterable 在非 testOnly
  抛 `A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN`；公开 `qualifiedPaths` 返回冻结副本。
- **S2** takeover 中重复 `requestTakeover` → `A17_TAKEOVER_ALREADY_ACTIVE`，不改 previousMode；
  一次 rollback 回 shadow/closed，两个出口 emitted=false、outlet 调用 0。
- **S3** ShadowSession 构造 + `switchPath` 走 `routePaths` 标定门控/可用性；只选 allowed
  model；`flexPolarity:-1` 实际进 detector；FLEX 路缺 polarity 报错；换路重置 detector。
- **S4** 恢复 continuity 从实收 block t0 起算；clock jump 重建 grid，coverage right 由 200→1200；
  丢失 [100,200) 的 box 为 residual_box、不 closed。

## 实测数字

Node **74/74** · pytest **22** · 7A **86/86** · real threshold **9/9** · 7B **29/29** ·
local **18/18** · 7C **23/23** · mode **30/30** · export **16/16** ·
百场 **100/100**（450000 packets / 360000 boxes / 3165 candidates / 0 writes，与旧全等）·
80ms loss：normal box closed，lost box residual_box，gaps 0→3，boxes 3600→3599，candidates 35 不变，0 writes。

**仍未开放生产 takeover；`qualified_takeover_paths=[]`；无 JS A09/A16 端到端等价出口；
未移植 A09/A11/A16 reference/review/update/A02；未做真机/音频/A18/A19；未执行 A17 第二轮。**
