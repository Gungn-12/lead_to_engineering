// A17 batch7_02 phase-1 regressions: S3a S3b S4a S4b S4c.
// Fixtures are the 75-line fixed 7B stream; no real device, no audio, no writes.

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { decodeLine, IngestState, ShadowSession, loadModel } from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const lines = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8")).lines;
const model = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu_flex"));

function runSwitch(kind) {
  const calibration = { use_flex: true, flex_polarity: -1 };
  const sh = new ShadowSession({ model, calibration: null });
  sh.processBlock(lines[0], { arrivalMs: 100 });
  if (kind === "switchNegative") sh.switchPath({ calibration });
  if (kind === "switchSame") sh.switchPath({ calibration: null });
  const recs = lines.slice(1).map((l, i) => sh.processBlock(l, { arrivalMs: (i + 2) * 100 }));
  const snapshot = sh.ingest.snapshot();
  const end = sh.finalizeSet();
  return { sh, recs, snapshot, end };
}

test("S3a switchNegative after block0: indices/time grid restart correctly; 75 boxes, 7500ms, no out_of_order", () => {
  const { sh, recs, end } = runSwitch("switchNegative");
  assert.equal(sh.mode, "emg_imu_flex");
  assert.equal(sh.detector.flexPolarity, -1);
  assert.equal(sh.stats.blocksDecoded, 75);
  assert.equal(sh.stats.acceptedSteps, 75);
  assert.equal(sh.stats.boxes, 75);
  assert.equal(end.watermark_ms, 7500);
  assert.equal(sh.ingest.snapshot().watermark_emg_imu_flex, 7500);
  assert.equal(end.complete, true);
  assert.equal(end.coverage_complete, true);
  assert.ok(!recs.some((r) => JSON.stringify(r).includes("out_of_order_buffered")), "no buffered out_of_order after switch");
});

test("S3a switchSame re-selection after block0 also processes remaining 74 packets (75 boxes)", () => {
  const { sh, recs, end } = runSwitch("switchSame");
  assert.equal(sh.mode, "emg_imu");
  assert.equal(sh.stats.boxes, 75);
  assert.equal(end.watermark_ms, 7500);
  assert.equal(sh.stats.acceptedSteps, 75);
  assert.ok(!recs.some((r) => JSON.stringify(r).includes("out_of_order_buffered")));
});

test("S3b switchPath to FLEX gate without any polarity must reject like constructor; state unchanged", () => {
  const sh = new ShadowSession({ model, calibration: null });
  sh.processBlock(lines[0], { arrivalMs: 100 });
  const modeBefore = sh.mode;
  const polarityBefore = sh.flexPolarity;
  assert.throws(
    () => sh.switchPath({ calibration: { use_flex: true } }),
    (e) => e.code === "A17_FLEX_POLARITY_REQUIRED",
  );
  assert.equal(sh.mode, modeBefore);
  assert.equal(sh.flexPolarity, polarityBefore);
  assert.equal(sh.detector.flexPolarity, polarityBefore);
  // explicit polarity still works; gate-open with calibration.flex_polarity works
  const ok = new ShadowSession({ model, calibration: null });
  ok.processBlock(lines[0], { arrivalMs: 100 });
  ok.switchPath({ calibration: { use_flex: true }, flexPolarity: -1 });
  assert.equal(ok.mode, "emg_imu_flex");
  assert.equal(ok.flexPolarity, -1);
});

test("S4a queued pending block released later must apply the same clock-jump check as direct ordered arrival", () => {
  const run = (order) => {
    const s = new IngestState({ session_id: "audit" });
    for (const [i, j] of order.entries()) {
      const b = decodeLine(lines[j]);
      if (j === 2) {
        b.t0_us += 1_000_000;
        for (const ch of Object.values(b.channels)) ch.t0_us += 1_000_000;
      }
      s.pushBlock(b, { arrival_ms: 100 * (i + 1) });
    }
    return s.boxClosure(200, 300, ["emg", "imu", "flex"]);
  };
  const ordered = run([0, 1, 2]);
  const reordered = run([0, 2, 1]);
  assert.equal(ordered.closed, false);
  assert.equal(ordered.reason, "residual_box");
  assert.equal(reordered.closed, false, "queued block release must run the clock-jump check");
  assert.equal(reordered.reason, "residual_box");
  assert.equal(reordered.watermark_ms, 1300);
});

test("S4b finalizeSet consumes pending ingest blocks, confirms gaps and reports true coverage (0 + 2)", () => {
  const sh = new ShadowSession({ model, calibration: null });
  sh.processBlock(lines[0], { arrivalMs: 100 });
  sh.processBlock(lines[2], { arrivalMs: 300 });
  const before = sh.ingest.snapshot();
  assert.deepEqual(before.n_pending, { emg: 1, imu: 1, flex: 1 });
  assert.equal(before.watermark_emg_imu, 100);
  const end = sh.finalizeSet();
  assert.equal(end.watermark_ms, 300, "pending block2 accepted after the confirmed gap");
  assert.equal(sh.ingest.snapshot().watermark_emg_imu, 300);
  assert.deepEqual(end.ingest_pending_before, { emg: 1, imu: 1, flex: 1 });
  assert.equal(end.ingest_pending_resolved, 3);
  assert.deepEqual(end.ingest_pending_remaining, { emg: 0, imu: 0, flex: 0 });
  assert.equal(end.ingest_gaps.length, 3);
  assert.ok(end.ingest_gaps.every((g) => g.start_ms === 100 && g.end_ms === 200));
});

test("S4c nonzero-offset stream: gap record uses session time [1100,1200) while keeping sample indices", () => {
  const s = new IngestState({ session_id: "audit" });
  for (const [i, j] of [0, 2].entries()) {
    const b = decodeLine(lines[j]);
    b.t0_us += 1_000_000;
    for (const ch of Object.values(b.channels)) ch.t0_us += 1_000_000;
    s.pushBlock(b, { arrival_ms: 1100 + 100 * j });
  }
  s.expirePending(1300);
  assert.equal(s.gaps.length, 3);
  for (const g of s.gaps) {
    assert.equal(g.start_ms, 1100);
    assert.equal(g.end_ms, 1200);
  }
  assert.equal(s.gaps[0].start_sample_index, 50);
  assert.equal(s.gaps[0].end_sample_index, 100);
  // zero-origin case must not regress
  const z = new IngestState({ session_id: "audit" });
  z.pushBlock(decodeLine(lines[0]), { arrival_ms: 100 });
  z.pushBlock(decodeLine(lines[2]), { arrival_ms: 300 });
  z.expirePending(300);
  assert.ok(z.gaps.every((g) => g.start_ms === 100 && g.end_ms === 200));
});
