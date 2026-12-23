// A17 7A · flat-tree forest inference (identical to the sklearn RandomForest
// tree traversal: float32 input, float64 threshold, `x <= threshold` -> left).

import { BundleValidationError, FeatureInputError } from "./errors.mjs";

export const FOREST_SCHEMA_VERSION = "a17.forest_flat.v1";
export const CLASS_TIE_EPSILON = 1e-12;

export function forestCounts(forest) {
  let nNodes = 0;
  let nLeaves = 0;
  for (const tree of forest.trees) {
    nNodes += tree.n_nodes;
    for (let i = 0; i < tree.n_nodes; i += 1) {
      if (tree.children_left[i] === -1) nLeaves += 1;
    }
  }
  return { n_trees: forest.n_trees, n_nodes: nNodes, n_leaves: nLeaves };
}

/**
 * Structural validation of the exported flat forest. Throws BundleValidationError.
 */
export function validateForest(forest) {
  if (!forest || typeof forest !== "object") {
    throw new BundleValidationError("forest_not_object", "forest.json is not an object");
  }
  if (forest.schema_version !== FOREST_SCHEMA_VERSION) {
    throw new BundleValidationError(
      "forest_schema_mismatch",
      `forest schema ${String(forest.schema_version)} != ${FOREST_SCHEMA_VERSION}`,
    );
  }
  const nFeatures = forest.n_features;
  const nClasses = forest.n_classes;
  if (!Number.isInteger(nFeatures) || nFeatures < 1) {
    throw new BundleValidationError("forest_invalid_n_features", String(nFeatures));
  }
  if (!Number.isInteger(nClasses) || nClasses < 1) {
    throw new BundleValidationError("forest_invalid_n_classes", String(nClasses));
  }
  if (!Array.isArray(forest.classes) || forest.classes.length !== nClasses) {
    throw new BundleValidationError("forest_classes_length_mismatch", "classes length != n_classes");
  }
  if (!Array.isArray(forest.trees) || forest.trees.length !== forest.n_trees) {
    throw new BundleValidationError("forest_tree_count_mismatch", "trees length != n_trees");
  }
  for (let ti = 0; ti < forest.trees.length; ti += 1) {
    const t = forest.trees[ti];
    const n = t.n_nodes;
    if (!Number.isInteger(n) || n < 1) {
      throw new BundleValidationError("forest_tree_invalid_node_count", `tree ${ti}`);
    }
    const names = ["children_left", "children_right", "feature", "threshold", "value", "n_node_samples"];
    for (const key of names) {
      if (!Array.isArray(t[key]) || t[key].length !== n) {
        throw new BundleValidationError(
          "forest_array_length_mismatch",
          `tree ${ti} ${key} length != n_nodes (${n})`,
        );
      }
    }
    for (let i = 0; i < n; i += 1) {
      const left = t.children_left[i];
      const right = t.children_right[i];
      if (left === -1 || right === -1) {
        if (!(left === -1 && right === -1)) {
          throw new BundleValidationError("forest_leaf_sentinel_mismatch", `tree ${ti} node ${i}`);
        }
        const row = t.value[i];
        if (!Array.isArray(row) || row.length !== nClasses) {
          throw new BundleValidationError("forest_value_width_mismatch", `tree ${ti} node ${i}`);
        }
        let sum = 0;
        for (const v of row) {
          if (typeof v !== "number" || !Number.isFinite(v) || v < 0) {
            throw new BundleValidationError("forest_value_invalid", `tree ${ti} node ${i}`);
          }
          sum += v;
        }
        if (Math.abs(sum - 1) > 1e-9) {
          throw new BundleValidationError(
            "forest_leaf_not_normalized",
            `tree ${ti} node ${i} leaf sum=${sum}`,
          );
        }
      } else {
        if (!Number.isInteger(left) || !Number.isInteger(right)) {
          throw new BundleValidationError("forest_child_index_invalid", `tree ${ti} node ${i}`);
        }
        if (left < 0 || left >= n || right < 0 || right >= n || left === right) {
          throw new BundleValidationError("forest_child_index_invalid", `tree ${ti} node ${i}`);
        }
        const f = t.feature[i];
        if (!Number.isInteger(f) || f < 0 || f >= nFeatures) {
          throw new BundleValidationError("forest_feature_index_invalid", `tree ${ti} node ${i}`);
        }
        if (typeof t.threshold[i] !== "number" || !Number.isFinite(t.threshold[i])) {
          throw new BundleValidationError("forest_threshold_invalid", `tree ${ti} node ${i}`);
        }
      }
    }
  }
}

export function froundRow(row) {
  // Math.fround = IEEE-754 round-to-nearest-even to binary32, matching sklearn's
  // float32 input cast before tree traversal.
  const out = new Float32Array(row.length);
  for (let i = 0; i < row.length; i += 1) out[i] = row[i];
  return out;
}

/**
 * Mean leaf class distribution over all trees, in estimator order (float64).
 * @param {object} forest exported forest object
 * @param {ArrayLike<number>[]} rows one or more feature rows (float32-cast inside)
 * @returns {number[][]} probabilities per row in forest.classes order
 */
export function predictForestProba(forest, rows) {
  const nClasses = forest.n_classes;
  const nFeatures = forest.n_features;
  const result = [];
  for (const row of rows) {
    if (!row || row.length !== nFeatures) {
      throw new FeatureInputError(
        "feature_dimension_mismatch",
        `expected ${nFeatures} features, got ${row ? row.length : "null"}`,
        { expected: nFeatures, actual: row ? row.length : null },
      );
    }
    const x = froundRow(row);
    for (let j = 0; j < nFeatures; j += 1) {
      if (!Number.isFinite(x[j])) {
        throw new FeatureInputError("non_finite_features", `feature ${j} is NaN/Inf`);
      }
    }
    const acc = new Float64Array(nClasses);
    for (const t of forest.trees) {
      let node = 0;
      const left = t.children_left;
      const right = t.children_right;
      const feature = t.feature;
      const threshold = t.threshold;
      let guard = 0;
      while (left[node] !== -1) {
        node = x[feature[node]] <= threshold[node] ? left[node] : right[node];
        guard += 1;
        if (guard > t.n_nodes) {
          throw new BundleValidationError("forest_cycle_detected", "tree traversal exceeded node_count");
        }
      }
      const value = t.value[node];
      for (let k = 0; k < nClasses; k += 1) acc[k] += value[k];
    }
    const out = new Array(nClasses);
    for (let k = 0; k < nClasses; k += 1) out[k] = acc[k] / forest.n_trees;
    result.push(out);
  }
  return result;
}

/**
 * Deterministic argmax in class order (first class wins an exact tie) plus tie evidence.
 */
export function argmaxFirst(probs, classes, tieEpsilon = CLASS_TIE_EPSILON) {
  let best = 0;
  for (let i = 1; i < probs.length; i += 1) {
    if (probs[i] > probs[best]) best = i;
  }
  let second = -Infinity;
  for (let i = 0; i < probs.length; i += 1) {
    if (i !== best && probs[i] > second) second = probs[i];
  }
  const topGap = probs.length > 1 ? probs[best] - second : null;
  return {
    predictedClass: classes[best],
    predictedClassIndex: best,
    confidence: probs[best],
    topGap,
    tie: probs.length > 1 && Math.abs(probs[best] - second) <= tieEpsilon,
  };
}
