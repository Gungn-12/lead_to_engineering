// A17 repair1 · 80 ms packet-loss contrast on the real SIM01 stream.
// Normal 4500-packets @80ms vs drop one packet (index 100, local time 8000-8080 ms).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { ShadowSession, loadModel } from "../../../deployment/src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const SRC = path.resolve(E, "../05_训练数据与评估/五动作成品数据与评估/成品输出/curl/SIM01/device_reencoded.log");
const lines = fs.readFileSync(SRC, "utf8").trim().split(/\r?\n/);
const model = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu"));
const DROP = 100;

function run(dropIndex) {
  const s = new ShadowSession({ model });
  for (let i = 0; i < lines.length; i += 1) {
    if (i === dropIndex) continue;
    s.processBlock(lines[i], { arrivalMs: (i + 1) * 80 });
  }
  const fin = s.finalizeSet();
  return {
    packets: lines.length - (dropIndex >= 0 ? 1 : 0),
    stats: { ...s.stats },
    coverage_complete: fin.coverage_complete,
    watermark_ms: fin.watermark_ms,
    n_gaps: s.ingest.snapshot().n_gaps,
    box_8000_8080_emg_imu: s.ingest.boxClosure(8000, 8080, ["emg", "imu"]),
    gaps_first3: (s.ingest.gaps || []).slice(0, 3),
  };
}

const normal = run(-1);
const lost = run(DROP);
const out = {
  schema_version: "a17.repair1.loss_80ms_compare.v1",
  delivery_version: "A17-B7C-REPAIR1",
  source: {
    path: "../05_训练数据与评估/五动作成品数据与评估/成品输出/curl/SIM01/device_reencoded.log",
    packets: lines.length, interval_ms: 80, dropped_index: DROP,
    dropped_block_range_ms: [DROP * 80, (DROP + 1) * 80],
  },
  normal,
  lost,
  comparison: {
    normal_box_closed: normal.box_8000_8080_emg_imu.closed,
    lost_box_closed: lost.box_8000_8080_emg_imu.closed,
    lost_box_reason: lost.box_8000_8080_emg_imu.reason,
    boxes_difference: normal.stats.boxes - lost.stats.boxes,
    candidates_difference: normal.stats.candidates - lost.stats.candidates,
    both_watermark_360000: normal.watermark_ms === 360000 && lost.watermark_ms === 360000,
    both_coverage_complete: normal.coverage_complete === true && lost.coverage_complete === true,
    normal_gaps: normal.n_gaps,
    lost_gaps: lost.n_gaps,
    all_zero_writes: [normal, lost].every((x) =>
      x.stats.ledgerWrites === 0 && x.stats.countWrites === 0 && x.stats.promptWrites === 0 && x.stats.audioCalls === 0),
  },
};
fs.mkdirSync(path.join(E, "experiments/A17/repair1/after"), { recursive: true });
fs.writeFileSync(path.join(E, "experiments/A17/repair1/after/loss_80ms_compare.json"), JSON.stringify(out, null, 2) + "\n");
console.log(JSON.stringify({ comparison: out.comparison, normalStats: normal.stats, lostStats: lost.stats }, null, 2));
