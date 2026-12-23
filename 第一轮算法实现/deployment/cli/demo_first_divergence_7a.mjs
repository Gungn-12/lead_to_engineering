#!/usr/bin/env node
// A17 7A · save the minimal failing input + first divergence for the comparator.
// Mutates ONE expected value of the frozen A10 vector (outside tolerance) and
// records the first field the comparator reports.  The real parity run is
// unaffected; this demo only documents deterministic failure reporting.

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { numberArrayCheck, discreteCheck } from "../src/compare.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const EVIDENCE_DIR = process.env.A17_EVIDENCE_DIR
  ? path.resolve(E, process.env.A17_EVIDENCE_DIR)
  : path.join(E, "experiments/A17/7a");
fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
const outAbs = path.join(EVIDENCE_DIR, "first_divergence_demo.json");
const out = path.relative(E, outAbs);

const expectedDoc = JSON.parse(
  fs.readFileSync(path.join(E, "experiments/A00/batch7_prepare/python_expected_outputs.v1.json"), "utf8"),
);
const parity = JSON.parse(
  fs.readFileSync(path.join(EVIDENCE_DIR, "node_parity_7a_result.json"), "utf8"),
);
const expected = expectedDoc.nodes.a07_whole_session_features_and_a10_classification.feature_node.values;
const actual = parity.js_outputs.a10.feature_values;
const tol = { rtol: 1e-9, atol: 1e-12 };

const mutated = expected.slice();
const idx = 2; // flex_delta_p10_ADC
mutated[idx] = mutated[idx] + 1e-6; // outside tolerance (abs 1e-6 >> 1e-12)
const floatCheck = numberArrayCheck(actual, mutated, tol, "a10.feature.values", "a10.feature.values");

const classCheck = discreteCheck(
  "curl",
  "lateral_raise",
  "a10.class.predicted_class",
  "a10.class.predicted_class",
);

const demo = {
  schema_version: "a17.7a.first_divergence_demo.v1",
  purpose:
    "minimal failing input for the parity comparator: one expected feature value changed by +1e-6 " +
    "(and one discrete class changed) -> the FIRST divergence is the mutated index, in traversal order",
  tolerance: tol,
  float_case: {
    base_expected_vector: expected,
    mutated_index: idx,
    mutated_expected_vector: mutated,
    actual_vector: actual,
    actual_at_index: actual[idx],
    original_expected_at_index: expected[idx],
    first_divergence: floatCheck.first_divergence,
    check: floatCheck,
  },
  discrete_case: {
    expected_class: "lateral_raise",
    actual_class: "curl",
    first_divergence: classCheck.first_divergence,
    check: classCheck,
  },
};
fs.writeFileSync(outAbs, JSON.stringify(demo, null, 2) + "\n");
console.log(
  JSON.stringify(
    {
      out,
      float_first_divergence: floatCheck.first_divergence,
      discrete_first_divergence: classCheck.first_divergence,
    },
    null,
    2,
  ),
);
