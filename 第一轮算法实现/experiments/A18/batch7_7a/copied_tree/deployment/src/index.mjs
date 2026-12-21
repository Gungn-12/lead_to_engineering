// A17 7A · public JavaScript entry surface (offline Node, no App import, no IO
// side effects other than reading the bundles the caller asks for).

export {
  A17Error,
  BundleValidationError,
  ModelCompatibilityError,
  FeatureInputError,
  A17NotImplementedError,
} from "./errors.mjs";

export {
  BUNDLE_SCHEMA_VERSION,
  KNOWN_MDF_PROFILES,
  BundleModel,
  loadModel,
  loadModelFromIndex,
  compatibilityIssues,
  sha256Hex,
} from "./model.mjs";

export {
  FOREST_SCHEMA_VERSION,
  CLASS_TIE_EPSILON,
  validateForest,
  forestCounts,
  predictForestProba,
  argmaxFirst,
} from "./forest.mjs";

export { welchV04, hannPeriodic, welchWindowCount, fftRadix2, rfft } from "./welch_v04.mjs";

export {
  wholeSessionFeatures,
  median,
  medianSorted,
  percentileLinear,
  relativeProfile,
  WS_NAMES,
  WS_UNITS,
  WHOLE_SESSION_PROFILE,
  WHOLE_SESSION_FEATURE_ID,
  WHOLE_SESSION_FEATURE_VERSION,
} from "./whole_session.mjs";

export {
  buildBaseFeatures,
  buildCausalWindowFeatures,
  expectedFeatureNames,
  CAUSAL_OFFSETS,
  MODE_COMPONENTS,
  MODES,
  BASE_FEATURES,
  BASE_DIMS,
  SAMPLES_PER_BIN,
} from "./detection_features.mjs";

export { hysteresisSegments, causalActiveMask } from "./thresholds.mjs";

export { classifyWholeSession, scoreCausalBins } from "./inference.mjs";

import { notImplementedStep } from "./inference.mjs";

/**
 * Reserved public names (contracts/v1/INTERFACES.md section 10).  7A only
 * delivers the model export + inference layer; the streaming flow, candidate
 * events and set finalization are 7B and intentionally not implemented.
 */
export function processBlock() {
  return notImplementedStep("processBlock");
}

export function finalizeSet() {
  return notImplementedStep("finalizeSet");
}
