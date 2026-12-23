# A17 第七批返修第二轮 · `A17-B7-ROUND2-R1`

窄范围 JS A09 账本修订 / A11 historical 阶段 / A16 pure-mode 参考复核 / 提示复核 + 三条 A13 视觉候选到 JS 账本。
**不是生产资格；`qualified_takeover_paths=[]`；未改 W、未应用补丁、未执行 A18/A19。**

## 输入与参考

- `round2_inputs.v1.json`：同输入 fixtures（A09 main candidate/rev2/conflict；A11 600×9 imu+FLEX；
  A16 1-query reference context；5 个 official P2/P3 review cases；1 个 prompt case；3 个 A13 visual cases）
- `python_reference_round2.v1.json`：真实本地 A09-B7-R1、A11-B5-R1、A16-B7FIX-R1 结果
- `build_round2_reference.py`：用本地 Python 生成上述参考（不改上游）

## 同输入 Python/JS 对照

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A17/round2/build_round2_reference.py
node deployment/cli/run_round2_parity.mjs     # 33/33, first_divergence=null
```

- `node_round2_result.json`：JS A09 trace / A11 turn+resolution / A16 get/update/review / feedback / visual
- `parity_round2_result.json`：33 checks（A09 6、A11 2、A16 ref/update 2、review 10、prompt 1、visual 12）；
  `comparison_mode="contract-field projection"`；A11 2 项为 `to_dict()` 全量 deep-equal
- 合同投影：A16 get_reference 含 snapshot_id `a16refp-50318913741d35a6d57e`、value=100、n_valid=3；
  review 5 例 control/load/time/unit/duplicate 与 Python status/reasons/changes/improved/review_id 全等；
  A09 单叶 rev1→duplicate→rev2→duplicate，旧 rev1 报 ORDER，冲突报 CONFLICT，counts 始终 1。

## A17-03 三条 A13 visual 边界

| id | duration | rom | max angle | A13 assess | JS A09 |
|---|---:|---:|---:|---|---|
| short_400ms | 400 ms <800 | 120° | 165° | achieved | 1 leaf/event_units=1 |
| low_15deg | 1200 ms | 15° <20 | 165° | below_target | 1 leaf/event_units=1 |
| peak_130_not_145 | 1200 ms | 70° | 130° <145 | achieved (custom) | 1 leaf/event_units=1 |

均 `a11_elbow_qualified=true`；重放 `changed=false`；候选来自 **Python A13 helper**（非 A13 JS/视频）。
`parity_round2_result.visual_chain[*].reachable=true`。

## 实测（最终）

- `parity_round2_result`：33/33，first_divergence=null
- Node **82/82**；pytest A17 **26**
- 7A 86/86；7B 29/29；7C 23/23；mode 30/30；export 16/16（本轮重跑）
- `final_verification_round2.json` all_exit_zero=true；`w_unchanged_round2.json` W 5 文件未变
- `file_manifest_round2.sha256` 254 项（本轮当前）；旧 `repair1/`、`7a/7b/7c` 证据保留
- 变更：`deployment/src/repetition_ledger.mjs`、`phase_stage.mjs`、`coaching_reference.mjs`；
  `prompt_governor.mjs` config_version → `A16-CFG-B7FIX-R1`；`index.mjs` 导出增加
  `RepetitionLedger` / `turn_candidates` / `resolve_phases` / `get_reference` / `update_reference` / `review_response`
- 新测试：`deployment/tests/10_round2_ports.test.mjs`（8）、`tests/unit/A17/test_a17_round2.py`（4）

## 限制

A09 仅单叶 main/vision（未移植聚类/拆分/双边/T4 replan/水位等）；A11 仅 historical（未 extended/vision/PhaseLedger）；
A16 仅 pure-mode 单 query + 同场 review（未 stateful ledger/snapshot families/next-set）；A13 JS/视频未移植。
A00 仍是 `A00-B7-RETRY1-PREP-1` 候选装配（ready=false, dispatch_enabled=false）；A18 未复验；
**生产 takeover 仍关闭**，`qualified_takeover_paths=[]`；未改 W；未跑 A19/秤。
