#!/usr/bin/env node
// A17 7A · Python (A00 frozen expected) <-> Node parity runner on the fixed vectors.
// Writes its result JSON under experiments/A17/7a/ (or --out PATH).

import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

import {
  loadModel,
  wholeSessionFeatures,
  buildBaseFeatures,
  buildCausalWindowFeatures,
  causalActiveMask,
} from "../../deployment/src/index.mjs";
import {
  numberArrayCheck,
  discreteCheck,
  isClose,
} from "../../deployment/src/compare.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const E = path.resolve(HERE, "../..");

const FIXED_INPUT = "experiments/A00/batch7_prepare/fixed_replay_input.v1.json";
const PY_EXPECTED = "experiments/A00/batch7_prepare/python_expected_outputs.v1.json";
const DEFAULT_OUT = process.env.A17_EVIDENCE_DIR
  ? path.join(path.resolve(E, process.env.A17_EVIDENCE_DIR), "node_parity_7a_result.json")
  : "experiments/A17/7a/node_parity_7a_result.json";

function sha256(buf) {
  return crypto.createHash("sha256").update(buf).digest("hex");
}
function readJson(rel) {
  return JSON.parse(fs.readFileSync(path.resolve(E, rel), "utf8"));
}
function sha256File(rel) {
  return sha256(fs.readFileSync(path.resolve(E, rel)));
}

function parseArgs(argv) {
  const args = { out: DEFAULT_OUT, quiet: false };
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === "--out") args.out = argv[++i];
    else if (argv[i] === "--quiet") args.quiet = true;
    else throw new Error(`unknown argument ${argv[i]}`);
  }
  return args;
}

function pythonJsonStringListSha(names) {
  // mirrors Python json.dumps(list(names)): comma + space between strings
  const text = "[" + names.map((n) => JSON.stringify(n)).join(", ") + "]";
  return sha256(Buffer.from(text, "utf8"));
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  const fixed = readJson(FIXED_INPUT);
  const expected = readJson(PY_EXPECTED);
  const tol = { rtol: 1e-9, atol: 1e-12 };
  const fixedSha = sha256File(FIXED_INPUT);
  const expectedSha = sha256File(PY_EXPECTED);
  if (expected.fixed_replay_input_sha256 && expected.fixed_replay_input_sha256 !== fixedSha) {
    throw new Error("fixed replay input sha does not match python expected input sha");
  }
  const samplePath = fixed.a10_whole_session.input_path;
  const sampleSha = sha256File(samplePath);
  if (sampleSha !== fixed.a10_whole_session.input_sha256) {
    throw new Error("A10 whole-session sample sha mismatch");
  }
  const sample = readJson(samplePath);

  const checks = [];
  const firstDivergenceRef = { value: null };
  function push(check) {
    checks.push(check);
    if (!check.ok && firstDivergenceRef.value === null) {
      firstDivergenceRef.value = {
        check_id: check.id,
        ...(check.first_divergence || { path: check.id }),
      };
    }
    return check;
  }

  // ------------------------------------------------------------------ A10
  const a10Expected = expected.nodes.a07_whole_session_features_and_a10_classification;
  const a10Features = wholeSessionFeatures(
    { emg: sample.input.signals.emg, flex: sample.input.signals.flex },
    fixed.a10_whole_session.rep,
  );
  if (a10Features.status !== "available") {
    throw new Error(`A10 whole-session features unavailable: ${a10Features.reason}`);
  }
  const a10Model = loadModel("models/bundles/a10_emg_flex_ws_full", {
    expect: {
      model_id: "a10_emg_flex_ws_full",
      model_version: "2.0.0",
      feature_id: "a10_emg_flex_lr_14d_whole_session",
      feature_version: "2.0.0+welch-v04",
      feature_scope: "whole_session",
      mdf_profile: "welch_v04",
      branch: "raw",
      sampling_rate_hz: 500,
      window_type: "hann_periodic",
      window_samples: 256,
      overlap_samples: 128,
      band_hz: [20, 210],
      algorithm_version: "welch_v04",
      dimension: 14,
      streaming_eligible: false,
    },
  });
  const a10Pred = a10Model.predict(a10Features.values);

  push(
    numberArrayCheck(
      a10Features.values,
      a10Expected.feature_node.values,
      tol,
      "a10.feature.values",
      "a10.feature.values",
      { tolerance: tol },
    ),
  );
  push(
    discreteCheck(
      a10Features.names,
      a10Expected.feature_node.names,
      "a10.feature.names",
      "a10.feature.names",
    ),
  );
  push(
    discreteCheck(
      a10Features.units,
      a10Expected.feature_node.units,
      "a10.feature.units",
      "a10.feature.units",
    ),
  );
  push(
    discreteCheck(
      a10Features.n_windows,
      a10Expected.feature_node.diagnostics_subset.welch_n_windows,
      "a10.feature.n_windows",
      "a10.feature.n_windows",
    ),
  );
  push(
    discreteCheck(
      a10Features.window_start_ms,
      a10Expected.feature_node.diagnostics_subset.welch_window_start_ms,
      "a10.feature.window_start_ms",
      "a10.feature.window_start_ms",
    ),
  );
  const a10ExpectedProbs = a10Expected.probability_class_node.class_order.map(
    (label) => a10Expected.probability_class_node.probabilities[label],
  );
  push(
    numberArrayCheck(
      a10Pred.probabilities,
      a10ExpectedProbs,
      tol,
      "a10.class.probabilities",
      "a10.class.probabilities",
      { tolerance: tol, class_order: a10Expected.probability_class_node.class_order },
    ),
  );
  push(
    discreteCheck(
      a10Pred.classOrder,
      a10Expected.probability_class_node.class_order,
      "a10.class.class_order",
      "a10.class.class_order",
    ),
  );
  push(
    discreteCheck(
      a10Pred.predictedClass,
      a10Expected.probability_class_node.predicted_class,
      "a10.class.predicted_class",
      "a10.class.predicted_class",
    ),
  );
  {
    const a = a10Pred.confidence;
    const e = a10Expected.probability_class_node.confidence;
    const ok = isClose(a, e, tol);
    push({
      id: "a10.class.confidence",
      kind: "float_scalar",
      ok,
      compared: 1,
      max_abs_diff: Math.abs(a - e),
      first_divergence: ok ? null : { path: "a10.class.confidence", expected: e, actual: a },
    });
  }

  // ------------------------------------------------------------------ A08
  const a08Expected = expected.nodes.a08_causal_streaming;
  const raw = fixed.a08_causal_streaming;
  const built = buildBaseFeatures({ emg: raw.emg, imu: raw.imu, flex: raw.flex });
  const jsA08 = {};
  const modes = Object.keys(a08Expected.modes);
  for (const mode of modes) {
    const exp = a08Expected.modes[mode];
    const model = loadModel(`models/bundles/a08_causal_streaming_${mode}`, {
      expect: {
        feature_version: exp.feature_version,
        dimension: exp.feature_dimension,
        mode,
        profile: "causal_streaming",
        streaming_eligible: true,
      },
    });
    const rows = buildCausalWindowFeatures(built.base, mode);
    const tail = rows.slice(50, 55);
    if (tail.length !== 5) throw new Error(`${mode}: tail length ${tail.length}`);
    const tailPlain = tail.map((row) => Array.from(row));
    // float32 little-endian digest of the 5xdim tail matrix
    const buf = Buffer.alloc(5 * rows[0].length * 4);
    let off = 0;
    for (const row of tail) {
      for (let c = 0; c < row.length; c += 1) {
        buf.writeFloatLE(row[c], off);
        off += 4;
      }
    }
    const tailSha = sha256(buf);
    const positive = model.positiveProbability(rows);
    const probsTail = positive.slice(50, 55);
    const mask = causalActiveMask(positive, model.manifest.model.thresholds, 50);
    const activeTail = mask.active.slice(50, 55);
    const names = model.featureNames;
    const namesSha = pythonJsonStringListSha(names);

    push(
      discreteCheck(
        model.modelId,
        exp.model_id,
        `a08.${mode}.model_id`,
        `a08.${mode}.model_id`,
      ),
    );
    push(
      discreteCheck(
        model.modelVersion,
        exp.model_version,
        `a08.${mode}.model_version`,
        `a08.${mode}.model_version`,
      ),
    );
    push(
      discreteCheck(
        model.manifest.feature_spec.feature_version,
        exp.feature_version,
        `a08.${mode}.feature_version`,
        `a08.${mode}.feature_version`,
      ),
    );
    push(
      discreteCheck(
        model.featureNames.length,
        exp.feature_dimension,
        `a08.${mode}.feature_dimension`,
        `a08.${mode}.feature_dimension`,
      ),
    );
    push(
      discreteCheck(
        namesSha,
        exp.feature_names_sha256,
        `a08.${mode}.feature_names_sha256`,
        `a08.${mode}.feature_names_sha256`,
      ),
    );
    push(
      numberArrayCheck(
        tailPlain.flat(),
        exp.feature_tail_bins_50_54.flat(),
        tol,
        `a08.${mode}.feature.tail_50_54`,
        `a08.${mode}.feature.tail_50_54`,
        { tolerance: tol, shape: [5, rows[0].length] },
      ),
    );
    push(
      discreteCheck(
        tailSha,
        exp.feature_tail_bins_50_54_sha256_float32,
        `a08.${mode}.feature.tail_sha256_float32`,
        `a08.${mode}.feature.tail_sha256_float32`,
      ),
    );
    push(
      numberArrayCheck(
        probsTail,
        exp.probabilities_bins_50_54,
        tol,
        `a08.${mode}.probability.bins_50_54`,
        `a08.${mode}.probability.bins_50_54`,
        { tolerance: tol },
      ),
    );
    push(
      discreteCheck(
        activeTail,
        exp.active_bins_50_54,
        `a08.${mode}.class.active_bins_50_54`,
        `a08.${mode}.class.active_bins_50_54`,
      ),
    );
    push(
      discreteCheck(
        mask.segments.length,
        exp.n_candidates,
        `a08.${mode}.class.n_candidates_from_segments`,
        `a08.${mode}.class.n_candidates_from_segments`,
      ),
    );
    push(
      discreteCheck(
        model.streamingEligible,
        exp.streaming_eligible,
        `a08.${mode}.streaming_eligible`,
        `a08.${mode}.streaming_eligible`,
      ),
    );
    jsA08[mode] = {
      model_id: model.modelId,
      feature_dimension: rows[0].length,
      feature_tail_bins_50_54: tailPlain,
      feature_tail_sha256_float32: tailSha,
      probabilities_bins_50_54: probsTail,
      active_bins_50_54: activeTail,
      n_candidates_from_segments: mask.segments.length,
      segments: mask.segments,
    };
  }

  const failed = checks.filter((c) => !c.ok);
  const maxAbs = Math.max(
    0,
    ...checks.filter((c) => typeof c.max_abs_diff === "number").map((c) => c.max_abs_diff),
  );
  const result = {
    schema_version: "a17.7a.node_parity.v1",
    delivery_version: "A17-B7A-R1",
    owner: "A17",
    node_version: process.version,
    node_platform: `${process.platform}-${process.arch}`,
    inputs: {
      fixed_replay_input: FIXED_INPUT,
      fixed_replay_input_sha256: fixedSha,
      python_expected_outputs: PY_EXPECTED,
      python_expected_outputs_sha256: expectedSha,
      a10_whole_session_sample: samplePath,
      a10_whole_session_sample_sha256: sampleSha,
    },
    tolerance: {
      rtol: tol.rtol,
      atol: tol.atol,
      rule: "abs(a-e) <= max(atol, rtol*max(abs(a),abs(e))); discrete fields exact",
    },
    checks,
    summary: {
      total_checks: checks.length,
      passed: checks.length - failed.length,
      failed: failed.length,
      ok: failed.length === 0,
      max_abs_diff_any_float: maxAbs,
    },
    first_divergence: firstDivergenceRef.value,
    js_outputs: {
      a10: {
        feature_values: a10Features.values,
        n_windows: a10Features.n_windows,
        window_start_ms: a10Features.window_start_ms,
        probabilities: a10Pred.probabilities,
        class_order: a10Pred.classOrder,
        predicted_class: a10Pred.predictedClass,
        confidence: a10Pred.confidence,
        top_gap: a10Pred.topGap,
        tie: a10Pred.tie,
      },
      a08_rest_reference: built.rest_reference,
      a08: jsA08,
    },
    not_compared_in_7a: [
      "A08 candidate detail fields (candidate_id, available_at_ms, event_time_ms, onset_available_at_ms, status, reason, complete) are 7B",
      "A10 A11 payload / events are downstream of 7A and not part of this parity result",
      "A08 warmup NaN publication is a downstream view; 7A computes raw probabilities for all bins and zeroes warmup only inside the hysteresis scan",
    ],
  };

  const outPath = path.resolve(E, args.out);
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.writeFileSync(outPath, JSON.stringify(result, null, 2) + "\n");
  if (!args.quiet) {
    console.log(
      JSON.stringify(
        {
          out: args.out,
          node_version: process.version,
          total_checks: result.summary.total_checks,
          passed: result.summary.passed,
          failed: result.summary.failed,
          ok: result.summary.ok,
          max_abs_diff_any_float: maxAbs,
          first_divergence: result.first_divergence,
        },
        null,
        2,
      ),
    );
  }
  return result.summary.ok ? 0 : 1;
}

process.exitCode = main();
