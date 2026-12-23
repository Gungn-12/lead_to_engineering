// A17 batch7_07: first-packet one-required-channel loss + clock jump + reorder.
// Uses the 45-pair start.mjs matrix and a detailed direct replay for full boxes,
// segment ids, warmup/status, candidate boundary, available time and finalize idempotence.

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { decodeLine, ShadowSession, loadModel } from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const D = path.join(E, "experiments/A17/batch7_07");
const probe = spawnSync(process.execPath, ["reports/codex_review/batch7_07/start.mjs"], {
  cwd: E, encoding: "utf8", timeout: 180000,
});
assert.equal(probe.status, 0, probe.stderr);
const START = JSON.parse(probe.stdout);
const BEFORE = JSON.parse(fs.readFileSync(path.join(D, "before/start_before.json"), "utf8"));
assert.equal(START.length, 45);

test("batch7_07 all 45 start pairs: reversed equals ordered; ordered baseline unchanged (non-loss control)", () => {
  for (const [i, row] of START.entries()) {
    assert.equal(row.ok, true, `pair ${i} cut=${row.cut} omit=${row.omit} delta=${row.delta}`);
    assert.deepEqual(row.reversed, row.ordered, `pair ${i}`);
    assert.deepEqual(row.ordered, BEFORE[i].ordered, `ordered baseline pair ${i}`);
    assert.ok(row.ordered.count > 0, `no empty-pair fix ${i}`);
    assert.ok(row.ordered.events.length > 0 || row.ordered.count >= 8, `meaningful output ${i}`);
  }
});

test("batch7_07 cut52 first-packet missing EMG: -5ms and +1000ms both retain [5100,5200) interrupted", () => {
  for (const delta of [-5, 1000, -100, -5200]) {
    const row = START.find((r) => r.cut === 52 && r.omit === "emg" && r.delta === delta);
    assert.deepEqual(row.ordered.events, [[5100, 5200, "interrupted"]], String(delta));
    assert.deepEqual(row.reversed.events, [[5100, 5200, "interrupted"]], String(delta));
    assert.equal(row.ordered.count, row.reversed.count, String(delta));
    assert.ok(row.ordered.count >= 53, `candidate not both dropped at delta ${delta}`);
  }
  for (const omit of ["emg", "imu"]) for (const delta of [1000, -5, -100, -5200]) {
    const row = START.find((r) => r.cut === 52 && r.omit === omit && r.delta === delta);
    assert.equal(row.ok, true, `${omit} ${delta}`);
  }
  // control: intact first packet + reset/zero still fine, and no early loss is unchanged
  for (const row of START) {
    if (!row.omit || row.delta === 0) assert.equal(row.ok, true, `control ${row.cut} ${row.omit} ${row.delta}`);
  }
});

function detailed(cut, delta, rev, omit) {
  const lines = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8")).lines;
  const model = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu_flex"));
  const sh = new ShadowSession({ model, calibration: null });
  const boxes = [], candidates = [];
  const order = Array.from({ length: cut + 2 }, (_, i) => i);
  if (rev) [order[cut - 1], order[cut]] = [cut, cut - 1];
  for (const [i, j] of order.entries()) {
    const b = decodeLine(lines[j]);
    if (j === 0 && omit) delete b.channels[omit];
    if (j >= cut) {
      b.t0_us += 1000 * delta;
      for (const c of Object.values(b.channels)) c.t0_us += 1000 * delta;
    }
    const res = sh.processBlock(b, { arrivalMs: 1000 + (i + 1) * 100 });
    boxes.push(...res.boxes);
    candidates.push(...res.candidates);
  }
  const end = sh.finalizeSet();
  candidates.push(...end.candidates);
  return { sh, boxes, candidates, end };
}

test("batch7_07 detailed full boxes/segments/warmup/candidate boundary equal after reorder; availability retained", () => {
  const a = detailed(52, -5, false, "emg"), b = detailed(52, -5, true, "emg");
  const struct = (x) => x.boxes.map((q) => [q.box_index, q.status, q.segment_id, q.state]);
  assert.deepEqual(struct(a), struct(b));
  assert.deepEqual(a.candidates.map((c) => [c.start_ms, c.end_ms, c.status]),
                   b.candidates.map((c) => [c.start_ms, c.end_ms, c.status]));
  assert.equal(a.end.watermark_ms, 5395);
  assert.equal(b.end.watermark_ms, 5395);
  assert.equal(a.end.gaps, b.end.gaps);
  assert.equal(a.end.complete, b.end.complete);
  const a51 = a.boxes.find((q) => q.box_index === 51), b51 = b.boxes.find((q) => q.box_index === 51);
  assert.equal(a51.status, "closed");
  assert.equal(b51.status, "closed");
  // preserve real arrival-derived availability rather than forcing equal times
  assert.equal(a51.available_at_ms, 6200);
  assert.equal(b51.available_at_ms, 6300);
  assert.ok(a.boxes.every((q) => Number.isFinite(q.available_at_ms) && q.available_at_ms >= 1000));
  const aa = a.sh.finalizeSet(), bb = b.sh.finalizeSet();
  assert.equal(aa.status, "duplicate"); assert.equal(bb.status, "duplicate");
  assert.deepEqual(aa.candidates, []); assert.deepEqual(bb.candidates, []);
  assert.equal(aa.complete, a.end.complete); assert.equal(bb.complete, b.end.complete);
  assert.equal(aa.watermark_ms, a.end.watermark_ms); assert.equal(bb.watermark_ms, b.end.watermark_ms);
});
