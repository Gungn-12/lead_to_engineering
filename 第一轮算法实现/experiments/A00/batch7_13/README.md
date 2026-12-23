# A00 batch7_13 · 交接勘误与来源复核

工作根 E：`/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`。本轮只读源码/测试/
旧证据，**未改实现、测试、配置、旧 D、旧清单或黄金**；唯一写入为 D 和 A00 交接报告末尾
追加。旧 07:59 测量→**未知，不倒填**；见 `errata.md` / `errata_mapping.json`。

## 先看

- `errata.md`：E1 start_aggregate/07:59 来源、E2 tree_recomputed 算法、E3 A03 范围、
  E4 六条错误 verify 路径的追补勘误。
- `errata_mapping.json`：机器可读旧记录→更正、证据、替代语。
- `start.json` / `end.json`：本轮真实现场采样（09:17:14 / 09:19:42 +08:00），各含 10 个
  phase 文件逐文件 SHA、相对路径、聚合 c26f3cfb…00790e，及 A09/A10/A11/A13 四组实读树。
- `start_end_comparison.json`：两次采样相同；四 role actual_tree 与记录同，无额外文件。
- `a11_delivery_delta.json`：相对 batch7_09 A00 交付只 state.py 变化（f9f60c…→1cbf9f…）。
- `0759_evidence_search.json`：授权历史中无独立 07:59 start 文件/原始记录。
- `invalid_command_paths.json`：六条旧 verify09/10/11 错误路径、正确路径、历史可验证性。
- `current_verify09..13.json` `.err` `.exit` `.timestamp`：本轮从 E 实跑五份 verify（不带 --saved），
  15/15、17/17、17/17、7/7、7/7 全 exit0；09 synthetic6 全 true，10 A00.channel_named true。
  09–12 current JSON 与 batch7_12 old after 完全相等；13 == reviewer new.json。
- `current_verify_summary.json`、`command_records.json`、`result_for_codex.json`
- `h1_h8_handoff.json`：H-1/H-8 只读路径与版本归属，交 A16/A18 后续汇合。
- `old_batch7_12_manifest_check.log`：追加交接前旧 batch7_12 manifest 全 OK。
- `file_manifest.sha256`：本目录全部输出（不含自身、tmp）。

## 复跑（cwd=E，PYTHONDONTWRITEBYTECODE=1，TMPDIR=E/experiments/A00/batch7_13/tmp）

```bash
/opt/anaconda3/bin/python3 -B experiments/A00/batch7_13/sample_sources.py [start|end]
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_09/verify.py
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_10/verify.py
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_11/verify.py
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_12/verify.py
/opt/anaconda3/bin/python3 -B reports/codex_review/batch7_13/verify.py
```

本轮未重跑百场、全库、A17 全套、正式 A18；未改 source。全库 1600 pass/8 historical
fail 是 `reports/codex_review/batch7_13/pytest.log` 的 reviewer 记录。
