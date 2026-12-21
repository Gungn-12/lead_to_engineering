// A17 7B · A02-like ingest state: coverage/watermark/box closure + stateful edges.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { decodeLine, IngestState } from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const stream = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8"));
const ref = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/python_reference_7b.v1.json"), "utf8"));
const blocks = stream.lines.map((l) => decodeLine(l));

test("ingest: 75 sequential SMB1 blocks accept, coverage/watermarks match Python step by step", () => {
  const s = new IngestState({ session_id: stream.session_id });
  for (let i = 0; i < blocks.length; i += 1) {
    const r = s.pushBlock(blocks[i], { arrival_ms: (i + 1) * 100 });
    assert.equal(r.status, "accepted", `step ${i}`);
    assert.equal(r.accepted.length, 3, `step ${i} accepted chunks`);
    const exp = ref.ingest.steps[i];
    for (const ch of ["emg", "imu", "flex"]) {
      assert.equal(s.currentCoverage(ch).coverage_right_ms, exp.coverage_right_ms[ch], `cov ${ch} ${i}`);
      assert.equal(s.currentCoverage(ch).available_at_ms, exp.coverage_available_at_ms[ch], `avail ${ch} ${i}`);
    }
    const pw = s.pathWatermark(["emg", "imu"]);
    assert.equal(pw.watermark_ms, exp.path_watermark_emg_imu, `wm ${i}`);
    assert.equal(pw.available_at_ms, exp.path_watermark_available_emg_imu, `wm avail ${i}`);
    assert.equal(s.pathWatermark(["emg", "imu", "flex"]).watermark_ms, exp.path_watermark_emg_imu_flex);
  }
  // coverage right is map(t0+N*1e6/fs), not last sample or arrival
  assert.equal(ref.ingest.steps[0].coverage_right_ms.emg, 100.0);
  assert.equal(ref.ingest.steps[0].accepted[0].t_session_ms_last, 98.0);
  assert.equal(s.currentCoverage("emg").continuity_id, "a17-7b-demo:emg:c1");
});

test("watermark = min of required channels; box closure uses watermark >= box end and continuity", () => {
  const s = new IngestState({ session_id: "s1" });
  s.pushBlock(blocks[0], { arrival_ms: 100 });
  assert.equal(s.pathWatermark(["emg", "imu"]).watermark_ms, 100);
  assert.equal(s.pathWatermark(["emg", "imu", "flex"]).watermark_ms, 100);
  assert.equal(s.boxClosure(0, 100, ["emg", "imu"]).closed, true);
  assert.equal(s.boxClosure(0, 100, ["emg", "imu", "flex"]).closed, true);
  const notYet = s.boxClosure(0, 100, ["emg", "imu"], { asOfMs: 50 });
  assert.equal(notYet.closed, false);
  assert.equal(notYet.reason, "not_yet_visible");
  const below = s.boxClosure(0, 200, ["emg", "imu"]);
  assert.equal(below.closed, false);
  assert.equal(below.reason, "watermark_below_box_end");
  assert.equal(s.pathWatermark(["emg", "nope"]), null);

  // block 1 only pushes to 200 ms; a 100..200 box closes then
  s.pushBlock(blocks[1], { arrival_ms: 200 });
  assert.equal(s.boxClosure(100, 200, ["emg", "imu"]).closed, true);
  assert.equal(s.boxClosure(200, 300, ["emg", "imu"]).reason, "watermark_below_box_end");
  assert.throws(() => s.boxClosure(100, 100, ["emg"]), RangeError);
});

test("duplicate block: status duplicate, coverage unchanged, no accepted chunk", () => {
  const s = new IngestState({ session_id: "s1" });
  const r1 = s.pushBlock(blocks[0], { arrival_ms: 100 });
  assert.equal(r1.status, "accepted");
  const before = s.currentCoverage("emg").coverage_right_ms;
  const r2 = s.pushBlock(blocks[0], { arrival_ms: 500 });
  assert.equal(r2.status, "duplicate");
  assert.equal(r2.accepted.length, 0);
  assert.deepEqual(r2.channel_status, { emg: "duplicate", imu: "duplicate", flex: "duplicate" });
  assert.equal(s.currentCoverage("emg").coverage_right_ms, before);
  assert.equal(s.currentCoverage("emg").available_at_ms, 100); // late arrival did not advance it
});

test("out-of-order: block2 buffered, block1 fills it and drains block2, coverage advances", () => {
  const s = new IngestState({ session_id: "s1" });
  assert.equal(s.pushBlock(blocks[0], { arrival_ms: 100 }).status, "accepted");
  const buffered = s.pushBlock(blocks[2], { arrival_ms: 300 });
  assert.equal(buffered.status, "buffered_out_of_order");
  assert.equal(buffered.accepted.length, 0);
  assert.equal(s.currentCoverage("emg").coverage_right_ms, 100);
  assert.equal(s.snapshot().n_pending.emg, 1);
  const filled = s.pushBlock(blocks[1], { arrival_ms: 200 });
  assert.equal(filled.status, "accepted");
  assert.equal(filled.channel_status.emg, "accepted_from_pending");
  assert.equal(filled.accepted.filter((c) => c.channel === "emg").map((c) => c.seq_start).join(","), "50,100");
  assert.equal(s.currentCoverage("emg").coverage_right_ms, 300);
  const r3 = s.pushBlock(blocks[3], { arrival_ms: 400 });
  assert.equal(r3.status, "accepted");
  assert.equal(s.currentCoverage("emg").coverage_right_ms, 400);
});

test("gap: skipping block2 -> pending across 4 blocks confirms packet_loss gaps and new continuity", () => {
  const s = new IngestState({ session_id: "s1" });
  let last = null;
  const gapCounts = [];
  for (const i of [0, 1, 3, 4, 5, 6]) {
    last = s.pushBlock(blocks[i], { arrival_ms: (i + 1) * 100 });
    gapCounts.push(last.gaps.length);
  }
  assert.deepEqual(gapCounts, [0, 0, 0, 0, 0, 3]);
  assert.equal(last.status, "accepted");
  assert.equal(last.channel_status.emg, "accepted_from_pending");
  assert.equal(s.currentCoverage("emg").coverage_right_ms, 700);
  assert.equal(s.currentCoverage("emg").continuity_id, "s1:emg:c2");
  assert.equal(s.gaps.length, 3);
  for (const g of s.gaps) {
    assert.equal(g.reason, "packet_loss");
    assert.equal(g.start_ms, 200);
    assert.equal(g.end_ms, 300);
    assert.equal(g.confirmed, true);
    assert.notEqual(g.continuity_id, g.next_continuity_id);
  }
  assert.equal(s.gaps[0].start_sample_index, 100);
  assert.equal(s.gaps[0].end_sample_index, 150);
  // next block after the gap continues the new continuity
  assert.equal(s.pushBlock(blocks[7], { arrival_ms: 800 }).status, "accepted");
  assert.equal(s.currentCoverage("emg").coverage_right_ms, 800);
});

test("expirePending confirms a gap without filling samples and advances only with the pending block", () => {
  const s = new IngestState({ session_id: "s1" });
  s.pushBlock(blocks[0], { arrival_ms: 100 });
  const buffered = s.pushBlock(blocks[2], { arrival_ms: 300 });
  assert.equal(buffered.status, "buffered_out_of_order");
  const r = s.expirePending(300);
  assert.equal(r.status, "accepted");
  assert.equal(r.gaps.length, 3);
  assert.equal(s.currentCoverage("emg").coverage_right_ms, 300);
  assert.equal(s.gaps[0].reason, "packet_loss");
  assert.equal(s.currentCoverage("emg").continuity_id, "s1:emg:c2");
});

test("session mismatch, switchSession, resetStream: old session rejected, coverage cleared, continuity rotates", () => {
  const s = new IngestState({ session_id: "s1" });
  s.pushBlock(blocks[0], { arrival_ms: 100 });
  const mis = s.pushBlock(blocks[1], { session_id: "other" });
  assert.equal(mis.status, "session_mismatch");
  assert.equal(s.currentCoverage("emg").coverage_right_ms, 100);

  const resets = s.resetStream("stream_end");
  assert.equal(resets.length, 3);
  assert.equal(resets[0].old_continuity_id, "s1:emg:c1");
  assert.equal(resets[0].new_continuity_id, "s1:emg:c2");
  assert.equal(s.currentCoverage("emg"), null);
  assert.equal(s.pushBlock(blocks[1], { arrival_ms: 200 }).status, "accepted");

  s.switchSession("s2");
  assert.equal(s.session_id, "s2");
  assert.equal(s.currentCoverage("emg"), null);
  assert.equal(s.pushBlock(blocks[2], { session_id: "s1" }).status, "session_mismatch");
  assert.equal(s.pushBlock(blocks[2], { session_id: "s2" }).status, "accepted");
});
