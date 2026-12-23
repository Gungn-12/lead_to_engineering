// A17 batch7_10 Standards 1-2: pending release across u32 wrap, and the
// visibility time of an interrupted candidate (must cover the evidence arrival).

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { decodeLine, ShadowSession, loadModel } from "../src/index.mjs";
import { crc16Ccitt } from "../src/smb1.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const D = path.join(E, "experiments/A17/batch7_10");
const lines = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8")).lines;
const model = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu_flex"));
const run = (cmd, args) => {
  const p = spawnSync(cmd, args, { cwd: E, encoding: "utf8", timeout: 240000 });
  assert.equal(p.status, 0, p.stderr);
  return JSON.parse(p.stdout);
};
const WRAP = run(process.execPath, ["reports/codex_review/batch7_10/standards/wrap.mjs"]);
const VIS = run(process.execPath, ["reports/codex_review/batch7_10/standards/visibility.mjs"]);
const BEFOREV = JSON.parse(fs.readFileSync(path.join(D, "before/visibility_before.json"), "utf8"));

function shiftedLine(j, shift) {
  let b = Buffer.from(lines[j].trim().slice(5), "base64");
  for (const [index, pos] of [16, 20, 24].entries()) b.writeUInt32LE((b.readUInt32LE(pos) + shift[index]) >>> 0, pos);
  b.writeUInt16LE(crc16Ccitt(b, b.length - 2), b.length - 2);
  return "SMB1:" + b.toString("base64");
}

function wrapOne(shift, order) {
  const sh = new ShadowSession({ model, calibration: null });
  for (const [i, j] of order.entries()) sh.processBlock(shiftedLine(j, shift), { arrivalMs: 2500 + (i + 1) * 100 });
  const pendingBeforeFinalize = sh.ingest.snapshot().n_pending;
  const end = sh.finalizeSet();
  const again = sh.finalizeSet();
  const cov = Object.fromEntries(["emg", "imu", "flex"].map((c) => [c, sh.ingest.currentCoverage(c)?.coverage_right_ms]));
  return { shift, order, pendingBeforeFinalize, watermark: end.watermark_ms, coverage: cov,
    gaps: sh.ingest.gaps.map((g) => [g.channel, g.start_ms, g.end_ms, g.start_sample_index, g.end_sample_index]),
    remaining: end.ingest_pending_remaining, repeatStatus: again.status, repeatCandidates: again.candidates.length };
}

function wrapOk(x) {
  const mark = (Math.max(...x.order) + 1) * 100;
  const wantGaps = x.order.includes(1) ? [] : [["emg", 100, 200, 50, 100], ["imu", 100, 200, 10, 20], ["flex", 100, 200, 5, 10]];
  return x.watermark === mark
    && x.coverage.emg === mark && x.coverage.imu === mark && x.coverage.flex === mark
    && x.gaps.length === wantGaps.length
    && x.gaps.every((g, i) => JSON.stringify(g) === JSON.stringify(wantGaps[i]))
    && Object.values(x.remaining).every((n) => n === 0);
}

test("batch7_10 all 12 wrap pairs: u32 nearest pending selection restores complete gaps and watermarks", () => {
  assert.equal(WRAP.length, 12);
  const base = WRAP.filter((x) => !x.shift.some((v) => v !== 0));
  assert.ok(base.length === 4);
  assert.ok(WRAP.every((x) => wrapOk(x)), "all 12 wrap cases ok");
  const changed = WRAP.filter((x) => x.shift.some((v) => v !== 0) && !x.order.includes(1));
  assert.ok(changed.length === 6);
  for (const x of changed) {
    assert.deepEqual(x.gaps, WRAP[0].gaps, `no fake giant gap for ${JSON.stringify(x.order)} ${JSON.stringify(x.shift)}`);
    assert.deepEqual(x.watermark, (Math.max(...x.order) + 1) * 100);
  }
  assert.ok(WRAP.filter((x) => x.order.includes(1)).every((x) => x.gaps.length === 0));
});

test("batch7_10 single-channel IMU/FLEX wrap, pending end clear and repeat finalize", () => {
  const cases = [
    [0, (2 ** 32 - 30) >>> 0, 0],
    [0, 0, (2 ** 32 - 15) >>> 0],
  ];
  for (const shift of cases) for (const order of [[0, 2, 3], [0, 2, 3, 4, 5], [0, 2, 3, 4, 5, 6], [0, 2, 3, 1]]) {
    const x = wrapOne(shift, order);
    assert.equal(wrapOk(x), true, `single wrap ${JSON.stringify(shift)} ${JSON.stringify(order)}`);
    assert.equal(x.repeatStatus, "duplicate");
    assert.equal(x.repeatCandidates, 0);
    if (order.length === 3) assert.deepEqual(x.pendingBeforeFinalize, { emg: 2, imu: 2, flex: 2 });
    else assert.deepEqual(x.pendingBeforeFinalize, { emg: 0, imu: 0, flex: 0 });
  }
});

function interrupts(rows) {
  const out = [];
  for (const [i, x] of rows.entries()) for (const s of x.steps) for (const e of s.events) if (e.status === "interrupted") out.push([i, s, e]);
  return out;
}

test("batch7_10 visibility: every interrupted candidate is available only at its triggering arrival", () => {
  assert.equal(VIS.length, 72);
  const all = interrupts(VIS);
  assert.equal(all.length, 48);
  assert.ok(all.every(([, s, e]) => e.available_at_ms >= s.arrivalMs), "no candidate available before trigger arrival");
  assert.ok(VIS.filter((x) => x.delta !== 0).every((x) => x.steps.some((s) => s.events.some((e) => e.status === "interrupted" && e.available_at_ms >= s.arrivalMs))));
  assert.ok(VIS.filter((x) => x.delta === 0).every((x) => !x.steps.some((s) => s.events.length)));
});

test("batch7_10 visibility preserves physical boundaries, event_time, onset time and trigger reason", () => {
  assert.equal(VIS.length, BEFOREV.length);
  for (let i = 0; i < VIS.length; i += 1) {
    const a = BEFOREV[i], b = VIS[i];
    assert.equal(b.swap, a.swap); assert.equal(b.delta, a.delta); assert.equal(b.cut, a.cut);
    const bi = interrupts([a]), ci = interrupts([b]);
    assert.equal(ci.length, bi.length);
    for (let k = 0; k < ci.length; k += 1) {
      const [, sBefore, eBefore] = bi[k], [, sAfter, eAfter] = ci[k];
      assert.equal(eAfter.start_ms, eBefore.start_ms);
      assert.equal(eAfter.end_ms, eBefore.end_ms);
      assert.equal(eAfter.event_time_ms, eBefore.event_time_ms);
      assert.equal(eAfter.onset_available_at_ms, eBefore.onset_available_at_ms);
      assert.equal(eAfter.reason, eBefore.reason);
      assert.equal(eAfter.status, "interrupted");
      assert.equal(eAfter.event_time_ms, eAfter.start_ms);
      assert.ok(eAfter.available_at_ms >= sAfter.arrivalMs, `availability before trigger at row ${i}`);
    }
  }
});

function customVisibility(arrival) {
  const sh = new ShadowSession({ model, calibration: null });
  const out = [];
  const cut = 52, initial = 100, delta = -5;
  const order = Array.from({ length: cut + 3 }, (_, i) => i);
  for (const [i, j] of order.entries()) {
    let b = Buffer.from(lines[j].trim().slice(5), "base64");
    if (j === 0) { b[1] &= ~1; b.writeUInt16LE(0, 2); b = Buffer.concat([b.subarray(0, 48), b.subarray(248)]); }
    b.writeBigUInt64LE(b.readBigUInt64LE(28) + BigInt((j > 0 ? initial : 0) * 1000 + (j >= cut ? delta * 1000 : 0)), 28);
    b.writeUInt16LE(crc16Ccitt(b, b.length - 2), b.length - 2);
    const rec = sh.processBlock("SMB1:" + b.toString("base64"), { arrivalMs: arrival(i) });
    for (const e of rec.candidates) if (e.status === "interrupted") out.push({ arrivalMs: arrival(i), available: e.available_at_ms, start: e.start_ms, end: e.end_ms });
  }
  return out;
}

test("batch7_10 visibility is not a fixed +100ms: different arrival intervals gate each candidate", () => {
  const gaps = [37, 211, 64, 143, 389];
  const cycle = gaps.reduce((a, b) => a + b, 0);
  assert.equal(cycle, 844);
  const arrival = (i) => 6000 + Math.floor(i / 5) * cycle + gaps.slice(0, i % 5).reduce((a, b) => a + b, 0);
  const values = Array.from({ length: 55 }, (_, i) => arrival(i));
  for (let i = 1; i < values.length; i += 1) {
    assert.ok(values[i] > values[i - 1], `arrival monotonic at ${i}`);
    assert.equal(values[i] - values[i - 1], gaps[(i - 1) % gaps.length], `real interval at ${i}`);
  }
  const got = customVisibility(arrival);
  assert.equal(got.length, 1);
  assert.equal(got[0].available, got[0].arrivalMs);
  assert.ok(got[0].available >= got[0].arrivalMs);
  assert.ok(got[0].end - got[0].start === 100);
});
