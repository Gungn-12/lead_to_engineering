// A17 batch7_03 phase-1 regressions: A17.1 A17.2 A17.3a A17.3b A17.4.
// These are the stream.mjs counterexamples turned into assertions.

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { decodeLine, ShadowSession, loadModel } from "../src/index.mjs";
import { flexGate } from "../src/routing_7b.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const probe = spawnSync(process.execPath, ["reports/codex_review/batch7_03/stream.mjs"], {
  cwd: E, encoding: "utf8", timeout: 120000,
});
assert.equal(probe.status, 0, probe.stderr);
const S = JSON.parse(probe.stdout);
const events = (name) => S[name].deliveredCandidates.map((c) => [c.start_ms, c.end_ms, c.status]);

test("A17.1 ordered/reordered clock jump: equal candidate boundaries and no candidate across the gap", () => {
  assert.deepEqual(events("ordered"), events("reordered"));
  assert.ok(events("ordered").length >= 1);
  assert.ok(events("reordered").every(([a, b]) => !(a < 6100 && b > 5100)), "candidate must not cross [5100,6100)");
  assert.equal(S.ordered.stats.boxes, S.reordered.stats.boxes);
  assert.equal(S.ordered.final.watermark_ms, S.reordered.final.watermark_ms);
  assert.equal(S.reordered.final.complete, S.ordered.final.complete);
  assert.ok((S.reordered.final.gaps || []).length === 0, "clock jump is not a packet-loss gap record");
});

test("A17.2 non-required FLEX loss does not reset EMG+IMU: flex50 and flex72 identical to normal", () => {
  assert.equal(S.normal.stats.boxes, 75);
  for (const name of ["flex50", "flex72"]) {
    assert.equal(S[name].stats.boxes, 75, name);
    assert.deepEqual(S[name].repeatedBoxes, [], name);
    assert.equal(S[name].final.watermark_ms, 7500, name);
    assert.deepEqual(events(name), events("normal"), name);
    assert.equal(S[name].stats.candidates, S.normal.stats.candidates, name);
  }
});

test("A17.2 control: in the real 3-way emg_imu_flex mode, missing FLEX still degrades", () => {
  const lines = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8")).lines;
  const model = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu_flex"));
  const cal = { use_flex: true, flex_polarity: -1 };
  const run = (omit) => {
    const s = new ShadowSession({ model, calibration: cal });
    let n = 0;
    for (let j = 0; j < lines.length; j += 1) {
      const b = decodeLine(lines[j]);
      if (j === omit) delete b.channels.flex;
      const rec = s.processBlock(b, { arrivalMs: (j + 1) * 100 });
      n += rec.candidates.length;
    }
    const end = s.finalizeSet();
    n += end.candidates.length;
    return { s, end, n };
  };
  const a = run(50), b = run(72);
  assert.equal(a.s.mode, "emg_imu_flex");
  assert.equal(a.end.watermark_ms, 7500);
  assert.equal(a.s.stats.boxes, 74);
  assert.equal(a.n, 0);
  assert.equal(b.s.stats.boxes, 72);
  assert.equal(b.end.watermark_ms, null);
  assert.equal(b.n, 0);
  assert.equal(b.end.has_partial_bins, true);
  assert.equal(b.end.has_gaps, true);
  assert.equal(b.end.gap_count, 1);
});

test("A17.3a finalize pending candidate used for candidate delivery exactly once (0..53,55)", () => {
  assert.equal(S.lost54.stats.candidates, S.lost54.deliveredCandidates.length);
  assert.ok(S.lost54.deliveredCandidates.length > 0);
  assert.equal(S.lost54.repeat.candidates.length, 0);
});

test("A17.3b repeated finalizeSet keeps the same terminal complete/coverage state", () => {
  for (const name of ["activeEnd", "lost54", "normal"]) {
    const f = S[name].final, r = S[name].repeat;
    assert.equal(r.status, "duplicate", name);
    assert.equal(r.complete, f.complete, name);
    assert.equal(r.coverage_complete, f.coverage_complete, name);
    assert.equal(r.watermark_ms, f.watermark_ms, name);
    assert.deepEqual(r.candidates, [], name);
  }
  assert.equal(S.activeEnd.final.complete, false);
});

test("A17.3 finalize distinguishes confirmed gaps from partial bins", () => {
  const lines = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8")).lines;
  const model = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu_flex"));
  const s = new ShadowSession({ model, calibration: null });
  s.processBlock(lines[0], { arrivalMs: 100 });
  s.processBlock(lines[2], { arrivalMs: 300 });
  const end = s.finalizeSet();
  assert.equal(end.has_gaps, true);
  assert.equal(end.gap_count, 3);
  assert.equal(end.has_partial_bins, false);
  assert.equal(end.complete, true);
  assert.equal(end.coverage_complete, true);
  // the flags are independent: a confirmed gap does not mean a partial bin
  const t = new ShadowSession({ model, calibration: null });
  for (let i = 0; i < 55; i += 1) t.processBlock(lines[i], { arrivalMs: (i + 1) * 100 });
  const fe = t.finalizeSet();
  assert.equal(fe.has_gaps, false);
  assert.equal(fe.gap_count, 0);
  // 0..54 are 55 complete bins: no partial bin, but the active tail candidate
  // makes complete=false.  This is independent of has_gaps.
  assert.equal(fe.has_partial_bins, false);
  assert.equal(fe.coverage_complete, true);
  assert.equal(fe.complete, false);
});

test("A17.4 non-boolean FLEX gate is downgraded (not Boolean()-coerced); booleans unchanged", () => {
  const strict = flexGate({ use_flex: "false", flex_polarity: 1 });
  assert.equal(strict.use_flex, false);
  assert.equal(flexGate({ use_flex: true, flex_polarity: 1 }).use_flex, true);
  assert.equal(flexGate({ use_flex: false, flex_polarity: 1 }).use_flex, false);
  assert.equal(flexGate({ flex_gate: { use_flex: "true" }, flex_polarity: 1 }).use_flex, false);
  assert.equal(S.falseString.mode, S.falseBoolean.mode);
  assert.equal(S.falseString.mode, "emg_imu");
});
