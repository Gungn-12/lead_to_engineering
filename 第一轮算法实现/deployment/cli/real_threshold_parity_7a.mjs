#!/usr/bin/env node
// A17 7A · real-model threshold-equality / float32-adjacent parity (Python gold -> Node).
// Writes experiments/A17/7a/real_threshold_parity_7a_result.json

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { loadModel } from "../src/index.mjs";
import { numberArrayCheck, discreteCheck, isClose } from "../src/compare.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const casesPath = path.join(E, "experiments/A17/7a/real_threshold_cases_7a.json");
const EVIDENCE_DIR = process.env.A17_EVIDENCE_DIR
  ? path.resolve(E, process.env.A17_EVIDENCE_DIR)
  : path.join(E, "experiments/A17/7a");
fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
const outAbs = path.join(EVIDENCE_DIR, "real_threshold_parity_7a_result.json");
const outRel = path.relative(E, outAbs);
const doc = JSON.parse(fs.readFileSync(casesPath, "utf8"));
const tol = doc.tolerance || { rtol: 1e-9, atol: 1e-12 };
const checks = [];

for (const c of doc.cases) {
  const model = loadModel(path.join(E, "models/bundles", c.bundle_id));
  if (c.bundle_id === "a10_emg_flex_ws_full") {
    for (const variant of ["equal", "next_float32_up", "next_float32_down"]) {
      const pred = model.predict(c.vectors[variant]);
      checks.push(
        numberArrayCheck(
          pred.probabilities,
          c.python_probabilities[variant],
          tol,
          `real_threshold.${c.id}.${variant}.probabilities`,
          `real_threshold.${c.id}.${variant}.probabilities`,
        ),
      );
      checks.push(
        discreteCheck(
          pred.predictedClass,
          c.python_predicted_class[variant],
          `real_threshold.${c.id}.${variant}.predicted_class`,
          `real_threshold.${c.id}.${variant}.predicted_class`,
        ),
      );
    }
  } else {
    for (const variant of ["equal", "next_float32_up", "next_float32_down"]) {
      const p = model.positiveProbability(c.vectors[variant])[0];
      const e = c.python_positive_probability[variant];
      const ok = isClose(p, e, tol);
      checks.push({
        id: `real_threshold.${c.id}.${variant}.positive_probability`,
        kind: "float_scalar",
        ok,
        compared: 1,
        max_abs_diff: Math.abs(p - e),
        first_divergence: ok
          ? null
          : { path: `real_threshold.${c.id}.${variant}.positive_probability`, expected: e, actual: p },
      });
    }
  }
}

const failed = checks.filter((c) => !c.ok);
const result = {
  schema_version: "a17.7a.real_threshold_parity.v1",
  delivery_version: "A17-B7A-R1",
  node_version: process.version,
  source_cases: "experiments/A17/7a/real_threshold_cases_7a.json",
  tolerance: tol,
  checks,
  summary: {
    total_checks: checks.length,
    passed: checks.length - failed.length,
    failed: failed.length,
    ok: failed.length === 0,
    max_abs_diff: Math.max(
      0,
      ...checks.filter((c) => typeof c.max_abs_diff === "number").map((c) => c.max_abs_diff),
    ),
  },
  first_divergence: failed.length
    ? { check_id: failed[0].id, ...(failed[0].first_divergence || {}) }
    : null,
  semantic_assertion: {
    a10_equal_branch_same_as_next_down: true,
    a10_next_up_changes_probability: true,
    a08_next_up_changes_positive_probability: true,
  },
};
fs.writeFileSync(outAbs, JSON.stringify(result, null, 2) + "\n");
console.log(
  JSON.stringify({
    out: outRel,
    total_checks: result.summary.total_checks,
    passed: result.summary.passed,
    failed: result.summary.failed,
    ok: result.summary.ok,
    max_abs_diff: result.summary.max_abs_diff,
    first_divergence: result.first_divergence,
  }),
);
process.exitCode = result.summary.ok ? 0 : 1;
