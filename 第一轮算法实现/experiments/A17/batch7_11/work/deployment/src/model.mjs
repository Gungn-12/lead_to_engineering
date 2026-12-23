// A17 7A · load a versioned A17 model bundle and run pure tree inference.
// loadModel(bundle) verifies the manifest/forest digests, feature order,
// dimensions and feature-spec pins before any prediction is allowed.

import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

import {
  BundleValidationError,
  ModelCompatibilityError,
  FeatureInputError,
  A17Error,
} from "./errors.mjs";
import {
  validateForest,
  forestCounts,
  predictForestProba,
  argmaxFirst,
  CLASS_TIE_EPSILON,
} from "./forest.mjs";

export const BUNDLE_SCHEMA_VERSION = "a17.model_bundle.v1";
export const KNOWN_MDF_PROFILES = ["welch_v04", "history_bin256", "app_legacy"];

export function sha256Hex(data) {
  return crypto.createHash("sha256").update(data).digest("hex");
}

function sameValue(a, b) {
  if (Array.isArray(a) || Array.isArray(b)) {
    if (!Array.isArray(a) || !Array.isArray(b)) return false;
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i += 1) if (a[i] !== b[i]) return false;
    return true;
  }
  return a === b;
}

const FEATURE_EXPECT_KEYS = [
  "feature_id",
  "feature_version",
  "feature_scope",
  "mdf_profile",
  "branch",
  "sampling_rate_hz",
  "window_type",
  "window_samples",
  "overlap_samples",
  "band_hz",
  "algorithm_version",
  "profile",
  "mode",
  "dimension",
];
const MODEL_EXPECT_KEYS = ["model_id", "model_version", "model_kind"];

/**
 * Compare a manifest with caller expectations. Returns an array of issue objects
 * (empty = compatible). Used by loadModel(..., {expect}).
 */
export function compatibilityIssues(manifest, expect = {}) {
  const issues = [];
  const fsSpec = manifest.feature_spec || {};
  const model = manifest.model || {};
  for (const key of FEATURE_EXPECT_KEYS) {
    if (expect[key] !== undefined) {
      const actual = key === "dimension" ? fsSpec.dimension : fsSpec[key];
      if (!sameValue(actual, expect[key])) {
        issues.push({ field: `feature_spec.${key}`, expected: expect[key], actual });
      }
    }
  }
  for (const key of MODEL_EXPECT_KEYS) {
    if (expect[key] !== undefined && !sameValue(model[key], expect[key])) {
      issues.push({ field: `model.${key}`, expected: expect[key], actual: model[key] });
    }
  }
  for (const key of ["streaming_eligible", "deployable"]) {
    if (expect[key] !== undefined && manifest[key] !== expect[key]) {
      issues.push({ field: key, expected: expect[key], actual: manifest[key] });
    }
  }
  return issues;
}

function featureSpecIssues(manifest) {
  const issues = [];
  const fsSpec = manifest.feature_spec || {};
  const names = fsSpec.names;
  const units = fsSpec.units;
  const dim = fsSpec.dimension;
  if (!Array.isArray(names) || !Array.isArray(units)) {
    issues.push({ field: "feature_spec.names/units", expected: "arrays", actual: null });
    return issues;
  }
  if (names.length !== dim || units.length !== dim) {
    issues.push({
      field: "feature_spec.dimension",
      expected: dim,
      actual: { names: names.length, units: units.length },
    });
  }
  if (new Set(names).size !== names.length) {
    issues.push({ field: "feature_spec.names", expected: "unique names", actual: "duplicates" });
  }
  const mdf = fsSpec.mdf_profile;
  if (mdf === null || mdf === undefined) {
    if (fsSpec.mdf_required === true) {
      issues.push({ field: "feature_spec.mdf_profile", expected: "present", actual: null });
    }
  } else {
    if (!KNOWN_MDF_PROFILES.includes(mdf)) {
      issues.push({ field: "feature_spec.mdf_profile", expected: KNOWN_MDF_PROFILES, actual: mdf });
    } else if (fsSpec.algorithm_version !== mdf) {
      issues.push({
        field: "feature_spec.algorithm_version",
        expected: mdf,
        actual: fsSpec.algorithm_version,
      });
    }
    if (mdf === "welch_v04") {
      const want = {
        sampling_rate_hz: 500,
        window_type: "hann_periodic",
        window_samples: 256,
        overlap_samples: 128,
      };
      for (const [key, val] of Object.entries(want)) {
        if (fsSpec[key] !== val) {
          issues.push({ field: `feature_spec.${key}`, expected: val, actual: fsSpec[key] });
        }
      }
      if (!Array.isArray(fsSpec.band_hz) || fsSpec.band_hz[0] !== 20 || fsSpec.band_hz[1] !== 210) {
        issues.push({ field: "feature_spec.band_hz", expected: [20, 210], actual: fsSpec.band_hz });
      }
    }
  }
  if (manifest.streaming_eligible === true) {
    const offsets = fsSpec.offsets_bins;
    if (!Array.isArray(offsets) || offsets.some((o) => !(Number.isInteger(o) && o <= 0))) {
      issues.push({ field: "feature_spec.offsets_bins", expected: "all <= 0", actual: offsets });
    }
    if (manifest.model && manifest.model.future_feature_offsets_present === true) {
      issues.push({ field: "model.future_feature_offsets_present", expected: false, actual: true });
    }
  }
  return issues;
}

export class BundleModel {
  constructor(manifest, forest, meta = {}) {
    this.manifest = manifest;
    this.forest = forest;
    this.meta = meta;
    this.manifestSha256 = meta.manifestSha256 ?? null;
    this.forestSha256 = meta.forestSha256 ?? null;
    this.manifestPath = meta.manifestPath ?? null;
    this.bundleDir = meta.bundleDir ?? null;
    this.modelId = manifest.model.model_id;
    this.modelVersion = manifest.model.model_version;
    this.modelKind = manifest.model.model_kind;
    this.classes = manifest.model.classes.slice();
    this.featureNames = manifest.feature_spec.names.slice();
    this.featureUnits = manifest.feature_spec.units.slice();
    this.dimension = manifest.feature_spec.dimension;
    this.streamingEligible = manifest.streaming_eligible === true;
    this.evidenceLevel = manifest.evidence_level;
    this.deployable = manifest.deployable === true;
    this.fixture = manifest.evidence_level?.startsWith("synthetic_fixture") === true;
    this.tieEpsilon =
      manifest.inference && typeof manifest.inference.class_tie_epsilon === "number"
        ? manifest.inference.class_tie_epsilon
        : CLASS_TIE_EPSILON;
  }

  /** Throw FeatureInputError('feature_order_mismatch') if names differ from the model order. */
  checkFeatureNames(names) {
    if (!Array.isArray(names) || names.length !== this.featureNames.length) {
      throw new FeatureInputError("feature_order_mismatch", "feature name list length mismatch", {
        expected: this.featureNames,
        actual: names,
      });
    }
    for (let i = 0; i < names.length; i += 1) {
      if (names[i] !== this.featureNames[i]) {
        throw new FeatureInputError(
          "feature_order_mismatch",
          `feature name at index ${i}: ${JSON.stringify(names[i])} != ${JSON.stringify(this.featureNames[i])}`,
          { index: i, expected: this.featureNames[i], actual: names[i] },
        );
      }
    }
    return names;
  }

  _rows(X) {
    const isMatrix =
      Array.isArray(X) && X.length > 0 && (Array.isArray(X[0]) || ArrayBuffer.isView(X[0]));
    return isMatrix ? X : [X];
  }

  /** Raw probability matrix in class order (float32 input cast; float64 aggregation). */
  predictProba(X) {
    const rows = this._rows(X);
    if (rows.length === 0) {
      throw new FeatureInputError("empty_features", "no feature rows supplied");
    }
    for (const row of rows) {
      if (row == null || row.length !== this.dimension) {
        throw new FeatureInputError(
          "feature_dimension_mismatch",
          `${this.modelId}: expected ${this.dimension} features, got ${row ? row.length : "null"}`,
          { expected: this.dimension, actual: row ? row.length : null },
        );
      }
    }
    return predictForestProba(this.forest, rows);
  }

  /** Single-row classification with deterministic class-order tie rule. */
  predict(X) {
    if (
      Array.isArray(X) &&
      X.length > 0 &&
      (Array.isArray(X[0]) || ArrayBuffer.isView(X[0]))
    ) {
      throw new FeatureInputError("expected_single_vector", "predict() takes one 1-D feature vector");
    }
    const probs = this.predictProba(X)[0];
    const decision = argmaxFirst(probs, this.classes, this.tieEpsilon);
    return {
      probabilities: probs,
      classOrder: this.classes.slice(),
      ...decision,
    };
  }

  predictMany(X) {
    const rows = this._rows(X);
    const matrix = this.predictProba(rows);
    return matrix.map((probs) => ({
      probabilities: probs,
      classOrder: this.classes.slice(),
      ...argmaxFirst(probs, this.classes, this.tieEpsilon),
    }));
  }

  /** predict() after verifying the feature-name order matches the bundle. */
  predictNamed(names, values) {
    this.checkFeatureNames(names);
    return this.predict(values);
  }

  /** Positive-class probability for A08 binary detectors (class label 1). */
  positiveProbability(X) {
    const idx = this.classes.indexOf(1);
    if (idx < 0) {
      throw new A17Error("positive_class_missing", `${this.modelId}: classes ${JSON.stringify(this.classes)}`);
    }
    const rows = this._rows(X);
    const matrix = this.predictProba(rows);
    return matrix.map((row) => row[idx]);
  }
}

function readJsonFile(filePath, code) {
  let text;
  try {
    text = fs.readFileSync(filePath);
  } catch (err) {
    throw new BundleValidationError(code, `${filePath}: ${err.message}`);
  }
  try {
    return { obj: JSON.parse(text.toString("utf8")), bytes: text };
  } catch (err) {
    throw new BundleValidationError("manifest_not_json", `${filePath}: ${err.message}`);
  }
}

/**
 * Load and validate a versioned bundle.
 *
 * @param {string|URL|{manifest:object, forest:object}} bundle path to a bundle
 *   directory / manifest.json, or an in-memory {manifest, forest} pair
 * @param {{expect?:object, allowFixture?:boolean, verify?:boolean, requireManifestSha?:boolean}} [options]
 * @returns {BundleModel}
 */
export function loadModel(bundle, options = {}) {
  const { expect = null, allowFixture = false, verify = true } = options;
  let manifest;
  let forest;
  let bundleDir = null;
  let manifestPath = null;
  let manifestSha256 = null;
  let forestSha256 = null;

  if (typeof bundle === "string" || bundle instanceof URL) {
    const p = path.resolve(String(bundle));
    let isDir = false;
    try {
      isDir = fs.statSync(p).isDirectory();
    } catch (err) {
      throw new BundleValidationError("bundle_not_found", `${p}: ${err.message}`);
    }
    bundleDir = isDir ? p : path.dirname(p);
    manifestPath = isDir ? path.join(p, "manifest.json") : p;
    const mread = readJsonFile(manifestPath, "manifest_missing");
    manifest = mread.obj;
    manifestSha256 = sha256Hex(mread.bytes);
    if (verify) {
      const companion = path.join(bundleDir, "manifest.sha256");
      if (fs.existsSync(companion)) {
        const recorded = fs.readFileSync(companion, "utf8").trim().split(/\s+/)[0];
        if (recorded !== manifestSha256) {
          throw new BundleValidationError(
            "manifest_digest_mismatch",
            `manifest.sha256 ${recorded} != actual ${manifestSha256}`,
          );
        }
      } else if (options.requireManifestSha === true) {
        throw new BundleValidationError("manifest_digest_missing", "manifest.sha256 companion is missing");
      }
    }
    const relForest = manifest?.forest?.path;
    if (typeof relForest !== "string" || relForest.length === 0) {
      throw new BundleValidationError("forest_path_missing", "manifest.forest.path is missing");
    }
    const forestPath = path.resolve(bundleDir, relForest);
    if (forestPath !== bundleDir && !forestPath.startsWith(bundleDir + path.sep)) {
      throw new BundleValidationError("forest_path_escape", "forest.path escapes the bundle directory");
    }
    let forestBytes;
    try {
      forestBytes = fs.readFileSync(forestPath);
    } catch (err) {
      throw new BundleValidationError("forest_missing", `${forestPath}: ${err.message}`);
    }
    const wantBytes = manifest.forest.bytes;
    if (Number.isInteger(wantBytes) && forestBytes.length !== wantBytes) {
      if (forestBytes.length < wantBytes) {
        throw new BundleValidationError(
          "forest_truncated",
          `forest ${forestBytes.length} bytes < manifest ${wantBytes}`,
          { actual: forestBytes.length, expected: wantBytes },
        );
      }
      throw new BundleValidationError(
        "forest_size_mismatch",
        `forest ${forestBytes.length} bytes != manifest ${wantBytes}`,
      );
    }
    forestSha256 = sha256Hex(forestBytes);
    if (verify && manifest.forest.sha256 !== forestSha256) {
      throw new BundleValidationError(
        "forest_digest_mismatch",
        `forest sha256 ${forestSha256} != manifest ${manifest.forest.sha256}`,
      );
    }
    try {
      forest = JSON.parse(forestBytes.toString("utf8"));
    } catch (err) {
      throw new BundleValidationError("forest_not_json", `${forestPath}: ${err.message}`);
    }
  } else if (bundle && typeof bundle === "object" && bundle.manifest && bundle.forest) {
    manifest = bundle.manifest;
    forest = bundle.forest;
  } else {
    throw new BundleValidationError("invalid_bundle_argument", "expected a path or {manifest, forest}");
  }

  if (manifest.schema_version !== BUNDLE_SCHEMA_VERSION) {
    throw new BundleValidationError(
      "unsupported_bundle_schema",
      `bundle schema ${String(manifest.schema_version)} != ${BUNDLE_SCHEMA_VERSION}`,
    );
  }
  const isFixture =
    manifest.evidence_level === "synthetic_fixture_not_a_source_model" ||
    manifest.model?.model_kind === "fixed_tree_fixture";
  if (manifest.deployable !== true) {
    if (!(isFixture && allowFixture)) {
      throw new BundleValidationError(
        "bundle_not_deployable",
        `bundle ${manifest.bundle_id} is deployable=false (${manifest.evidence_level}); pass allowFixture:true only for fixture tests`,
      );
    }
  }

  // ---- manifest <-> forest structural consistency ----
  const model = manifest.model || {};
  const fsSpec = manifest.feature_spec || {};
  const issues = [];
  if (!Array.isArray(model.classes) || !Array.isArray(forest.classes)) {
    issues.push({ field: "classes", expected: "arrays", actual: null });
  } else if (JSON.stringify(model.classes) !== JSON.stringify(forest.classes)) {
    issues.push({ field: "model.classes", expected: model.classes, actual: forest.classes });
  }
  if (model.n_features !== forest.n_features || fsSpec.dimension !== forest.n_features) {
    issues.push({
      field: "dimension",
      expected: forest.n_features,
      actual: { model: model.n_features, feature_spec: fsSpec.dimension },
    });
  }
  if (model.n_estimators !== forest.n_trees) {
    issues.push({ field: "n_estimators", expected: model.n_estimators, actual: forest.n_trees });
  }
  if (Array.isArray(model.classes) && model.classes.length !== forest.n_classes) {
    issues.push({ field: "n_classes", expected: model.classes.length, actual: forest.n_classes });
  }
  if (issues.length) {
    throw new BundleValidationError("bundle_manifest_inconsistent", JSON.stringify(issues), { issues });
  }

  validateForest(forest);
  const counts = forestCounts(forest);
  if (manifest.forest?.counts) {
    for (const key of Object.keys(counts)) {
      if (manifest.forest.counts[key] !== counts[key]) {
        throw new BundleValidationError(
          "forest_counts_mismatch",
          `${key}: manifest ${manifest.forest.counts[key]} != computed ${counts[key]}`,
        );
      }
    }
  }

  const specIssues = featureSpecIssues(manifest);
  if (specIssues.length) {
    throw new BundleValidationError(
      "feature_spec_inconsistent",
      JSON.stringify(specIssues),
      { issues: specIssues },
    );
  }
  if (expect) {
    const expectedIssues = compatibilityIssues(manifest, expect);
    if (expectedIssues.length) throw new ModelCompatibilityError(expectedIssues);
  }

  return new BundleModel(manifest, forest, {
    bundleDir,
    manifestPath,
    manifestSha256,
    forestSha256,
  });
}

/** Load a bundle through the index entry (manifest sha pinned by bundle_index.json). */
export function loadModelFromIndex(indexPath, bundleId, options = {}) {
  const idx = JSON.parse(fs.readFileSync(indexPath, "utf8"));
  const entry = (idx.exported_bundles || []).find((e) => e.bundle_id === bundleId);
  if (!entry) {
    throw new BundleValidationError("bundle_not_in_index", `${bundleId} not in ${indexPath}`);
  }
  const bundleDir = path.resolve(path.dirname(indexPath), entry.path);
  const manifestPath = path.join(bundleDir, "manifest.json");
  const actual = sha256Hex(fs.readFileSync(manifestPath));
  if (actual !== entry.manifest_sha256) {
    throw new BundleValidationError(
      "manifest_digest_mismatch",
      `index ${entry.manifest_sha256} != actual ${actual} for ${bundleId}`,
    );
  }
  const allowFixture = entry.fixture === true ? options.allowFixture : options.allowFixture;
  return loadModel(bundleDir, { ...options, allowFixture });
}
