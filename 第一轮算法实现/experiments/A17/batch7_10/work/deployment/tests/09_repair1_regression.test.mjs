// A17 第七批返修第一轮 · independent regression assertions for Codex review S1–S4.
// These are the counterexamples from reports/codex_review/batch7_01/probes.mjs,
// turned into assertions against the repaired implementation.  No production
// takeover is enabled; the only takeover test uses a testOnly fixture.

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  RuntimeModeController,
  A17_MODES,
  ShadowSession,
  IngestState,
  decodeLine,
  loadModel,
  routePaths,
} from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const stream = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8"));
const blocks = stream.lines.map((line) => decodeLine(line));
const flexModel = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu_flex"));
const emgImuModel = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu"));
const SIM01 = path.resolve(
  E, "../05_训练数据与评估/五动作成品数据与评估/成品输出/curl/SIM01/device_reencoded.log",
);

function fixtureOutlets() {
  const calls = { repetition: 0, feedback: 0, readOldSession: 0 };
  const old = { session_id: "old", feedback: [{ id: "old-fb" }] };
  return {
    calls,
    outlets: {
      emitRepetition() { calls.repetition += 1; },
      emitFeedback() { calls.feedback += 1; },
      readOldSession(sid) { calls.readOldSession += 1; return sid === "old" ? JSON.parse(JSON.stringify(old)) : null; },
    },
  };
}

// ---------------------------------------------------------------- S1
test("S1: non-empty Set qualification is rejected outside testOnly (was: entered takeover)", () => {
  const oldExploit = new Set(["probe"]);
  assert.throws(
    () => new RuntimeModeController({ qualifiedPaths: oldExploit }),
    (e) => e.code === "A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN",
  );
  // legacy `.length` bypass style object with a truthful iterator too
  const sneaky = { length: 0, [Symbol.iterator]: function* () { yield "probe"; } };
  assert.throws(
    () => new RuntimeModeController({ qualifiedPaths: sneaky }),
    (e) => e.code === "A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN",
  );
  const c = new RuntimeModeController();
  assert.deepEqual(c.status().qualified_paths, []);
  assert.equal(typeof c.qualifiedPaths.add, "undefined"); // no mutable Set
  assert.throws(() => c.qualifiedPaths.push("probe")); // frozen copy
  const view = c.status().qualified_paths;
  view.push("probe");
  assert.deepEqual(c.status().qualified_paths, []);
  c.enableShadow();
  assert.throws(
    () => c.requestTakeover({ path: "probe", explicit: true }),
    (e) => e.code === "A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH",
  );
  assert.equal(c.mode, A17_MODES.SHADOW);
});

test("S1: production controller rejects a qualification-looking object before any switch", () => {
  assert.throws(
    () => new RuntimeModeController({ qualifiedPaths: { qualified_paths: ["probe"] } }),
    (e) => e.code === "A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN",
  );
  const c = new RuntimeModeController({ testOnly: false, qualifiedPaths: [] });
  assert.equal(c.testOnly, false);
  assert.equal(c.status().qualified_paths.length, 0);
});

// ---------------------------------------------------------------- S2
test("S2: repeated testOnly takeover is rejected, previousMode preserved, one rollback stops both outlets", () => {
  const { calls, outlets } = fixtureOutlets();
  const c = new RuntimeModeController({ qualifiedPaths: ["fixture:probe"], testOnly: true, outlets });
  c.enableShadow();
  c.requestTakeover({ path: "fixture:probe", explicit: true });
  assert.equal(c.mode, A17_MODES.TAKEOVER);
  assert.equal(c.status().previous_mode, A17_MODES.SHADOW);
  const again = (() => { try { c.requestTakeover({ path: "fixture:probe", explicit: true }); return null; } catch (e) { return e.code; } })();
  assert.equal(again, "A17_TAKEOVER_ALREADY_ACTIVE");
  assert.equal(c.status().previous_mode, A17_MODES.SHADOW);
  assert.equal(c.mode, A17_MODES.TAKEOVER); // rejected request changed nothing
  const rb = c.rollback("one");
  assert.equal(rb.mode, A17_MODES.SHADOW);
  assert.equal(c.mode, A17_MODES.SHADOW);
  const fb = c.emitFeedback({ id: "must-not-send" });
  const rep = c.emitRepetition({ id: "must-not-send" });
  assert.equal(fb.emitted, false);
  assert.equal(rep.emitted, false);
  assert.equal(calls.feedback, 0);
  assert.equal(calls.repetition, 0);
  assert.equal(c.status().outlet_calls.feedback, 0);
  assert.equal(c.status().outlet_calls.repetition, 0);
});

// ---------------------------------------------------------------- S3
test("S3: uncalibrated FLEX gate selects allowed emg_imu model instead of processing supplied flex model", () => {
  const s = new ShadowSession({ model: flexModel, calibration: null });
  assert.equal(routePaths(null).primary, "emg_imu");
  assert.equal(s.route.primary, "emg_imu");
  assert.equal(s.mode, "emg_imu");
  assert.equal(s.flexPolarity, 1);
  assert.equal(path.basename(s.model.bundleDir), "a08_causal_streaming_emg_imu");
  assert.equal(s.modelSource, "sibling");
  for (const [i, line] of stream.lines.entries()) s.processBlock(line, { arrivalMs: (i + 1) * 100 });
  assert.equal(s.stats.boxes, 75);
  assert.equal(s.stats.candidates, 1);
  assert.equal(s.stats.ledgerWrites, 0);
  assert.equal(s.stats.audioCalls, 0);
});

test("S3: explicit negative flexPolarity is passed to the detector; gate-open without polarity is rejected", () => {
  const s = new ShadowSession({ model: flexModel, calibration: { use_flex: true }, flexPolarity: -1 });
  assert.equal(routePaths({ use_flex: true }).primary, "emg_imu_flex");
  assert.equal(s.mode, "emg_imu_flex");
  assert.equal(s.flexPolarity, -1);
  assert.equal(s.detector.flexPolarity, -1);
  assert.equal(s.detector.snapshot().flex_polarity, -1);
  for (const [i, line] of stream.lines.entries()) s.processBlock(line, { arrivalMs: (i + 1) * 100 });
  assert.equal(s.stats.boxes, 75);
  assert.throws(
    () => new ShadowSession({ model: flexModel, calibration: { use_flex: true } }),
    (e) => e.code === "A17_FLEX_POLARITY_REQUIRED",
  );
  assert.throws(
    () => new ShadowSession({ model: flexModel, calibration: { use_flex: true }, flexPolarity: 0 }),
    (e) => e.code === "A17_FLEX_POLARITY_INVALID",
  );
});

test("S3: switchPath re-runs the calibration gate, uses allowed model and resets detector state", () => {
  const s = new ShadowSession({ model: emgImuModel, calibration: null });
  for (let i = 0; i < 30; i += 1) s.processBlock(stream.lines[i], { arrivalMs: (i + 1) * 100 });
  assert.ok(s.detector.snapshot().next_box_index > 0);
  const sw = s.switchPath({ calibration: { use_flex: true, flex_polarity: -1 } });
  assert.equal(sw.from_mode, "emg_imu");
  assert.equal(sw.to_mode, "emg_imu_flex");
  assert.equal(s.mode, "emg_imu_flex");
  assert.equal(s.flexPolarity, -1);
  assert.equal(s.detector.flexPolarity, -1);
  assert.equal(s.detector.snapshot().next_box_index, 0);
  assert.equal(s.detector.snapshot().candidate_seq, 0);
  assert.equal(s.switches.length, 1);
  // switching back through a closed gate must not keep the flex path
  const back = s.switchPath({ calibration: null, flexPolarity: 1 });
  assert.equal(back.to_mode, "emg_imu");
  assert.equal(s.mode, "emg_imu");
  assert.equal(s.flexPolarity, 1);
  assert.equal(s.detector.snapshot().next_box_index, 0);
  assert.equal(s.switches.length, 2);
});

// ---------------------------------------------------------------- S4
test("S4: after a gap the recovered continuity starts at the actually received block time, absent box is not closed", () => {
  const s = new IngestState({ session_id: "audit" });
  s.pushBlock(blocks[0], { arrival_ms: 100 });
  s.pushBlock(blocks[2], { arrival_ms: 300 });
  s.expirePending(300);
  const absent = s.boxClosure(100, 200, ["emg"]);
  assert.equal(absent.closed, false);
  assert.equal(absent.reason, "residual_box");
  const recovered = s.boxClosure(200, 300, ["emg"]);
  assert.equal(recovered.closed, true);
  assert.equal(recovered.reason, "closed");
  assert.equal(s.currentCoverage("emg").coverage_right_ms, 300);
});

test("S4: clock jump rebuilds coverage grid from the jumped block t0; right boundary is 1200 not 200", () => {
  const j = new IngestState({ session_id: "audit" });
  j.pushBlock(blocks[0], { arrival_ms: 100 });
  const later = structuredClone(blocks[1]);
  later.t0_us += 1_000_000;
  for (const ch of Object.values(later.channels)) ch.t0_us += 1_000_000;
  const moved = j.pushBlock(later, { arrival_ms: 1200 });
  assert.equal(moved.accepted.length, 3);
  for (const c of moved.accepted) {
    assert.equal(c.t_session_ms[0], 1100);
    assert.equal(c.coverage_right_ms, 1200);
    assert.ok(c.t_session_ms.at(-1) < 1200);
  }
  assert.equal(j.currentCoverage("emg").coverage_right_ms, 1200);
  assert.equal(j.currentCoverage("imu").coverage_right_ms, 1200);
  assert.equal(j.currentCoverage("flex").coverage_right_ms, 1200);
});

test("S4: 80 ms normal vs one dropped packet — closure keeps the lost box open and does not fill it", (t) => {
  if (!fs.existsSync(SIM01)) return t.skip("real SIM01 80 ms stream not present");
  const lines = fs.readFileSync(SIM01, "utf8").trim().split(/\r?\n/);
  const run = (dropIndex) => {
    const s = new ShadowSession({ model: emgImuModel });
    for (let i = 0; i < lines.length; i += 1) {
      if (i === dropIndex) continue;
      s.processBlock(lines[i], { arrivalMs: (i + 1) * 80 });
    }
    const fin = s.finalizeSet();
    return { s, fin };
  };
  const normal = run(-1);
  const lost = run(100);
  assert.equal(normal.s.stats.boxes, 3600);
  assert.equal(lost.s.stats.boxes, 3599);
  assert.equal(normal.fin.watermark_ms, 360000);
  assert.equal(lost.fin.watermark_ms, 360000);
  assert.equal(normal.fin.coverage_complete, true);
  assert.equal(lost.fin.coverage_complete, true);
  assert.equal(normal.s.ingest.boxClosure(8000, 8080, ["emg", "imu"]).closed, true);
  assert.equal(lost.s.ingest.boxClosure(8000, 8080, ["emg", "imu"]).closed, false);
  assert.equal(lost.s.ingest.boxClosure(8000, 8080, ["emg", "imu"]).reason, "residual_box");
  assert.equal(lost.s.ingest.snapshot().n_gaps, 3);
  assert.equal(normal.s.ingest.snapshot().n_gaps, 0);
  assert.equal(normal.s.stats.ledgerWrites + normal.s.stats.countWrites + normal.s.stats.promptWrites + normal.s.stats.audioCalls, 0);
  assert.equal(lost.s.stats.ledgerWrites + lost.s.stats.countWrites + lost.s.stats.promptWrites + lost.s.stats.audioCalls, 0);
});
