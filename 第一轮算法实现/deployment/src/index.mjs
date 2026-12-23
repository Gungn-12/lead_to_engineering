// A17 · public JavaScript entry surface (7A model inference + 7B shadow stream).
// Offline Node only: no App import, no device IO, no persistence.

export {
  A17Error,
  BundleValidationError,
  ModelCompatibilityError,
  FeatureInputError,
  A17NotImplementedError,
  IngestContractError,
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

// ---------------------------------------------------------------- 7B
export {
  SMB1DecodeError,
  SMB1_PREFIX,
  HEADER_BYTES,
  CRC_BYTES,
  FLAG_EMG,
  FLAG_IMU,
  FLAG_FLEX,
  FLAG_MAG,
  EMG_SCALE_UV_PER_LSB,
  ACCEL_SCALE_M_S2_PER_LSB,
  GYRO_SCALE_RAD_S_PER_LSB,
  MAG_SCALE_UT_PER_LSB,
  crc16Ccitt,
  sampleTimeUs,
  decodeLine,
  tryDecodeLine,
  summarizeBlock,
} from "./smb1.mjs";

export { IngestState, DEFAULT_INGEST_CONFIG } from "./ingest_state.mjs";

export {
  DetectorState,
  DetectorStateError,
  BIN_MS as STREAM_BIN_MS,
  REST_BINS,
  PERIOD_MS as STREAM_PERIOD_MS,
} from "./detector_stream.mjs";

export { ShadowSession, runShadowReplay } from "./shadow_session.mjs";

export { routePaths, flexGate, noFlexFallback } from "./routing_7b.mjs";

// ---------------------------------------------------------------- 7C
export {
  A16_PROMPT_CONFIG,
  decideFeedback,
  PromptLedger,
  AudioPromptScheduler,
  PromptInputError,
  pyCanonicalJson,
} from "./prompt_governor.mjs";

export {
  A17_MODES,
  RuntimeModeError,
  RuntimeModeController,
} from "./runtime_mode.mjs";

// --------------------------------------------------------- round-2 narrow ports
export { RepetitionLedger, createRepetitionLedger } from "./repetition_ledger.mjs";
export {
  A11_HISTORICAL_CONFIG,
  turnCandidates,
  resolvePhases,
  turn_candidates,
  resolve_phases,
} from "./phase_stage.mjs";
export {
  A16_REVIEW_CONFIG,
  getReference,
  updateReference,
  reviewResponse,
  get_reference,
  update_reference,
  review_response,
} from "./coaching_reference.mjs";

import { A17Error } from "./errors.mjs";
import { ShadowSession } from "./shadow_session.mjs";

let _shadowRuntime = null;

/**
 * Explicitly install the 7B *shadow-only* runtime used by the contract names
 * processBlock()/finalizeSet().  Read-only shadow: zero ledger/count writes,
 * zero prompts, zero audio.  There is no takeover path in 7B.
 */
export function configureShadowRuntime(options) {
  _shadowRuntime = new ShadowSession(options);
  return _shadowRuntime;
}

export function getShadowRuntime() {
  return _shadowRuntime;
}

export function resetShadowRuntime() {
  _shadowRuntime = null;
}

export function processBlock(block, options = {}) {
  if (_shadowRuntime === null) {
    throw new A17Error(
      "A17_SHADOW_NOT_CONFIGURED",
      "call configureShadowRuntime({model, sessionId, sourceIds}) first; 7B is shadow-only (read-only), no takeover",
    );
  }
  return _shadowRuntime.processBlock(block, options);
}

export function finalizeSet() {
  if (_shadowRuntime === null) {
    throw new A17Error(
      "A17_SHADOW_NOT_CONFIGURED",
      "call configureShadowRuntime({model, sessionId, sourceIds}) first; 7B is shadow-only (read-only), no takeover",
    );
  }
  return _shadowRuntime.finalizeSet();
}
