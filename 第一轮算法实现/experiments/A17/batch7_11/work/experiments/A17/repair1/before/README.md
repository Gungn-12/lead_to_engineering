# 第七批返修第一轮 · 修复前证据（A17-B7C-R1 → A17-B7C-REPAIR1）

这些文件在**修改任何代码之前**保存，用于证明 S1–S4 已复现：

- `probes_node_before.json`：在未修改的 `deployment/src/*` 上运行
  `node reports/codex_review/batch7_01/probes.mjs` 的 stdout。与该复核目录的
  `probes_node.json` **逐字节相同**（sha256 见 `source_hashes_before.json`）。
  可见：nonEmptySet / mutatedSet / repeatTestOnly 三种接管均 feedback=1 rep=1；
  gap 的 [100,200) 被报 closed=true；uncalibrated `actual=emg_imu_flex`；
  negative `polarity=1`；clockJump right=200。
- `source_hashes_before.json`：修复前相关源文件与复核 probes 的 SHA-256。
- `file_manifest_7c_before.sha256`：7C 交付（A17-B7C-R1）的 137 项清单备份；
  原清单仍在 `experiments/A17/7c/file_manifest_7c.sha256` 未改写。
- 旧版 7A/7B/7C 证据目录（`experiments/A17/7a|7b|7c/`）全部保留，不覆盖。
  返修后仅 `deployment/src/*`、CLI、测试与 helper 脚本按需变更；旧 7A/B/C
  结果 JSON 保持原哈希（除 7B local-injection helper 的 env 隔离改动外）。

修复后证据在 `../after/`，新清单在 `../file_manifest_repair1.sha256`。
