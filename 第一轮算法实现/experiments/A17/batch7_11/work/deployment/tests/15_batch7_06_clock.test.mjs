// A17 batch7_06 Standards 1: clock offset/rollback must not lose a candidate when
// two adjacent blocks arrive reversed.  The 30-pair controlled matrix from the
// review is the source of truth; baseline ordered outputs are the non-loss control.

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { decodeLine, ShadowSession, loadModel } from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const probe = spawnSync(process.execPath, ["reports/codex_review/batch7_06/clock.mjs"], {
  cwd: E, encoding: "utf8", timeout: 180000,
});
assert.equal(probe.status, 0, probe.stderr);
const CLOCK = JSON.parse(probe.stdout);
const BASE = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/batch7_06/before/clock_before.json"), "utf8"));
assert.equal(CLOCK.length, 30);

test("batch7_06 all 30 pairs: reversed must equal ordered, and must not fix by dropping data", () => {
  for (const [i, row] of CLOCK.entries()) {
    assert.equal(row.ok, true, `pair ${i} cut=${row.cut} omit=${row.omit} delta=${row.delta}: ${JSON.stringify(row)}`);
    assert.deepEqual(row.reversed, row.ordered, `pair ${i}`);
    // Non-loss control: the previously correct in-order path must be unchanged
    // (same box count, tail boxes, candidate events, watermark and co/dt coverage).
    assert.deepEqual(row.ordered, BASE[i].ordered, `ordered baseline pair ${i}`);
    assert.ok(row.ordered.count > 0, `not both empty pair ${i}`);
  }
});

test("batch7_06 rollback -5ms retains [5000,5100) interrupted candidate in both orders", () => {
  const row = CLOCK.find((r) => r.cut === 51 && r.omit === null && r.delta === -5);
  assert.deepEqual(row.ordered.events, [[5000, 5100, "interrupted"]]);
  assert.deepEqual(row.reversed.events, [[5000, 5100, "interrupted"]]);
  assert.equal(row.ordered.count, row.reversed.count);
  assert.equal(row.ordered.watermark, 5295);
  assert.equal(row.reversed.watermark, 5295);
  // positive controls stay as before
  const zero = CLOCK.find((r) => r.cut === 51 && r.omit === null && r.delta === 0);
  const plus = CLOCK.find((r) => r.cut === 51 && r.omit === null && r.delta === 1000);
  assert.deepEqual(zero.ordered.events, [[5000, 5300, "flushed"]]);
  assert.deepEqual(plus.ordered.events, [[5000, 5100, "interrupted"]]);
});

test("batch7_06 all negative rollback groups of cut7/cut51, with and without EMG/IMU loss, are now equal", () => {
  const neg = CLOCK.filter((r) => r.delta < 0);
  assert.equal(neg.length, 18);
  assert.ok(neg.every((r) => r.ok && JSON.stringify(r.ordered) === JSON.stringify(r.reversed)));
  assert.ok(neg.every((r) => r.ordered.count === r.reversed.count));
  assert.ok(neg.every((r) => r.ordered.watermark === r.reversed.watermark));
  for (const cut of [7, 51]) for (const omit of [null, "emg", "imu"]) for (const delta of [-5, -100, -cut * 100]) {
    const r = CLOCK.find((x) => x.cut === cut && x.omit === omit && x.delta === delta);
    assert.ok(r && r.ok, `missing/equal cut=${cut} omit=${omit} delta=${delta}`);
  }
});


function detailed(cut, delta, rev) {
  const lines = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8")).lines;
  const model = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu_flex"));
  const sh = new ShadowSession({ model, calibration: null });
  const boxes = [], candidates = [];
  const order = Array.from({ length: cut + 2 }, (_, i) => i);
  if (rev) [order[cut - 1], order[cut]] = [cut, cut - 1];
  for (const [i, j] of order.entries()) {
    const b = decodeLine(lines[j]);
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

test("batch7_06 -5ms rollback preserves real arrival-based availability and finalize idempotence", () => {
  const a = detailed(51, -5, false), b = detailed(51, -5, true);
  const view = (x) => x.boxes.map((b) => [b.box_index, b.status, b.segment_id]);
  assert.deepEqual(view(a), view(b));
  assert.deepEqual(a.candidates.map((c) => [c.start_ms, c.end_ms, c.status]),
                   b.candidates.map((c) => [c.start_ms, c.end_ms, c.status]));
  assert.equal(a.end.watermark_ms, 5295);
  assert.equal(b.end.watermark_ms, 5295);
  const a50 = a.boxes.find((x) => x.box_index === 50);
  const b50 = b.boxes.find((x) => x.box_index === 50);
  // block 50 arrived in-order at i50 vs queued one step later at i51; available_at_ms
  // is a real arrival-derived timestamp and must not be artificially equalized.
  assert.equal(a50.available_at_ms, 6100);
  assert.equal(b50.available_at_ms, 6200);
  assert.equal(a50.status, "closed");
  assert.equal(b50.status, "closed");
  const againA = a.sh.finalizeSet(), againB = b.sh.finalizeSet();
  assert.equal(againA.status, "duplicate");
  assert.equal(againB.status, "duplicate");
  assert.deepEqual(againA.candidates, []);
  assert.deepEqual(againB.candidates, []);
  assert.equal(againA.complete, a.end.complete);
  assert.equal(againB.complete, b.end.complete);
});
