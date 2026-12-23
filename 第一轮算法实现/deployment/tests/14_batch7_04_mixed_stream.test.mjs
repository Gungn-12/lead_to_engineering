// A17 batch7_04 phase-1 regressions: required-channel local continuity boundary and
// optional FLEX snapshot refresh.  Uses the review's mixed_stream scenario plus a
// symmetrical IMU-gap case (other required channel breaks first).

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { decodeLine, ShadowSession, loadModel } from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const probe = spawnSync(process.execPath, ["reports/codex_review/batch7_04/stream.mjs"], {
  cwd: E, encoding: "utf8", timeout: 120000,
});
assert.equal(probe.status, 0, probe.stderr);
const S = JSON.parse(probe.stdout);
const lines = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8")).lines;
const model = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu_flex"));

function runGap(omitChannel, reverse) {
  const sh = new ShadowSession({ model, calibration: null });
  const boxes = [], candidates = [], availability = [];
  const order = [0, 1, 2, 3, 4, 5, ...(reverse ? [7, 6] : [6, 7]), 8];
  for (const [i, j] of order.entries()) {
    const b = decodeLine(lines[j]);
    if (omitChannel && j === 1) delete b.channels[omitChannel];
    if (j >= 7) {
      b.t0_us += 1_000_000;
      for (const c of Object.values(b.channels)) c.t0_us += 1_000_000;
    }
    const rec = sh.processBlock(b, { arrivalMs: (i + 1) * 100 + 1000 });
    boxes.push(...rec.boxes.map((x) => [x.box_index, x.status, x.segment_id]));
    availability.push(...rec.boxes.map((x) => [x.box_index, x.available_at_ms]));
    candidates.push(...rec.candidates.map((x) => [x.start_ms, x.end_ms, x.status]));
  }
  const detector = sh.detector.snapshot().coverage;
  const ingest = Object.fromEntries(["emg", "imu", "flex"].map((k) => [k, sh.ingest.currentCoverage(k)?.coverage_right_ms]));
  const end = sh.finalizeSet();
  candidates.push(...end.candidates.map((x) => [x.start_ms, x.end_ms, x.status]));
  return { boxes, candidates, availability, detector, ingest, watermark: end.watermark_ms, gaps: end.gap_count };
}

test("A17.4.1 control (no EMG loss) ordered/reversed stay equal (1900ms, warmup last3 6/17/18)", () => {
  for (const prefix of ["control"]) {
    const a = S[prefix + "Ordered"], b = S[prefix + "Reversed"];
    assert.deepEqual(a.boxes, b.boxes);
    assert.equal(a.watermark, b.watermark);
    assert.equal(a.watermark, 1900);
    assert.equal(a.gaps, 0);
    assert.deepEqual(a.boxes.filter((x) => x[1] === "warmup").slice(-3).map((x) => x[0]), [6, 17, 18]);
  }
});

test("A17.4.1 missing EMG at packet1 then clock jump: ordered and reversed must have identical boxes/watermark/warmups", () => {
  const a = S.emgGapOrdered, b = S.emgGapReversed;
  assert.deepEqual(b.boxes, a.boxes);
  assert.equal(b.watermark, a.watermark);
  assert.equal(a.watermark, 1900);
  assert.equal(b.watermark, 1900);
  assert.equal(a.gaps, 1);
  assert.equal(b.gaps, 1);
  assert.deepEqual(a.boxes.filter((x) => x[1] === "warmup").slice(-3).map((x) => x[0]), [6, 17, 18]);
  assert.deepEqual(b.boxes.filter((x) => x[1] === "warmup").slice(-3).map((x) => x[0]), [6, 17, 18]);
});

test("A17.4.1 the other required channel (IMU) breaking first also gives ordered==reversed", () => {
  const a = runGap("imu", false), b = runGap("imu", true);
  assert.deepEqual(b.boxes, a.boxes);
  assert.deepEqual(b.candidates, a.candidates);
  assert.equal(a.watermark, 1900);
  assert.equal(b.watermark, 1900);
  assert.equal(a.gaps, 1);
  assert.equal(b.gaps, 1);
  const warm = a.boxes.filter((x) => x[1] === "warmup").slice(-3).map((x) => x[0]);
  assert.equal(warm.length, 3);
  assert.deepEqual(b.boxes.filter((x) => x[1] === "warmup").slice(-3).map((x) => x[0]), warm);
});

test("A17.4.1 EMG loss also equalizes with the direct ordered run and preserves arrival-based available times", () => {
  const a = runGap("emg", false), b = runGap("emg", true);
  assert.deepEqual(a.boxes, S.emgGapOrdered.boxes);
  assert.deepEqual(b.boxes, S.emgGapReversed.boxes);
  assert.deepEqual(a.candidates, b.candidates);
  assert.deepEqual(a.ingest, b.ingest);
  assert.equal(a.ingest.emg, 1900);
  assert.deepEqual(a.detector, b.detector);
  // real arrival times are preserved, not made artificially equal: box 6 is
  // available at 1700ms when block6 arrives in order, 1800ms when it is queued.
  assert.equal(a.availability.find((x) => x[0] === 6)[1], 1700);
  assert.equal(b.availability.find((x) => x[0] === 6)[1], 1800);
});

test("A17.4.2 optional FLEX t0 rollback: detector snapshot flex becomes current segment 100ms; EMG+IMU 300ms unchanged", () => {
  const f = S.flexReset;
  assert.equal(f.ingest.flex, 100);
  assert.equal(f.detector.flex, 100);
  assert.equal(f.ingest.emg, 300);
  assert.equal(f.detector.emg, 300);
  assert.equal(f.ingest.imu, 300);
  assert.equal(f.detector.imu, 300);
  assert.equal(f.watermark, 300);
  assert.equal(f.has_gaps, false);
  assert.equal(f.gaps, 0);
  assert.deepEqual(f.boxes.map((x) => x[0]), [0, 1, 2]);
});

test("A17.4.2 independent diagnostic flag: fixture coverage matches", () => {
  const f = S.flexReset;
  assert.equal(f.ingest.flex === f.detector.flex, true);
});
