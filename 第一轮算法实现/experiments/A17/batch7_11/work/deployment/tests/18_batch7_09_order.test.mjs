// A17 batch7_09 Standards 1: first packet missing one channel + initial time jump
// + later delta + swap of the two packets around the cut.  Formal SMB1/CRC decode
// and the ShadowSession path; all 36 matrix pairs, detailed boxes and controls.

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { decodeLine, ShadowSession, loadModel } from "../src/index.mjs";
import { crc16Ccitt } from "../src/smb1.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const D = path.join(E, "experiments/A17/batch7_09");
const lines = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8")).lines;
const model = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu_flex"));
const probe = spawnSync(process.execPath, ["reports/codex_review/batch7_09/standards/order.mjs"], { cwd: E, encoding: "utf8", timeout: 240000 });
assert.equal(probe.status, 0, probe.stderr);
const ORDER = JSON.parse(probe.stdout);
const BEFORE = JSON.parse(fs.readFileSync(path.join(D, "before/order_before.json"), "utf8"));
assert.equal(ORDER.length, 36);

function difficult(q) { return q.missing && q.initial !== 0 && q.delta !== 0; }

test("batch7_09 all 36 order pairs after fix: candidates equal and ordered baseline unchanged", () => {
  assert.ok(ORDER.every((q) => q.equal_candidates), "all 36 equal candidates");
  for (let i = 0; i < ORDER.length; i += 1) assert.deepEqual(ORDER[i].ordered, BEFORE[i].ordered, `ordered baseline ${i}`);
  for (const q of ORDER) {
    assert.equal(q.ordered.warnings.length + q.swapped.warnings.length, 0);
    if (difficult(q)) {
      assert.deepEqual(q.ordered.events, [[5100 + q.initial, q.cut * 100 + q.initial, "interrupted"]]);
    }
  }
});

test("batch7_09 controls: 28 ordinary pairs, decode warnings none, signal exactly matches", () => {
  const ordinary = ORDER.filter((q) => !difficult(q));
  assert.equal(ordinary.length, 28);
  assert.ok(ordinary.every((q) => q.equal_candidates));
  assert.ok(ORDER.every((q) => q.ordered.warnings.length === 0 && q.swapped.warnings.length === 0));
  assert.ok(ORDER.filter(difficult).every((q) => q.ordered.events.length === 1));
});

function removeMissingChannel(b, ch) {
  const axes = (b[1] & 8) ? 9 : 6;
  if (ch === "emg") {
    b[1] &= ~1; b.writeUInt16LE(0, 2);
    return Buffer.concat([b.subarray(0, 48), b.subarray(248)]);
  }
  if (ch === "imu") {
    const ec = b.readUInt16LE(2), ic = b.readUInt16LE(4);
    const off = 48 + ec * 4, len = ic * axes * 2;
    b[1] &= ~2; b.writeUInt16LE(0, 4);
    return Buffer.concat([b.subarray(0, off), b.subarray(off + len)]);
  }
  throw new Error("unknown missing channel " + ch);
}

function detailed(q, swap, opts = {}) {
  const { missing, initial, cut, delta } = q;
  const missingChannel = opts.missingChannel ?? "emg";
  const shift = opts.shift ?? null;
  const order = Array.from({ length: cut + 3 }, (_, i) => i);
  if (swap) [order[cut - 1], order[cut]] = [cut, cut - 1];
  const sh = new ShadowSession({ model, calibration: null });
  const boxes = [], events = [];
  for (const [i, j] of order.entries()) {
    let b = Buffer.from(lines[j].trim().slice(5), "base64");
    if (shift) for (const [index, pos] of [16, 20, 24].entries()) b.writeUInt32LE((b.readUInt32LE(pos) + shift[index]) >>> 0, pos);
    if (missing && j === 0) b = removeMissingChannel(b, missingChannel);
    b.writeBigUInt64LE(b.readBigUInt64LE(28) + BigInt((j > 0 ? initial : 0) * 1000 + (j >= cut ? delta * 1000 : 0)), 28);
    b.writeUInt16LE(crc16Ccitt(b, b.length - 2), b.length - 2);
    const line = "SMB1:" + b.toString("base64");
    const rec = sh.processBlock(line, { arrivalMs: 2500 + (i + 1) * 100 });
    boxes.push(...rec.boxes.map((x) => ({
      box_index: x.box_index, status: x.status, segment_id: x.segment_id,
      state: x.state, available_at_ms: x.available_at_ms,
    })));
    events.push(...rec.candidates.map((e) => [e.start_ms, e.end_ms, e.status]));
  }
  const end = sh.finalizeSet();
  events.push(...end.candidates.map((e) => [e.start_ms, e.end_ms, e.status]));
  return { sh, boxes, events, watermark: end.watermark_ms, complete: end.complete, coverage_complete: end.coverage_complete };
}

test("batch7_09 detailed all36: full box order, state, segment, warmup, candidate ends, watermark equal", () => {
  for (const [i, q] of ORDER.entries()) {
    const a = detailed(q, false), b = detailed(q, true);
    const sig = (x) => x.boxes.map((x) => [x.box_index, x.status, x.segment_id, x.state]);
    assert.deepEqual(sig(b), sig(a), `full boxes ${i}`);
    assert.deepEqual(b.events, a.events, `candidate boundary ${i}`);
    assert.equal(b.watermark, a.watermark, `watermark ${i}`);
    assert.equal(b.complete, a.complete, `complete ${i}`);
    assert.equal(b.coverage_complete, a.coverage_complete, `coverage ${i}`);
    assert.ok(a.boxes.some((x) => x.status === "warmup"), `warmup ${i}`);
    assert.ok(a.boxes.every((x) => Number.isFinite(x.available_at_ms)), `availability finite ${i}`);
  }
});

test("batch7_09 zero delta stays flushed; all difficult delayed arrivals remain causally later", () => {
  for (const q of ORDER) {
    if (q.delta !== 0) continue;
    const a = detailed(q, false), b = detailed(q, true);
    assert.deepEqual(a.events, [[5000 + ((q.missing || q.initial > 0) ? 100 : 0) + q.initial, (q.cut + 3) * 100 + q.initial, "flushed"]], `zero delta event ${q.cut} ${q.initial} ${q.missing}`);
    assert.deepEqual(b.events, a.events);
  }
  const q = ORDER.find((x) => x.missing && x.initial === 100 && x.cut === 52 && x.delta === -5);
  const a = detailed(q, false), b = detailed(q, true);
  const avail = (x) => x.boxes.map((z) => z.available_at_ms);
  assert.ok(avail(a).every((x) => Number.isFinite(x)));
  // Availability follows actual arrival order, not artificially equalized.
  assert.ok(avail(b).some((v, i) => v !== avail(a)[i]), "swapped arrival visibility must reflect real arrival");
  const againA = a.sh.finalizeSet(), againB = b.sh.finalizeSet();
  assert.equal(againA.status, "duplicate"); assert.equal(againB.status, "duplicate");
  assert.deepEqual(againA.candidates, []); assert.deepEqual(againB.candidates, []);
  assert.equal(againA.complete, a.complete); assert.equal(againB.complete, b.complete);
});


test("batch7_09 extension: missing IMU all 18 combinations behave like the expected ordered shape", () => {
  const rows = ORDER.filter((q) => q.missing);
  assert.equal(rows.length, 18);
  for (const q of rows) {
    const a = detailed(q, false, { missingChannel: "imu" });
    const b = detailed(q, true, { missingChannel: "imu" });
    const sig = (x) => x.boxes.map((y) => [y.box_index, y.status, y.segment_id, y.state]);
    assert.deepEqual(sig(b), sig(a), `missingIMU box ${q.cut} ${q.initial} ${q.delta}`);
    assert.deepEqual(b.events, a.events, `missingIMU event ${q.cut} ${q.initial} ${q.delta}`);
    assert.equal(a.watermark, b.watermark);
    if (q.delta === 0) {
      assert.deepEqual(a.events, [[5000 + ((q.initial > 0 || q.missing) ? 100 : 0) + q.initial, (q.cut + 3) * 100 + q.initial, "flushed"]]);
    } else {
      assert.deepEqual(a.events, [[5100 + q.initial, q.cut * 100 + q.initial, "interrupted"]]);
    }
  }
});

test("batch7_09 extension: wrap + first-packet missing combinations stay equal (EMG wrap and common wrap)", () => {
  for (const q of ORDER.filter((x) => x.missing)) {
    const n = Math.ceil((2 ** 32) / 50) - q.cut;
    const shifts = {
      emgWrap: [(2 ** 32 - q.cut * 50) >>> 0, 0, 0],
      commonWrap: [50 * n, 10 * n, 5 * n],
    };
    for (const [name, shift] of Object.entries(shifts)) {
      const a = detailed(q, false, { shift });
      const b = detailed(q, true, { shift });
      const sig = (x) => x.boxes.map((y) => [y.box_index, y.status, y.segment_id, y.state]);
      assert.deepEqual(sig(b), sig(a), `wrapMissing ${name} ${q.cut} ${q.initial} ${q.delta}`);
      assert.deepEqual(b.events, a.events, `wrapMissing ev ${name} ${q.cut} ${q.initial} ${q.delta}`);
      assert.equal(a.watermark, b.watermark);
    }
  }
});

test("batch7_09 extension: uncalibrated multi-source batch is refused with source_order_unresolvable", () => {
  const sh = new ShadowSession({ model, calibration: null });
  const b0 = decodeLine(lines[0]);
  delete b0.channels.imu; // only emg (+ optional flex), no complete common source block yet
  const r0 = sh.ingest.pushBlock(b0, { arrival_ms: 1000 });
  const b1 = decodeLine(lines[1]);
  delete b1.channels.emg; // imu only; never a block with both required channels
  const r1 = sh.ingest.pushBlock(b1, { arrival_ms: 1100 });
  assert.ok(r0.accepted.length > 0 && r1.accepted.length > 0);
  const combined = { accepted: [...r0.accepted, ...r1.accepted] };
  assert.equal(new Set(combined.accepted.map((c) => c.source_block_id)).size, 2);
  assert.throws(() => sh.detector.pushIngest(combined), (e) => e.code === "source_order_unresolvable");
  assert.ok(sh.detector._diagnostics.some((d) => d.includes("source_order_unresolvable")));
  // the refusal did not silently fabricate a box or candidate
  assert.equal(sh.detector.snapshot().watermark_ms, null);
  assert.equal(sh.detector.snapshot().candidate_seq, 0);
});
