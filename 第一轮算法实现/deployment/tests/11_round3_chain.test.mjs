// A17 round-3 · ONE fixed 7B SMB1 stream through decode → A10 whole-session
// features/probability/class → A09 revision → A11 historical phase → A16
// feedback → prompt/audio.  Also pins the FLEX anchor / IMU-grid offset fix for
// non-zero rep start (found while building this chain).

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { decodeLine, turnCandidates, resolvePhases } from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const D = path.join(E, "experiments/A17/round3");
const inp = JSON.parse(fs.readFileSync(path.join(D, "round3_inputs.v1.json"), "utf8"));
const ref = JSON.parse(fs.readFileSync(path.join(D, "python_reference_round3.v1.json"), "utf8"));
const parity = JSON.parse(fs.readFileSync(path.join(D, "chain_parity_round3_result.json"), "utf8"));

test("round3 single-chain CLI: 18/18 checks, first_divergence null", () => {
  const scratch = path.join(D, "test_scratch/node_11_round3");
  fs.mkdirSync(scratch, { recursive: true });
  const p = spawnSync(process.execPath, ["deployment/cli/run_round3_chain.mjs"], {
    cwd: E, encoding: "utf8", timeout: 120000,
    env: { ...process.env, A17_EVIDENCE_DIR: path.relative(E, scratch) },
  });
  assert.equal(p.status, 0, p.stderr);
  const r = JSON.parse(fs.readFileSync(path.join(scratch, "chain_parity_round3_result.json"), "utf8"));
  assert.equal(r.summary.total_checks, 18);
  assert.equal(r.summary.passed, 18);
  assert.equal(r.summary.failed, 0);
  assert.equal(r.summary.first_divergence, null);
  assert.equal(r.checks.every((c) => c.ok), true);
});

test("round3 chain uses ONE fixed stream: decode → candidate → features → class → event revision → phase → feedback → prompt", () => {
  assert.equal(parity.stages.decode.n_decoded, 75);
  assert.equal(parity.stages.candidate.candidate_id, "a08:emg_imu:a17-7b-demo:c1");
  assert.equal(parity.stages.whole_session.values.length, 14);
  assert.equal(parity.stages.whole_session.n_windows, 1);
  assert.equal(parity.stages.classification.status, "available");
  assert.equal(parity.stages.classification.predicted_class, "lateral_raise");
  assert.equal(parity.stages.classification.probabilities.lateral_raise, 0.5237688490303216);
  assert.deepEqual(parity.stages.a09.history_revisions, [1, 2]);
  assert.equal(parity.stages.a09.rev2.end_ms, 5650);
  assert.equal(parity.stages.a09.counts.event_units, 1);
  assert.equal(parity.stages.a11.turn_candidates.preferred, "axis_plus_flex");
  assert.equal(parity.stages.a11.resolution.turn_time_ms, 5520);
  assert.equal(parity.stages.feedback.decision.status, "issued");
  assert.equal(parity.stages.feedback.decision.selected, "rom_short");
  assert.equal(parity.stages.feedback.prompt_log_len, 1);
  assert.equal(parity.chain.includes("decode"), true);
  assert.equal(parity.chain.includes("PromptLedger"), true);
});

test("round3 chain: read-only stream candidate, prompt audio speaks once only", () => {
  const c = Object.fromEntries(parity.checks.map((x) => [x.id, x]));
  assert.equal(c["stream.shadow_readonly"].ok, true);
  assert.equal(c["prompt.issued_once"].ok, true);
  assert.equal(c["prompt.audio_speak_once"].ok, true);
  assert.equal(parity.stages.feedback.prompt_feedback_id, "a16fb-522e4997e951e11caa77");
  assert.deepEqual(parity.stages.audio.spoken_ids, ["a16fb-522e4997e951e11caa77"]);
  assert.equal(parity.stages.audio.log.length, 2);
  assert.equal(parity.stages.audio.log[1].reason, "already_spoken");
});

test("round3 non-zero rep start: FLEX anchors and IMU first index use the session index base (regression for discovered divergence)", () => {
  const stream = JSON.parse(fs.readFileSync(path.join(E, inp.stream_path), "utf8"));
  const blocks = stream.lines.map((line) => decodeLine(line));
  const flex = [], imu = [];
  for (const b of blocks) {
    flex.push(...b.channels.flex.values);
    const v = b.channels.imu.values;
    for (let i = 0; i < v.length; i += 9) imu.push(v.slice(i, i + 9));
  }
  const rep = { id: "rep-a08:emg_imu:a17-7b-demo:c1", session_id: stream.session_id, set_id: stream.set_id,
    revision: 2, start_ms: 5000, end_ms: 5650, source_ids: ["arm-ring-1"] };
  const turn = turnCandidates(rep, { imu, flex });
  assert.deepEqual(turn, ref.a11.turn_candidates);
  assert.equal(turn.grid.imu_first_index, 500);
  assert.equal(turn.grid.imu_last_index, 564);
  assert.equal(turn.grid.flex_anchor_first_ms, 5000);
  assert.equal(turn.grid.flex_anchor_last_ms, 5640);
  assert.equal(turn.grid.flex_anchor_count, 33);
  const res = resolvePhases(rep, turn, null, null);
  assert.deepEqual(res, ref.a11.resolution);
});
