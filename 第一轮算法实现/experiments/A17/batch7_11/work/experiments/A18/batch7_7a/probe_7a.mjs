#!/usr/bin/env node
// A18 independent 7A numerical / rejection probe (read-only; writes to A18 path).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadModel, argmaxFirst, processBlock, finalizeSet } from "../../../deployment/src/index.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const E = path.resolve(HERE, "../../..");
const OUT = path.join(HERE, "node_facts_7a.json");
const index = JSON.parse(fs.readFileSync(path.join(E, "models/bundles/bundle_index.json"), "utf8"));

function maxAbs(a, b) {
  if (a.length !== b.length) return Infinity;
  let m = 0;
  for (let i = 0; i < a.length; i += 1) m = Math.max(m, Math.abs(a[i] - b[i]));
  return m;
}
function errorDetail(fn) {
  try { fn(); return { threw: false }; }
  catch (e) {
    return { threw: true, name: e.name, code: e.code ?? null, message: String(e.message),
             issues: e.issues ?? null };
  }
}
const out = {
  schema_version: "a18.batch7_7a.node_facts.v1",
  node_version: process.version,
  node_platform: `${process.platform}-${process.arch}`,
  index: {
    bundle_count: index.bundle_count, fixture_count: index.fixture_count,
    exported_len: index.exported_bundles.length,
    real_ids: index.exported_bundles.filter((x) => !x.fixture).map((x) => x.bundle_id).sort(),
    fixture_ids: index.exported_bundles.filter((x) => x.fixture).map((x) => x.bundle_id).sort(),
    a05_unavailable: index.a05_unavailable,
    not_exported_reasons: index.not_exported.map((x) => x.reason_code),
  },
};

// --- fixture thresholds / float32 adjacency / tie ---
const fdir = path.join(E, "models/bundles/fixtures/a17_fixed_tree_fixture_v1");
const tdir = path.join(E, "models/bundles/fixtures/a17_tie_fixture_v1");
out.fixture_default_rejected = errorDetail(() => loadModel(fdir));
const fm = loadModel(fdir, { allowFixture: true });
const eq = fm.predict([1.0, 0.0]);
const upv = 1.0000001192092896;
const downv = 0.9999999403953552;
const up = fm.predict([upv, 0.0]);
const down = fm.predict([downv, 0.0]);
const f64next = fm.predict([1.0000000000000002, 0.0]);
const beta = fm.predict([2.0, -2.0]);
const yUp = fm.predict([2.0, -1.9999998807907104]);
const tm = loadModel(tdir, { allowFixture: true });
const tie = tm.predict([1.0]);
const nonTie = tm.predict([2.0]);
out.fixed_fixture = {
  equality_predicted_class: eq.predictedClass, equality_probabilities: eq.probabilities,
  equality_tie: eq.tie, equality_top_gap: eq.topGap,
  next_float32_up_class: up.predictedClass, next_float32_up_probabilities: up.probabilities,
  next_float32_down_class: down.predictedClass,
  next_float32_down_same_as_equal: maxAbs(down.probabilities, eq.probabilities) === 0,
  float64_next_same_as_equal: maxAbs(f64next.probabilities, eq.probabilities) === 0,
  beta_eq_predicted_class: beta.predictedClass, beta_eq_probability: beta.probabilities[1],
  y_next_up_class: yUp.predictedClass,
  y_next_up_changed: yUp.predictedClass !== beta.predictedClass,
};
out.tie_fixture = {
  x_eq_1_predicted: tie.predictedClass, x_eq_1_index: tie.predictedClassIndex,
  x_eq_1_probabilities: tie.probabilities, x_eq_1_tie: tie.tie, x_eq_1_top_gap: tie.topGap,
  x_eq_2_predicted: nonTie.predictedClass, x_eq_2_probabilities: nonTie.probabilities, x_eq_2_tie: nonTie.tie,
  argmax_gap_exact_tie_true: argmaxFirst([0.5, 0.5 - 1e-12], ["a", "b"]).tie,
  argmax_gap_2e12_true: argmaxFirst([0.5, 0.5 - 2e-12], ["a", "b"]).tie,
  argmax_equal_first_class: argmaxFirst([0.5, 0.5], ["a", "b"]).predictedClass,
};

// --- real threshold cases (Python gold in the A17 real_threshold_cases file) ---
const cases = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7a/real_threshold_cases_7a.json"), "utf8"));
out.real_threshold_cases = [];
for (const c of cases.cases) {
  const m = loadModel(path.join(E, "models/bundles", c.bundle_id));
  const rec = { id: c.id, bundle_id: c.bundle_id, threshold: c.node.threshold,
                threshold_is_float32_exact: c.threshold_is_float32_exact };
  if (c.bundle_id === "a10_emg_flex_ws_full") {
    rec.variants = {};
    for (const variant of ["equal", "next_float32_up", "next_float32_down"]) {
      const p = m.predict(c.vectors[variant]);
      rec.variants[variant] = {
        predicted_class: p.predictedClass,
        predicted_class_matches_python: p.predictedClass === c.python_predicted_class[variant],
        max_abs_probability_diff_vs_python: maxAbs(p.probabilities, c.python_probabilities[variant]),
        probabilities: p.probabilities,
      };
    }
    rec.equal_equals_down = maxAbs(rec.variants.equal.probabilities, rec.variants.next_float32_down.probabilities) === 0;
    rec.up_changed = maxAbs(rec.variants.equal.probabilities, rec.variants.next_float32_up.probabilities) > 1e-4;
  } else {
    rec.variants = {};
    for (const variant of ["equal", "next_float32_up", "next_float32_down"]) {
      const p = m.positiveProbability(c.vectors[variant])[0];
      rec.variants[variant] = {
        positive_probability: p,
        abs_diff_vs_python: Math.abs(p - c.python_positive_probability[variant]),
      };
    }
    rec.equal_equals_down = rec.variants.equal.positive_probability === rec.variants.next_float32_down.positive_probability;
    rec.up_changed = Math.abs(rec.variants.equal.positive_probability - rec.variants.next_float32_up.positive_probability) > 1e-4;
  }
  out.real_threshold_cases.push(rec);
}

// --- compatibility rejection and scope guards ---
out.mdf_expect_mismatch = errorDetail(() => loadModel(
  path.join(E, "models/bundles/a10_emg_flex_ws_full"),
  { expect: { mdf_profile: "history_bin256" } },
));
out.mdf_expect_correct = errorDetail(() => loadModel(
  path.join(E, "models/bundles/a10_emg_flex_ws_full"),
  { expect: { mdf_profile: "welch_v04" } },
));
out.process_block = errorDetail(() => processBlock());
out.finalize_set = errorDetail(() => finalizeSet());

fs.writeFileSync(OUT, JSON.stringify(out, null, 2) + "\n");
console.log(JSON.stringify({
  out, node_version: process.version, node_platform: oldPlatform(),
  fixed_eq: out.fixed_fixture.equality_predicted_class, tie: out.tie_fixture.x_eq_1_predicted,
  thresholds_ok: out.real_threshold_cases.every((c) => c.equal_equals_down && c.up_changed),
  mdf_mismatch_code: out.mdf_expect_mismatch.code,
  process_block_code: out.process_block.code,
}, null, 2));
function oldPlatform() { return `${process.platform}-${process.arch}`; }
