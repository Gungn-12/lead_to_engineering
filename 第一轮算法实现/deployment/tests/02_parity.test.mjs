// A17 7A · Python <-> Node fixed-vector parity via the CLI runner.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
// Isolated test scratch: never overwrite the delivered 7A evidence JSON.
const SCRATCH_DIR = path.join(E, "experiments/A17/repair1/test_scratch/node_02_parity");
fs.mkdirSync(SCRATCH_DIR, { recursive: true });
const OUT_REL = path.relative(E, path.join(SCRATCH_DIR, "node_parity_7a_result.json"));
const outPath = path.join(E, OUT_REL);
const EVIDENCE_ENV = { ...process.env, A17_EVIDENCE_DIR: path.relative(E, SCRATCH_DIR) };

const run = spawnSync(process.execPath, ["deployment/cli/run_parity_7a.mjs", "--out", OUT_REL, "--quiet"], {
  cwd: E,
  encoding: "utf8",
  env: EVIDENCE_ENV,
});
assert.equal(run.status, 0, `parity CLI failed: ${run.stderr}`);
const result = JSON.parse(fs.readFileSync(outPath, "utf8"));

test("parity CLI: all 86 fixed-vector checks pass, no first divergence", () => {
  assert.equal(result.schema_version, "a17.7a.node_parity.v1");
  assert.equal(result.summary.ok, true);
  assert.equal(result.summary.total_checks, 86);
  assert.equal(result.summary.passed, 86);
  assert.equal(result.summary.failed, 0);
  assert.equal(result.first_divergence, null);
  assert.equal(result.checks.filter((c) => !c.ok).length, 0);
  assert.equal(result.node_version, process.version);
});

test("parity tolerance: only tiny floating differences; discrete fields exact", () => {
  const floats = result.checks.filter((c) => c.kind === "float_array" || c.kind === "float_scalar");
  assert.ok(floats.length >= 17);
  for (const c of floats) {
    assert.ok(c.ok, c.id);
    if (typeof c.max_abs_diff === "number") {
      assert.ok(c.max_abs_diff <= 1e-12, `${c.id} max_abs_diff ${c.max_abs_diff}`);
    }
  }
  const a10 = result.checks.find((c) => c.id === "a10.feature.values");
  const probs = result.checks.find((c) => c.id === "a10.class.probabilities");
  assert.ok(a10.max_abs_diff <= 2e-15);
  assert.ok(probs.max_abs_diff <= 2e-16);
  // every A08 float check is bit-identical on the fixed vector
  const a08Float = result.checks.filter((c) => c.id.startsWith("a08.") && c.kind === "float_array");
  assert.ok(a08Float.length > 0);
  assert.ok(a08Float.every((c) => c.max_abs_diff === 0));
});

test("A10 JS result: 14-d features -> 5-class probabilities -> lateral_raise", () => {
  const a10 = result.js_outputs.a10;
  assert.equal(a10.feature_values.length, 14);
  assert.equal(a10.n_windows, 2);
  assert.deepEqual(a10.window_start_ms, [1000, 1256]);
  assert.equal(a10.predicted_class, "lateral_raise");
  assert.deepEqual(a10.class_order, ["bench", "curl", "fly", "lateral_raise", "shoulder_press"]);
  const expected = JSON.parse(
    fs.readFileSync(path.join(E, "experiments/A00/batch7_prepare/python_expected_outputs.v1.json"), "utf8"),
  );
  const expProb = expected.nodes.a07_whole_session_features_and_a10_classification.probability_class_node;
  for (let i = 0; i < 5; i += 1) {
    const label = a10.class_order[i];
    assert.ok(Math.abs(a10.probabilities[i] - expProb.probabilities[label]) <= 1e-12, label);
  }
  assert.ok(Math.abs(a10.confidence - expProb.confidence) <= 1e-12);
});

test("A08 JS result: 7 modes, feature dims, tail SHA, positive probabilities and active masks", () => {
  const expected = JSON.parse(
    fs.readFileSync(path.join(E, "experiments/A00/batch7_prepare/python_expected_outputs.v1.json"), "utf8"),
  ).nodes.a08_causal_streaming.modes;
  const modes = Object.keys(expected);
  assert.equal(modes.length, 7);
  for (const mode of modes) {
    const js = result.js_outputs.a08[mode];
    const exp = expected[mode];
    assert.equal(js.feature_dimension, exp.feature_dimension, mode);
    assert.equal(js.feature_tail_bins_50_54.length, 5, mode);
    assert.equal(js.feature_tail_bins_50_54[0].length, exp.feature_dimension, mode);
    assert.equal(js.feature_tail_sha256_float32, exp.feature_tail_bins_50_54_sha256_float32, mode);
    assert.equal(js.probabilities_bins_50_54.length, 5, mode);
    assert.deepEqual(js.active_bins_50_54, exp.active_bins_50_54, mode);
    assert.equal(js.n_candidates_from_segments, exp.n_candidates, mode);
  }
  // the one positive candidate in the fixed vector is emg_imu: 5 active bins
  assert.deepEqual(result.js_outputs.a08.emg_imu.active_bins_50_54, [true, true, true, true, true]);
  assert.equal(result.js_outputs.a08.emg_imu.n_candidates_from_segments, 1);
  for (const mode of modes) {
    if (mode !== "emg_imu") assert.equal(result.js_outputs.a08[mode].n_candidates_from_segments, 0, mode);
  }
});

test("parity inputs are the exact A00 fixed files (SHA pinned)", () => {
  assert.equal(
    result.inputs.fixed_replay_input_sha256,
    "2de1a327644a59836459bd6934f0e543a1f1c4e23e4a3f040cfa6370842589d1",
  );
  assert.equal(
    result.inputs.a10_whole_session_sample_sha256,
    "24ad147c13bcc01d38c544229bdef3bc112c1aa2b5246822fb4dea15ba28d863",
  );
});
