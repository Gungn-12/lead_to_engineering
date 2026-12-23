// A17 batch7_08: independently-started per-channel sequence origins and u32 wrap
// with queno/swap.  Uses the review's formal SMB1 decoder+CRC path (seq.mjs),
// then a detailed replay to compare full boxes, segments, state, candidate
// boundaries, watermark and real arrival-derived availability.

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { decodeLine, ShadowSession, loadModel } from "../src/index.mjs";
import { crc16Ccitt } from "../src/smb1.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const D = path.join(E, "experiments/A17/batch7_08");
const lines = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8")).lines;
const model = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu_flex"));
const probe = spawnSync(process.execPath, ["reports/codex_review/batch7_08/seq.mjs"], { cwd: E, encoding: "utf8", timeout: 180000 });
assert.equal(probe.status, 0, probe.stderr);
const SEQ = JSON.parse(probe.stdout);
const BEFORE = JSON.parse(fs.readFileSync(path.join(D, "before/seq_before.json"), "utf8"));
assert.equal(SEQ.length, 36);

function groupOf(row) {
  const [a, b] = row.shift;
  if (a > 10000) return b ? "wrap_common" : "wrap_emg";
  if (a && !b) return "emg";
  if (b && !a) return "imu";
  return "control";
}

test("batch7_08 all 36 seq pairs after fix must equal and keep original ordered outputs", () => {
  assert.equal(SEQ.length, 36);
  assert.ok(SEQ.every((r) => r.equal_candidates), "all 36 equal candidates");
  for (let i = 0; i < SEQ.length; i += 1) {
    assert.deepEqual(SEQ[i].ordered, BEFORE[i].ordered, `ordered non-loss baseline ${i}`);
    assert.equal(SEQ[i].ordered.boxCount, SEQ[i].swapped.boxCount, `box count ${i}`);
  }
});

test("batch7_08 groups: control.seq_aligned plus A17 emg/imu/wrap_emg/wrap_common", () => {
  const expected = { control: 12, emg: 6, imu: 6, wrap_emg: 6, wrap_common: 6 };
  for (const [g, n] of Object.entries(expected)) {
    const rows = SEQ.filter((r) => groupOf(r) === g);
    assert.equal(rows.length, n, g);
    assert.ok(rows.every((r) => r.equal_candidates), g);
  }
});

test("batch7_08 zero-jump keeps flushed and jump/negative delta keeps interrupted (never both-drop)", () => {
  for (const r of SEQ) {
    for (const [side, v] of [["ordered", r.ordered], ["swapped", r.swapped]]) {
      const want = r.delta === 0
        ? [5000, (r.cut + 2) * 100, "flushed"]
        : [5000, r.cut * 100, "interrupted"];
      assert.deepEqual(v.events, [want], `${side} cut=${r.cut} shift=${r.shift} delta=${r.delta}`);
    }
  }
});

function detailed(row, swap) {
  const { cut, shift, delta } = row;
  const order = Array.from({ length: cut + 2 }, (_, i) => i);
  if (swap) [order[cut - 1], order[cut]] = [cut, cut - 1];
  const sh = new ShadowSession({ model, calibration: null });
  const boxes = [], events = [];
  for (const [i, j] of order.entries()) {
    const b = Buffer.from(lines[j].trim().slice(5), "base64");
    for (const [index, pos] of [16, 20, 24].entries()) b.writeUInt32LE((b.readUInt32LE(pos) + shift[index]) >>> 0, pos);
    if (j >= cut) b.writeBigUInt64LE(b.readBigUInt64LE(28) + BigInt(delta * 1000), 28);
    b.writeUInt16LE(crc16Ccitt(b, b.length - 2), b.length - 2);
    const line = "SMB1:" + b.toString("base64");
    const rec = sh.processBlock(line, { arrivalMs: 1000 + (i + 1) * 100 });
    boxes.push(...rec.boxes.map((q) => ({
      box_index: q.box_index, status: q.status, segment_id: q.segment_id,
      state: q.state, available_at_ms: q.available_at_ms,
    })));
    events.push(...rec.candidates.map((e) => [e.start_ms, e.end_ms, e.status]));
  }
  const end = sh.finalizeSet();
  events.push(...end.candidates.map((e) => [e.start_ms, e.end_ms, e.status]));
  return { sh, boxes, events, watermark: end.watermark_ms, complete: end.complete, coverage_complete: end.coverage_complete };
}

test("batch7_08 all 36 detailed pairs: full box sequence/segments/status/warmup equal; candidate boundaries equal", () => {
  for (const [i, row] of SEQ.entries()) {
    const a = detailed(row, false), b = detailed(row, true);
    const sig = (x) => x.boxes.map((q) => [q.box_index, q.status, q.segment_id, q.state]);
    assert.deepEqual(sig(b), sig(a), `full boxes pair ${i}`);
    assert.deepEqual(b.events, a.events, `candidate boundaries pair ${i}`);
    assert.equal(b.watermark, a.watermark, `watermark pair ${i}`);
    assert.equal(b.complete, a.complete, `complete pair ${i}`);
    assert.equal(b.coverage_complete, a.coverage_complete, `coverage pair ${i}`);
    assert.ok(a.boxes.some((q) => q.status === "warmup"), `has warmup pair ${i}`);
    assert.ok(a.boxes.every((q) => Number.isFinite(q.available_at_ms)), `availability finite pair ${i}`);
  }
});


test("batch7_08 calibrated origin keeps real arrival visibility and finalize repeat idempotence", () => {
  const row = SEQ.find((r) => r.cut === 51 && r.shift[0] === 50 && r.shift[1] === 0 && r.delta === -5);
  const a = detailed(row, false), b = detailed(row, true);
  const at = (x, idx) => x.boxes.find((q) => q.box_index === idx);
  // same logical box, but the delayed pre-cut packet arrived one slot later.
  assert.equal(at(a, 50).available_at_ms, 6100);
  assert.equal(at(b, 50).available_at_ms, 6200);
  assert.equal(at(a, 51).available_at_ms, at(b, 51).available_at_ms);
  const aa = a.sh.finalizeSet(), bb = b.sh.finalizeSet();
  assert.equal(aa.status, "duplicate"); assert.equal(bb.status, "duplicate");
  assert.deepEqual(aa.candidates, []); assert.deepEqual(bb.candidates, []);
  assert.equal(aa.complete, a.complete); assert.equal(bb.complete, b.complete);
  assert.equal(aa.watermark_ms, a.watermark); assert.equal(bb.watermark_ms, b.watermark);
});
