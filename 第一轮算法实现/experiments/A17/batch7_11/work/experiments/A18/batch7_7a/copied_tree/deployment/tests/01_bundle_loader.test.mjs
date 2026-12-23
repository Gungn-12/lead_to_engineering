// A17 7A · bundle integrity, loader, compatibility rejection and fixture threshold cases.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

import {
  loadModel,
  loadModelFromIndex,
  BundleValidationError,
  ModelCompatibilityError,
  FeatureInputError,
  A17NotImplementedError,
  wholeSessionFeatures,
  buildBaseFeatures,
  buildCausalWindowFeatures,
  causalActiveMask,
  argmaxFirst,
  processBlock,
  finalizeSet,
} from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const TMP = path.join(E, "experiments/A17/7a/tmp_js_tests");
fs.mkdirSync(TMP, { recursive: true });

const INDEX = path.join(E, "models/bundles/bundle_index.json");
const index = JSON.parse(fs.readFileSync(INDEX, "utf8"));
const REAL_BUNDLE_IDS = index.exported_bundles.filter((e) => !e.fixture).map((e) => e.bundle_id);
const FIXTURE_IDS = index.exported_bundles.filter((e) => e.fixture).map((e) => e.bundle_id);

function sha256(buf) {
  return crypto.createHash("sha256").update(buf).digest("hex");
}

function copyBundle(bundleId, tag) {
  const src = path.join(E, "models/bundles", bundleId);
  const dst = path.join(TMP, `${tag}_${bundleId}`);
  fs.rmSync(dst, { recursive: true, force: true });
  fs.mkdirSync(dst, { recursive: true });
  for (const f of ["manifest.json", "forest.json", "manifest.sha256"]) {
    fs.copyFileSync(path.join(src, f), path.join(dst, f));
  }
  return dst;
}

function rehashManifest(dir) {
  const bytes = fs.readFileSync(path.join(dir, "manifest.json"));
  fs.writeFileSync(path.join(dir, "manifest.sha256"), `${sha256(bytes)}  manifest.json\n`);
}

function expectCode(fn, code, ErrorClass = null) {
  let caught = null;
  try {
    fn();
  } catch (err) {
    caught = err;
  }
  assert.ok(caught, `expected error code ${code} but no error was thrown`);
  assert.equal(caught.code, code, `got ${caught.code}: ${caught.message}`);
  if (ErrorClass) assert.ok(caught instanceof ErrorClass, `expected ${ErrorClass.name}, got ${caught.name}`);
  return caught;
}

test("bundle index: 8 real deployable bundles + 2 explicitly marked fixtures", () => {
  assert.equal(index.bundle_count, 8);
  assert.equal(index.fixture_count, 2);
  assert.equal(REAL_BUNDLE_IDS.length, 8);
  assert.deepEqual(
    [...REAL_BUNDLE_IDS].sort(),
    [
      "a08_causal_streaming_emg",
      "a08_causal_streaming_emg_flex",
      "a08_causal_streaming_emg_imu",
      "a08_causal_streaming_emg_imu_flex",
      "a08_causal_streaming_flex",
      "a08_causal_streaming_imu",
      "a08_causal_streaming_imu_flex",
      "a10_emg_flex_ws_full",
    ].sort(),
  );
  assert.deepEqual([...FIXTURE_IDS].sort(), ["a17_fixed_tree_fixture_v1", "a17_tie_fixture_v1"]);
  assert.equal(index.a05_unavailable.exportable_for_end_side, false);
  assert.equal(index.a05_unavailable.no_bundle_written, true);
  assert.equal(index.a05_unavailable.reason_code, "no_deployable_frozen_model");
  assert.ok(REAL_BUNDLE_IDS.every((id) => !id.includes("a05")));
  const notExported = index.not_exported.map((x) => x.reason_code);
  assert.ok(notExported.includes("offline_lookahead_model_permanently_banned_from_t1"));
  assert.ok(notExported.includes("no_deployable_frozen_model"));
});

test("all real bundle digests, counts, feature orders and source pins match disk", () => {
  for (const entry of index.exported_bundles.filter((e) => !e.fixture)) {
    const dir = path.join(E, "models/bundles", entry.path);
    const mbytes = fs.readFileSync(path.join(dir, "manifest.json"));
    assert.equal(sha256(mbytes), entry.manifest_sha256, entry.bundle_id);
    assert.equal(
      fs.readFileSync(path.join(dir, "manifest.sha256"), "utf8").split(/\s+/)[0],
      entry.manifest_sha256,
    );
    const fbytes = fs.readFileSync(path.join(dir, "forest.json"));
    assert.equal(sha256(fbytes), entry.forest_sha256, entry.bundle_id);
    const manifest = JSON.parse(mbytes.toString("utf8"));
    assert.equal(manifest.schema_version, "a17.model_bundle.v1");
    assert.equal(manifest.deployable, true);
    assert.ok(manifest.evidence_level.startsWith("real_"));
    assert.equal(manifest.evidence_level.includes("fixture"), false);
    assert.equal(manifest.validation.real_weights, true);
    assert.equal(manifest.validation.fixture, false);
    // source weights really on disk and SHA match
    const weightsPath = path.join(E, manifest.source.weights_path);
    assert.equal(sha256(fs.readFileSync(weightsPath)), manifest.source.weights_sha256);
    assert.equal(manifest.source.weights_sha256, entry.source_weights_sha256);
    // card really on disk and SHA match
    const cardPath = path.join(E, manifest.source.card_path);
    assert.equal(sha256(fs.readFileSync(cardPath)), manifest.source.card_sha256);

    const model = loadModel(dir);
    assert.equal(model.manifestSha256, entry.manifest_sha256);
    assert.equal(model.forestSha256, entry.forest_sha256);
    assert.equal(model.dimension, manifest.feature_spec.dimension);
    assert.equal(model.featureNames.length, model.dimension);
    assert.equal(model.featureUnits.length, model.dimension);
    assert.equal(model.forest.n_trees, manifest.model.n_estimators);
    assert.equal(model.forest.n_classes, manifest.model.classes.length);
    const fromIndex = loadModelFromIndex(INDEX, entry.bundle_id);
    assert.equal(fromIndex.modelId, model.modelId);
  }
});

test("A10 bundle has the frozen welch_v04 whole-session feature spec and is not streaming", () => {
  const m = loadModel(path.join(E, "models/bundles/a10_emg_flex_ws_full"));
  const fsSpec = m.manifest.feature_spec;
  assert.equal(fsSpec.mdf_profile, "welch_v04");
  assert.equal(fsSpec.feature_scope, "whole_session");
  assert.equal(fsSpec.feature_version, "2.0.0+welch-v04");
  assert.equal(fsSpec.mdf_required, true);
  assert.equal(fsSpec.branch, "raw");
  assert.equal(fsSpec.sampling_rate_hz, 500);
  assert.equal(fsSpec.window_samples, 256);
  assert.equal(fsSpec.overlap_samples, 128);
  assert.deepEqual(fsSpec.band_hz, [20, 210]);
  assert.equal(m.dimension, 14);
  assert.deepEqual(m.classes, ["bench", "curl", "fly", "lateral_raise", "shoulder_press"]);
  assert.equal(m.streamingEligible, false);
  assert.equal(m.manifest.applicable_time_mode, "rep_end_whole_session");
  assert.equal(m.forest.n_trees, 100);
  assert.equal(m.forest.trees.reduce((s, t) => s + t.n_nodes, 0), 89404);
});

test("A08 bundles are the 7 causal_streaming deployment_full models with <=0 offsets only", () => {
  for (const mode of ["emg", "imu", "flex", "emg_imu", "emg_flex", "imu_flex", "emg_imu_flex"]) {
    const m = loadModel(path.join(E, "models/bundles", `a08_causal_streaming_${mode}`));
    assert.equal(m.streamingEligible, true);
    assert.equal(m.manifest.streaming_eligible, true);
    assert.equal(m.manifest.model.future_feature_offsets_present, false);
    assert.equal(m.manifest.validation.future_feature_offsets_present, false);
    assert.equal(m.manifest.model.estimator.n_estimators, 36);
    assert.equal(m.manifest.feature_spec.mode, mode);
    assert.equal(m.manifest.feature_spec.mdf_required, false);
    assert.equal(m.manifest.feature_spec.mdf_profile, null);
    assert.ok(m.manifest.feature_spec.offsets_bins.every((o) => o <= 0));
    assert.deepEqual(m.manifest.feature_spec.offsets_bins, [-8, -6, -4, -2, 0]);
    assert.equal(m.manifest.feature_spec.mode, mode);
    assert.ok(["enter", "exit", "confirm_frames"].every((k) => m.manifest.model.thresholds[k] !== undefined));
  }
});

test("expected feature-name order is exactly regenerated from the frozen A08 spec", () => {
  const m = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu"));
  const names = m.featureNames;
  assert.equal(names.length, 45);
  assert.equal(names[0], "emg_log1p_rms_uv[offset=-8bin]");
  assert.equal(names[9], "emg_log_ratio_to_rest[offset=+0bin]");
  assert.equal(names[10], "imu_log1p_gyro_norm_deg_s[offset=-8bin]");
  assert.equal(names[44], "imu_az_rest_centered_m_s2[offset=+0bin]");
  // a deliberately swapped list is rejected by the loader-level named API
  const swapped = names.slice();
  [swapped[0], swapped[1]] = [swapped[1], swapped[0]];
  const zero = new Array(45).fill(0);
  let err = expectCode(() => m.predictNamed(swapped, zero), "feature_order_mismatch", FeatureInputError);
  assert.equal(err.details.index, 0);
  assert.doesNotThrow(() => m.checkFeatureNames(names));
});

test("reject: wrong MDF identity expectation (explicit loadModel expect)", () => {
  const dir = path.join(E, "models/bundles/a10_emg_flex_ws_full");
  const err = expectCode(
    () => loadModel(dir, { expect: { mdf_profile: "history_bin256" } }),
    "model_compatibility_mismatch",
    ModelCompatibilityError,
  );
  assert.equal(err.issues[0].field, "feature_spec.mdf_profile");
  assert.equal(err.issues[0].expected, "history_bin256");
  assert.equal(err.issues[0].actual, "welch_v04");
  // correct expectation loads
  assert.doesNotThrow(() => loadModel(dir, { expect: { mdf_profile: "welch_v04" } }));
});

test("reject: tampered mdf_profile inside the manifest (must also update manifest.sha256)", () => {
  const dir = copyBundle("a10_emg_flex_ws_full", "mdf_tamper");
  const mpath = path.join(dir, "manifest.json");
  const manifest = JSON.parse(fs.readFileSync(mpath, "utf8"));
  manifest.feature_spec.mdf_profile = "history_bin256"; // algorithm_version stays welch_v04
  fs.writeFileSync(mpath, JSON.stringify(manifest, null, 2) + "\n");
  rehashManifest(dir);
  expectCode(() => loadModel(dir), "feature_spec_inconsistent", BundleValidationError);
  fs.rmSync(dir, { recursive: true, force: true });
});

test("reject: model-version conflict and wrong dimension expectation", () => {
  const dir = path.join(E, "models/bundles/a08_causal_streaming_emg_imu");
  expectCode(
    () => loadModel(dir, { expect: { model_version: "9.9.9" } }),
    "model_compatibility_mismatch",
    ModelCompatibilityError,
  );
  expectCode(
    () => loadModel(dir, { expect: { dimension: 44 } }),
    "model_compatibility_mismatch",
    ModelCompatibilityError,
  );
});

test("reject: truncated forest and flipped byte digest", () => {
  const dir = copyBundle("a08_causal_streaming_emg", "truncated");
  const fpath = path.join(dir, "forest.json");
  const full = fs.readFileSync(fpath);
  fs.writeFileSync(fpath, full.subarray(0, Math.floor(full.length / 2)));
  expectCode(() => loadModel(dir), "forest_truncated", BundleValidationError);
  // restore length but flip one byte -> digest mismatch
  const flipped = Buffer.from(full);
  flipped[Math.floor(flipped.length / 2)] ^= 0x01;
  fs.writeFileSync(fpath, flipped);
  expectCode(() => loadModel(dir), "forest_digest_mismatch", BundleValidationError);
  fs.rmSync(dir, { recursive: true, force: true });
});

test("reject: forest digest mismatch (manifest unchanged)", () => {
  const dir = copyBundle("fixtures/a17_fixed_tree_fixture_v1", "fixture_digest");
  const fpath = path.join(dir, "forest.json");
  // same byte length, one byte flipped -> length check passes, digest catches it
  const buf = fs.readFileSync(fpath);
  buf[Math.floor(buf.length / 2)] ^= 0x01;
  fs.writeFileSync(fpath, buf);
  expectCode(() => loadModel(dir, { allowFixture: true }), "forest_digest_mismatch");
  fs.rmSync(dir, { recursive: true, force: true });
});

test("reject: fixture bundle cannot be loaded as a deployable bundle by default", () => {
  const dir = path.join(E, "models/bundles/fixtures/a17_fixed_tree_fixture_v1");
  expectCode(() => loadModel(dir), "bundle_not_deployable", BundleValidationError);
  const m = loadModel(dir, { allowFixture: true });
  assert.equal(m.deployable, false);
  assert.equal(m.fixture, true);
  assert.equal(m.evidenceLevel, "synthetic_fixture_not_a_source_model");
});

test("reject: wrong feature dimension at inference time", () => {
  const m = loadModel(path.join(E, "models/bundles/a10_emg_flex_ws_full"));
  const err = expectCode(() => m.predict(new Array(13).fill(0)), "feature_dimension_mismatch", FeatureInputError);
  assert.equal(err.details.expected, 14);
  assert.equal(err.details.actual, 13);
  expectCode(() => m.predict(new Array(15).fill(0)), "feature_dimension_mismatch", FeatureInputError);
  expectCode(() => m.predict(new Array(14).fill(Number.NaN)), "non_finite_features", FeatureInputError);
});

test("reject: missing modality is not zero-filled", () => {
  const okEmg = new Array(5000).fill(1.0);
  const okFlex = new Array(500).fill(1.0);
  const rep = { start_ms: 1000, end_ms: 2000 };
  const res = wholeSessionFeatures({ emg: okEmg }, rep);
  assert.equal(res.status, "unavailable");
  assert.equal(res.reason, "flex_signal_unavailable");
  assert.equal(res.values, null);
  const res2 = wholeSessionFeatures({ flex: okFlex }, rep);
  assert.equal(res2.status, "unavailable");
  assert.equal(res2.reason, "emg_signal_unavailable");
  assert.throws(
    () => buildBaseFeatures({ emg: new Array(500).fill(1.0), flex: new Array(500).fill(1.0) }),
    (e) => e.code === "missing_modality",
  );
});

test("reject: non-finite signal returns unavailable, malformed interval throws", () => {
  const emg = new Array(5000).fill(1.0);
  emg[10] = Number.NaN;
  const flex = new Array(500).fill(1.0);
  const res = wholeSessionFeatures({ emg, flex }, { start_ms: 1000, end_ms: 2000 });
  assert.equal(res.status, "unavailable");
  assert.equal(res.reason, "signal_not_finite");
  assert.throws(
    () => wholeSessionFeatures({ emg: new Array(5000).fill(1.0), flex }, { start_ms: 2000, end_ms: 1000 }),
    (e) => e.code === "invalid_rep_interval",
  );
});

// ----------------------------- fixed tree fixture -----------------------------

test("fixture: <= threshold equality, float32-adjacent values, multi-tree averaging and argmax", () => {
  const m = loadModel(path.join(E, "models/bundles/fixtures/a17_fixed_tree_fixture_v1"), {
    allowFixture: true,
  });
  const eq = m.predict([1.0, 0.0]);
  assert.deepEqual(eq.probabilities, [0.5, 0.16666666666666666, 0.3333333333333333]);
  assert.equal(eq.predictedClass, "alpha");
  assert.equal(eq.tie, false);

  // float32 neighbours of 1.0 (the input is cast to float32 before traversal)
  const up = 1.0000001192092896; // next float32 above 1.0
  const down = 0.9999999403953552; // next float32 below 1.0
  const above = m.predict([up, 0.0]);
  assert.equal(above.predictedClass, "gamma");
  assert.ok(Math.abs(above.probabilities[0] - 0.08333333333333333) < 1e-15);
  assert.ok(Math.abs(above.probabilities[1] - 0.4166666666666667) < 1e-15);
  assert.ok(Math.abs(above.probabilities[2] - 0.5) < 1e-15);
  const below = m.predict([down, 0.0]);
  assert.deepEqual(below.probabilities, eq.probabilities);
  // nextafter(1.0, +inf) in float64 rounds to float32 1.0 -> equality branch (left)
  const f64next = 1.0000000000000002;
  assert.equal(Math.fround(f64next), 1.0);
  assert.deepEqual(m.predict([f64next, 0.0]).probabilities, eq.probabilities);

  // threshold equality on the second feature (y <= -2.0)
  const beta = m.predict([2.0, -2.0]);
  assert.equal(beta.predictedClass, "beta");
  assert.ok(Math.abs(beta.probabilities[1] - 0.5833333333333334) < 1e-15);
  const yUp = -1.9999998807907104; // next float32 above -2.0
  assert.equal(m.predict([2.0, yUp]).predictedClass, "gamma");
});

test("fixture: exact class tie -> first class in class_order, tie flag true", () => {
  const m = loadModel(path.join(E, "models/bundles/fixtures/a17_tie_fixture_v1"), {
    allowFixture: true,
  });
  const tie = m.predict([1.0]);
  assert.deepEqual(tie.probabilities, [0.5, 0.5]);
  assert.equal(tie.predictedClass, "alpha");
  assert.equal(tie.predictedClassIndex, 0);
  assert.equal(tie.tie, true);
  assert.equal(tie.topGap, 0);
  const noTie = m.predict([2.0]);
  assert.deepEqual(noTie.probabilities, [1, 0]);
  assert.equal(noTie.tie, false);
  // argmaxFirst directly: a 1e-12 top-gap is a tie (<=), bigger is not
  assert.equal(argmaxFirst([0.5, 0.5 - 1e-12], ["a", "b"]).tie, true);
  assert.equal(argmaxFirst([0.5, 0.5 - 2e-12], ["a", "b"]).tie, false);
  assert.equal(argmaxFirst([0.5, 0.5], ["a", "b"]).predictedClass, "a");
});

// --------------------- pure hysteresis helper boundary ------------------------

test("hysteresis thresholds: enter uses >=, exit uses <, confirm_frames enforced", () => {
  const th = { enter: 0.6, exit: 0.3, confirm_frames: 1 };
  let r = causalActiveMask([0.6, 0.6, 0.6], th, 0);
  assert.deepEqual(r.active, [true, true, true]); // p == enter enters
  // exit uses strict '<': p == exit stays active
  r = causalActiveMask([0.6, 0.3, 0.2999999999999999], th, 0);
  assert.deepEqual(r.active, [true, true, false]);
  // one frame of p >= enter with confirm_frames=2 is not enough
  const th2 = { enter: 0.6, exit: 0.3, confirm_frames: 2 };
  r = causalActiveMask([0.6, 0.59], th2, 0);
  assert.deepEqual(r.active, [false, false]);
  r = causalActiveMask([0.6, 0.6], th2, 0);
  assert.deepEqual(r.active, [true, true]);
  // warmup zeroing prevents pre-warmup activation
  r = causalActiveMask([0.9, 0.9, 0.9], th, 2);
  assert.deepEqual(r.active, [false, false, true]);
});

test("7A scope guard: processBlock/finalizeSet are reserved and throw A17_7B_NOT_IMPLEMENTED", () => {
  assert.throws(() => processBlock(), (e) => e instanceof A17NotImplementedError && e.code === "A17_7B_NOT_IMPLEMENTED");
  assert.throws(() => finalizeSet(), (e) => e instanceof A17NotImplementedError && e.code === "A17_7B_NOT_IMPLEMENTED");
});
