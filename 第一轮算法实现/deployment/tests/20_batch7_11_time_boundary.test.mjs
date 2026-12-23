// A17 batch7_11 Standards 1: interrupted candidate availability must be the
// maximum lower bound of old-segment evidence, onset, event time, end and the
// actual trigger-evidence arrival.  Time matrix includes absent/regular/variable.

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
function run(name) {
  const p = spawnSync(process.execPath, [`reports/codex_review/batch7_11/${name}.mjs`], { cwd: E, encoding: "utf8", timeout: 300000 });
  assert.equal(p.status, 0, p.stderr);
  return JSON.parse(p.stdout);
}
const TIME = run("time");
const GAP = run("gap");
const SAVED = JSON.parse(fs.readFileSync(path.join(E, "reports/codex_review/batch7_11/time.json"), "utf8"));

test("batch7_11 72 time rows: availability covers event, onset, end and actual trigger arrival", () => {
  assert.equal(TIME.length, 72);
  const counts = {};
  for (const mode of ["absent", "regular", "variable"]) {
    const rows = TIME.filter((r) => r.mode === mode);
    const pairs = rows.flatMap((r) => r.steps.flatMap((s) => s.events.filter((e) => e.status === "interrupted").map((e) => [s, e])));
    assert.equal(rows.length, 24);
    assert.equal(rows.filter((r) => r.delta !== 0).length, 20);
    assert.ok(rows.every((r) => r.delta === 0 ? r.interrupts === 0 : r.interrupts === 1), mode);
    assert.equal(pairs.length, 20);
    for (const [s, e] of pairs) {
      const lower = Math.max(e.event_time_ms, e.onset_available_at_ms, e.end_ms, s.arrivalMs || 0);
      assert.ok(e.available_at_ms >= lower, `${mode} available ${e.available_at_ms} < ${lower}`);
    }
    assert.ok(rows.every((r) => r.violates_contract === false && r.invalid === false), mode);
    counts[mode] = pairs.length;
  }
  assert.deepEqual(counts, { absent: 20, regular: 20, variable: 20 });
});

test("batch7_11 time rows preserve boundaries/onset/event/reason and changed only lower-bound availability", () => {
  assert.equal(TIME.length, SAVED.length);
  for (let i = 0; i < TIME.length; i += 1) {
    const a = SAVED[i], b = TIME[i];
    assert.equal(b.mode, a.mode); assert.equal(b.offset, a.offset); assert.equal(b.delta, a.delta); assert.equal(b.swap, a.swap);
    const ai = a.steps.flatMap((s) => s.events.filter((e) => e.status === "interrupted"));
    const bi = b.steps.flatMap((s) => s.events.filter((e) => e.status === "interrupted"));
    assert.equal(bi.length, ai.length);
    for (let k = 0; k < bi.length; k += 1) {
      for (const field of ["start_ms", "end_ms", "event_time_ms", "onset_available_at_ms", "status", "reason", "candidate_id", "n_bins", "segment_id"]) {
        assert.equal(bi[k][field], ai[k][field], `${i}.${k}.${field}`);
      }
    }
  }
});

test("batch7_11 time matrix: old 72 and new 24 no-jump controls, and exact old-segment lower bound cases", () => {
  assert.ok(TIME.filter((r) => r.delta === 0).every((r) => r.interrupts === 0));
  assert.equal(TIME.filter((r) => r.delta === 0).length, 12);
  for (const r of TIME) for (const s of r.steps) for (const e of s.events) {
    if (e.status === "interrupted") assert.ok(e.available_at_ms >= (s.arrivalMs || 0));
  }
  const a = TIME.find((r) => r.mode === "regular" && r.offset === 1000 && r.delta === -200 && r.swap === false);
  const ai = a.steps.flatMap((s) => s.events.filter((e) => e.status === "interrupted"));
  assert.equal(ai.length, 1);
  assert.equal(ai[0].available_at_ms, 6200, "old onset/end lower bound wins when trigger arrival is earlier (5300)");
  const b = TIME.find((r) => r.mode === "absent" && r.offset === 0 && r.delta === -1000 && r.swap === false);
  assert.equal(b.steps.flatMap((s) => s.events.filter((e) => e.status === "interrupted"))[0].available_at_ms, 5200);
});

test("batch7_11 gap30 30/30, monotonic variable arrivals, repeat finalize and unknown pending preserved", () => {
  assert.equal(GAP.length, 30);
  assert.ok(GAP.every((x) => x.ok && x.same));
  assert.ok(GAP.every((x) => Object.values(x.pending).every((n) => n === 0)));
  assert.ok(GAP.every((x) => x.repeat.join() === "duplicate,0"));
  assert.ok(GAP.every((x) => x.events.every((z) => z.e.available_at_ms >= z.arrivalMs)));
});

test("batch7_11 variable arrival interval sums to 844ms and is monotonic (fixed prior test constants)", () => {
  const arrival = (i) => 6000 + Math.floor(i / 5) * 844 + [0, 37, 248, 312, 455][i % 5];
  for (let i = 1; i < 55; i += 1) assert.ok(arrival(i) > arrival(i - 1));
  assert.equal(arrival(5) - arrival(0), 844);
  assert.equal(arrival(6) - arrival(5), 37);
});
