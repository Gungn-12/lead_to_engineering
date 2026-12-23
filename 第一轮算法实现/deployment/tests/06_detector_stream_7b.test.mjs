// A17 7B · streaming detector + shadow replay parity on the fixed SMB1 stream.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import {
  loadModel,
  ShadowSession,
  runShadowReplay,
  DetectorState,
  configureShadowRuntime,
  processBlock,
  finalizeSet,
  resetShadowRuntime,
} from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const stream = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8"));
const ref = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/python_reference_7b.v1.json"), "utf8"));
const modelPath = path.join(E, "models/bundles/a08_causal_streaming_emg_imu");

function goldenRun() {
  return runShadowReplay(stream.lines, {
    model: loadModel(modelPath),
    sessionId: stream.session_id,
    sourceIds: stream.source_ids,
    arrivalAt: (i) => (i + 1) * 100,
  });
}

test("shadow replay: 75 raw SMB1 lines -> 75 boxes, 1 completed candidate, read-only counters zero", () => {
  const { session, records, final } = goldenRun();
  assert.equal(records.length, 75);
  assert.equal(records.every((r) => r.status === "ok" && r.ingest_status === "accepted"), true);
  assert.equal(records.flatMap((r) => r.boxes).length, 75);
  assert.equal(records.flatMap((r) => r.candidates).length, 1);
  assert.equal(records[57].candidates.length, 1);
  assert.equal(final.status, "finalized");
  assert.equal(final.complete, true);
  assert.equal(final.coverage_complete, true);
  assert.equal(final.candidates.length, 0);
  const stats = session.stats;
  assert.equal(stats.blocksDecoded, 75);
  assert.equal(stats.boxes, 75);
  assert.equal(stats.candidates, 1);
  assert.equal(stats.decodeErrors, 0);
  assert.equal(stats.ledgerWrites, 0);
  assert.equal(stats.countWrites, 0);
  assert.equal(stats.promptWrites, 0);
  assert.equal(stats.audioCalls, 0);
  const snap = session.snapshot();
  assert.equal(snap.runtime_mode, "shadow");
  assert.equal(snap.read_only, true);
  assert.equal(snap.finalized, true);
});

test("detector steps equal the Python shadow reference (states, watermarks, boxes, candidate)", () => {
  const { records, final } = goldenRun();
  assert.deepEqual(records.map((r) => r.state), ref.detector.steps.map((s) => s.state));
  assert.deepEqual(records.map((r) => r.watermark_ms), ref.detector.steps.map((s) => s.watermark_ms));
  assert.deepEqual(records.map((r) => r.available_at_ms), ref.detector.steps.map((s) => s.available_at_ms));
  assert.deepEqual(records.flatMap((r) => r.boxes), ref.detector.boxes);
  assert.deepEqual(records.flatMap((r) => r.candidates), ref.detector.candidates);
  assert.equal(final.complete, ref.detector.flush.complete);
  assert.equal(final.coverage_complete, ref.detector.flush.coverage_complete);
  assert.equal(final.state, ref.detector.flush.state);
});

test("box 49 is rest_reference_ready, box 50 enters active; candidate [5000,5700)", () => {
  const { records, final } = goldenRun();
  const boxes = records.flatMap((r) => r.boxes);
  assert.equal(boxes[48].reason, "rest_reference_learning");
  assert.equal(boxes[49].reason, "rest_reference_ready");
  assert.equal(boxes[49].state, "warmup");
  assert.equal(boxes[50].state, "active");
  assert.equal(boxes[50].reason, "enter_confirmed");
  assert.equal(boxes[50].probability, 0.6856902356902358);
  assert.equal(boxes[57].reason, "exit_confirmed");
  assert.equal(boxes[57].state, "rest");
  const cand = records.flatMap((r) => r.candidates)[0];
  assert.equal(cand.candidate_id, "a08:emg_imu:a17-7b-demo:c1");
  assert.equal(cand.start_ms, 5000);
  assert.equal(cand.end_ms, 5700);
  assert.equal(cand.status, "closed");
  assert.equal(cand.complete, true);
  assert.equal(cand.reason, "hysteresis_exit_confirmed");
  assert.equal(cand.available_at_ms, 5800);
  assert.equal(cand.onset_available_at_ms, 5100);
  assert.equal(cand.n_bins, 7);
  assert.deepEqual(cand.source_ids, ["arm-ring-1"]);
  assert.equal(final.complete, true);
});

test("truncated stream (55 bins): flush emits a non-complete tail candidate without inventing future bins", () => {
  const s = new ShadowSession({
    model: loadModel(modelPath),
    sessionId: stream.session_id,
    sourceIds: stream.source_ids,
  });
  for (let i = 0; i < 55; i += 1) s.processBlock(stream.lines[i], { arrivalMs: (i + 1) * 100 });
  const fin = s.finalizeSet();
  assert.equal(fin.status, "finalized");
  assert.equal(fin.complete, false);
  assert.equal(fin.candidates.length, 1);
  assert.equal(fin.candidates[0].start_ms, 5000);
  assert.equal(fin.candidates[0].end_ms, 5500);
  assert.equal(fin.candidates[0].status, "flushed");
  assert.equal(fin.candidates[0].complete, false);
  assert.equal(fin.candidates[0].reason, "stream_flushed_before_exit_confirmation");
  assert.equal(s.stats.boxes, 55);
  // finalized session refuses further blocks; duplicate finalizeSet is harmless
  assert.throws(() => s.processBlock(stream.lines[55], { arrivalMs: 5600 }), (e) => e.code === "shadow_set_finalized");
  const again = s.finalizeSet();
  assert.equal(again.status, "duplicate");
});

test("streaming hysteresis boundary: p==enter enters; p==exit holds; p<exit exits; confirm_frames=2 needs 2 frames", () => {
  const m = loadModel(modelPath); // emg_imu thresholds: enter 0.6, exit 0.3, confirm_frames 1
  assert.equal(m.manifest.model.thresholds.enter, 0.6);
  assert.equal(m.manifest.model.thresholds.exit, 0.3);
  assert.equal(m.manifest.model.thresholds.confirm_frames, 1);
  const ds = new DetectorState({ mode: "emg_imu", model: m, sessionId: "s" });
  assert.deepEqual(ds._updateMachine(0, 0.6), ["active", "enter_confirmed"]); // p == enter enters
  assert.deepEqual(ds._updateMachine(1, 0.3), ["active", null]);            // p == exit holds
  assert.deepEqual(ds._updateMachine(2, 0.2999999999999999), ["rest", "exit_confirmed"]);
  assert.equal(ds._currentCandidates.length, 1);
  assert.equal(ds._currentCandidates[0].status, "closed");
  assert.equal(ds._currentCandidates[0].complete, true);
  assert.equal(ds._currentCandidates[0].start_ms, 0);
  assert.equal(ds._currentCandidates[0].end_ms, 200);

  const m2 = loadModel(modelPath);
  m2.manifest.model.thresholds.confirm_frames = 2; // in-memory copy only for the boundary test
  const ds2 = new DetectorState({ mode: "emg_imu", model: m2, sessionId: "s" });
  assert.deepEqual(ds2._updateMachine(0, 0.6), ["prep", null]);
  assert.deepEqual(ds2._updateMachine(1, 0.6), ["active", "enter_confirmed"]);
  assert.deepEqual(ds2._updateMachine(2, 0.3), ["active", null]);
  assert.deepEqual(ds2._updateMachine(3, 0.3), ["active", null]);
  assert.deepEqual(ds2._updateMachine(4, 0.2999999999999999), ["active", null]);
  assert.deepEqual(ds2._updateMachine(5, 0.2999999999999999), ["rest", "exit_confirmed"]);
});

test("contract names: processBlock/finalizeSet need explicit shadow runtime configuration", () => {
  resetShadowRuntime();
  assert.throws(() => processBlock("SMB1:xx"), (e) => e.code === "A17_SHADOW_NOT_CONFIGURED");
  assert.throws(() => finalizeSet(), (e) => e.code === "A17_SHADOW_NOT_CONFIGURED");
  const rt = configureShadowRuntime({
    model: loadModel(modelPath),
    sessionId: "cfg-test",
    sourceIds: ["arm-ring-1"],
  });
  const rec = processBlock(stream.lines[0], { arrivalMs: 100 });
  assert.equal(rec.status, "ok");
  assert.equal(rec.ingest_status, "accepted");
  assert.equal(rec.boxes.length, 1);
  assert.equal(rec.boxes[0].state, "warmup");
  const fin = finalizeSet();
  assert.equal(fin.status, "finalized");
  assert.equal(rt.stats.ledgerWrites, 0);
  assert.equal(rt.stats.audioCalls, 0);
  resetShadowRuntime();
  assert.throws(() => processBlock("x"), (e) => e.code === "A17_SHADOW_NOT_CONFIGURED");
});

test("7B parity CLI: 29/29 checks and exact zero float difference", () => {
  const scratch = path.join(E, "experiments/A17/repair1/test_scratch/node_06_7b");
  fs.mkdirSync(scratch, { recursive: true });
  const p = spawnSync(process.execPath, ["deployment/cli/run_7b_parity.mjs"], {
    cwd: E,
    encoding: "utf8",
    timeout: 120000,
    env: { ...process.env, A17_EVIDENCE_DIR: path.relative(E, scratch) },
  });
  assert.equal(p.status, 0, p.stderr);
  const parity = JSON.parse(fs.readFileSync(path.join(scratch, "parity_7b_result.json"), "utf8"));
  assert.equal(parity.summary.ok, true);
  assert.equal(parity.summary.total_checks, 29);
  assert.equal(parity.summary.passed, 29);
  assert.equal(parity.summary.failed, 0);
  assert.equal(parity.summary.first_divergence, null);
  assert.equal(parity.summary.max_abs_diff_any_float, 0);
  assert.equal(parity.checks.every((c) => c.ok), true);
});

test("local injection result is explicitly labelled LOCAL_ONLY (not end-to-end, no takeover)", () => {
  const p = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/local_injection_7b_result.json"), "utf8"));
  assert.equal(p.method, "INJECTED_INTERMEDIATE_LOCAL_ONLY");
  assert.equal(p.not_end_to_end, true);
  assert.equal(p.summary.ok, true);
  assert.equal(p.summary.total_checks, 18);
});
