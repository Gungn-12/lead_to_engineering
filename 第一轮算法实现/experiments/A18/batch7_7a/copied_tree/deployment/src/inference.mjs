// A17 7A · high-level pure inference helpers over the fixed-vocabulary bundles.
// These are fixed-array scoring helpers; no streaming state is owned here.

import { A17NotImplementedError, FeatureInputError } from "./errors.mjs";
import { wholeSessionFeatures } from "./whole_session.mjs";
import {
  buildBaseFeatures,
  buildCausalWindowFeatures,
  MODE_COMPONENTS,
} from "./detection_features.mjs";
import { causalActiveMask } from "./thresholds.mjs";

/**
 * A10 whole-session (repetition-level) inference: features -> forest -> class.
 * @returns {{status:string, reason?:string|null, ...}}
 */
export function classifyWholeSession(model, signals, rep) {
  if (model?.modelKind !== "repetition_classifier") {
    throw new FeatureInputError(
      "wrong_model_kind",
      `classifyWholeSession needs a repetition_classifier bundle, got ${model?.modelKind}`,
    );
  }
  const features = wholeSessionFeatures(signals, rep);
  if (features.status !== "available") {
    return {
      status: "unavailable",
      reason: features.reason,
      feature_values: null,
      probabilities: null,
      predictedClass: null,
      classOrder: model.classes.slice(),
      model_id: model.modelId,
      model_version: model.modelVersion,
      feature_version: model.manifest.feature_spec.feature_version,
      diagnostics: features.diagnostics,
    };
  }
  const decision = model.predict(features.values);
  return {
    status: "available",
    reason: null,
    feature_values: features.values,
    feature_names: features.names,
    feature_units: features.units,
    n_windows: features.n_windows,
    window_start_ms: features.window_start_ms,
    probabilities: decision.probabilities,
    classOrder: decision.classOrder,
    predictedClass: decision.predictedClass,
    predictedClassIndex: decision.predictedClassIndex,
    confidence: decision.confidence,
    topGap: decision.topGap,
    tie: decision.tie,
    model_id: model.modelId,
    model_version: model.modelVersion,
    feature_version: model.manifest.feature_spec.feature_version,
  };
}

/**
 * A08 causal fixed-array scoring: all complete bins -> trailing-5 feature rows
 * (float32) -> per-bin positive probability.  Warmup bins are still scored in
 * ``probabilities_all_bins`` but the returned active mask applies the warmup
 * zeroing + hysteresis exactly like the Python fixed-vector reference.
 * NOTE: this is not the 7B streaming state machine.
 */
export function scoreCausalBins(model, raw, options = {}) {
  if (model?.modelKind !== "activity_detector") {
    throw new FeatureInputError(
      "wrong_model_kind",
      `scoreCausalBins needs an activity_detector bundle, got ${model?.modelKind}`,
    );
  }
  const mode = model.manifest.feature_spec.mode;
  if (!MODE_COMPONENTS[mode]) {
    throw new FeatureInputError("unknown_mode", `unknown mode ${mode}`);
  }
  const built = buildBaseFeatures(raw);
  if (built.n_bins !== (raw.emg.length / 50)) {
    throw new FeatureInputError("bin_count_mismatch", "built bin count mismatch");
  }
  const rows = buildCausalWindowFeatures(built.base, mode);
  const positive = model.positiveProbability(rows);
  const warmupBins = options.warmupBins ?? model.manifest.feature_spec.warmup_bins ?? 50;
  const thresholds = options.thresholds ?? model.manifest.model.thresholds;
  const mask = causalActiveMask(positive, thresholds, warmupBins);
  return {
    mode,
    n_bins: built.n_bins,
    rest_reference: built.rest_reference,
    features: rows,
    probabilities_all_bins: positive,
    active_mask: mask.active,
    segments: mask.segments,
    warmup_bins: warmupBins,
    thresholds_used: {
      enter: thresholds.enter,
      exit: thresholds.exit,
      confirm_frames: thresholds.confirm_frames,
    },
  };
}

export function notImplementedStep(step) {
  throw new A17NotImplementedError(
    "A17_7B_NOT_IMPLEMENTED",
    `${step} belongs to the 7B streaming/event delivery and is intentionally absent from 7A`,
    { step, delivery_version: "A17-B7A-R1" },
  );
}
