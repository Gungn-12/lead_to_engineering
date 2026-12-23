// A17 7B/7C · read-only shadow replay session: SMB1 line -> A02-like ingest ->
// A08 streaming detector -> candidate events.  It owns only in-memory state;
// it never writes a ledger, never changes a repetition count and never emits audio.
//
// REPAIR-1 (S3): construction and switchPath() now consult routePaths() with the
// supplied A04 calibration gate, availableModalities and flexPolarity; they pick
// only a route-allowed model and pass the polarity into the detector.  A
// disallowed model is never silently processed.

import path from "node:path";

import { tryDecodeLine } from "./smb1.mjs";
import { IngestState } from "./ingest_state.mjs";
import { DetectorState } from "./detector_stream.mjs";
import { A17Error } from "./errors.mjs";
import { routePaths } from "./routing_7b.mjs";
import { loadModel } from "./model.mjs";

export const ALL_MODALITIES = Object.freeze(["emg", "imu", "flex"]);

function readModelMap(models, mode) {
  if (!models) return null;
  if (models instanceof Map) return models.get(mode) || null;
  return models[mode] || null;
}

function assertActivityModel(model, label = "ShadowSession") {
  if (!model) throw new A17Error("missing_model", `${label} needs a loaded A08 streaming bundle`);
  if (model.streamingEligible !== true || model.modelKind !== "activity_detector") {
    throw new A17Error("shadow_model_not_streaming", `${label} accepts only causal streaming activity bundles`);
  }
  const mode = model.manifest.feature_spec.mode;
  if (!mode) throw new A17Error("model_mode_missing", "model manifest has no feature_spec.mode");
  return mode;
}

/** Pick a route-allowed model: primary first, then any other allowed mode, never a disallowed one. */
function resolveRouteModel({ route, providedModel, models }) {
  const candidates = [];
  if (route.primary) candidates.push(route.primary);
  for (const m of route.allowed_modes) if (!candidates.includes(m)) candidates.push(m);
  for (const mode of candidates) {
    const fromMap = readModelMap(models, mode);
    if (fromMap) {
      assertActivityModel(fromMap, "ShadowSession model map");
      if (fromMap.manifest.feature_spec.mode !== mode) {
        throw new A17Error("route_model_mode_mismatch", `models[${mode}] manifest mode mismatch`);
      }
      return { mode, model: fromMap, source: "models" };
    }
    if (providedModel && providedModel.manifest.feature_spec.mode === mode) {
      assertActivityModel(providedModel);
      return { mode, model: providedModel, source: providedModel === undefined ? "none" : "provided" };
    }
    // sibling bundle in the same models/bundles directory (e.g. a caller holds
    // the three-way bundle but the FLEX gate selects emg_imu)
    const dir = providedModel && providedModel.bundleDir;
    if (dir) {
      const sibling = path.join(path.dirname(dir), `a08_causal_streaming_${mode}`);
      try {
        const loaded = loadModel(sibling);
        if (loaded.streamingEligible === true && loaded.manifest.feature_spec.mode === mode) {
          return { mode, model: loaded, source: "sibling" };
        }
      } catch (err) {
        // try next allowed route candidate; the final error is explicit below
      }
    }
  }
  throw new A17Error(
    "A17_ROUTE_MODEL_UNAVAILABLE",
    `no streaming model is available for any route-allowed mode: allowed=${JSON.stringify(route.allowed_modes)}`,
  );
}

function normaliseFlexPolarity(raw, calibration, mode) {
  let p = raw;
  if (p === undefined || p === null) {
    p = calibration && (calibration.flex_polarity !== undefined ? calibration.flex_polarity : calibration.flexPolarity);
  }
  const hasFlex = (mode || "").split("_").includes("flex");
  if (p === undefined || p === null) {
    if (hasFlex) {
      throw new A17Error(
        "A17_FLEX_POLARITY_REQUIRED",
        "a FLEX route needs an explicit flexPolarity (+1/-1 from A04 Calibration.flex_polarity)",
      );
    }
    return 1;
  }
  if (p !== 1 && p !== -1) {
    throw new A17Error("A17_FLEX_POLARITY_INVALID", `flexPolarity must be +1 or -1, got ${JSON.stringify(p)}`);
  }
  return p;
}

export class ShadowSession {
  constructor({
    model = null,
    models = null,
    calibration = null,
    flexPolarity = undefined,
    availableModalities = ALL_MODALITIES,
    sessionId,
    sourceIds = [],
    arrivalMs = null,
  } = {}) {
    if (!model && !models) {
      throw new A17Error("missing_model", "ShadowSession needs a loaded A08 streaming bundle");
    }
    if (model) assertActivityModel(model);
    this.calibration = calibration;
    this.availableModalities = Array.from(availableModalities);
    this.route = routePaths(calibration, { availableModalities: this.availableModalities });
    if (!this.route.primary) {
      throw new A17Error("A17_NO_AVAILABLE_ROUTE", "routePaths allowed no mode for the available modalities/calibration");
    }
    const resolved = resolveRouteModel({ route: this.route, providedModel: model, models });
    this.model = resolved.model;
    this.mode = resolved.mode;
    this.modelSource = resolved.source;
    this.flexPolarity = normaliseFlexPolarity(flexPolarity, calibration, this.mode);
    this.sessionId = sessionId ?? "shadow-session";
    this.sourceIds = Array.from(sourceIds);
    this.arrivalMs = arrivalMs;
    this.ingest = new IngestState({ session_id: this.sessionId });
    this.detector = new DetectorState({
      mode: this.mode,
      model: this.model,
      sessionId: this.sessionId,
      warmupBins: 50,
      sourceIds: this.sourceIds,
      flexPolarity: this.flexPolarity,
    });
    this.step = 0;
    this.finalized = false;
    this._lastArrivalMs = null;
    this._finalResult = null;
    this.switches = [];
    this.stats = {
      blocksDecoded: 0, decodeErrors: 0, acceptedSteps: 0, duplicateSteps: 0,
      sessionMismatchSteps: 0, boxes: 0, candidates: 0,
      ledgerWrites: 0, countWrites: 0, promptWrites: 0, audioCalls: 0,
    };
  }

  /**
   * Re-route at runtime using the calibration gate / available modalities /
   * polarity.  The old detector state is discarded (new warmup/segment reset);
   * a new model must be allowed by routePaths.  Returns a summary.
   */
  switchPath({
    model = null,
    models = null,
    calibration = this.calibration,
    availableModalities = this.availableModalities,
    flexPolarity = undefined,
  } = {}) {
    if (this.finalized) {
      throw new A17Error("shadow_set_finalized", "cannot switchPath after finalizeSet");
    }
    const fromMode = this.mode;
    const route = routePaths(calibration, { availableModalities: Array.from(availableModalities) });
    if (!route.primary) {
      throw new A17Error("A17_NO_AVAILABLE_ROUTE", "routePaths allowed no mode for the switched modalities/calibration");
    }
    const resolved = resolveRouteModel({ route, providedModel: model || this.model, models });
    // S3b: the same validation as the constructor.  A new calibration without
    // flex_polarity may not inherit the old route's polarity just because the
    // old route used +1 (or -1) already.  An explicit argument is still allowed.
    const newPolarity = normaliseFlexPolarity(flexPolarity, calibration, resolved.mode);
    // interrupt any active candidate of the old path (reason=path_switch)
    let interrupted = [];
    if (typeof this.detector.interrupt === "function") interrupted = this.detector.interrupt("path_switch");
    const modeChanged = resolved.mode !== fromMode;
    const polarityChangedForFlex = resolved.mode.split("_").includes("flex") && newPolarity !== this.flexPolarity;
    this.calibration = calibration;
    this.availableModalities = Array.from(availableModalities);
    this.route = route;
    this.model = resolved.model;
    this.mode = resolved.mode;
    this.modelSource = resolved.source;
    this.flexPolarity = newPolarity;
    // S3a: keep/reuse the detector object and synchronise it with the ingest
    // indices instead of discarding the stream cursor.  For a real path change
    // (mode or FLEX polarity) apply the same soft reset as A08 switch_mode:
    // next_sample_index becomes unknown (null) and the next accepted chunk sets
    // it; next_box_index/start boundary and warmup/rest are rebuilt.  A same-mode
    // selection with the same polarity keeps the current warmup/history path.
    this.detector.mode = this.mode;
    this.detector.model = this.model;
    this.detector.flexPolarity = this.flexPolarity;
    this.detector.pathId = `a08:causal_streaming:${this.mode}`;
    if (modeChanged || polarityChangedForFlex) {
      this.detector._softResetPath("path_switch", null);
    }
    this.switches.push({ from_mode: fromMode, to_mode: this.mode, flex_polarity: this.flexPolarity, route_primary: route.primary, interrupted_candidates: interrupted.length, reset_detector: modeChanged || polarityChangedForFlex });
    return { from_mode: fromMode, to_mode: this.mode, model_source: resolved.source, flex_polarity: this.flexPolarity, route, interrupted_candidates: interrupted };
  }

  /** Alias for callers that call route switching "switchRoute". */
  switchRoute(options = {}) {
    return this.switchPath(options);
  }

  /**
   * Consume one SMB1 line (string), decoded block object, or {block, arrivalMs}/{line, arrivalMs}.
   * Returns a step record.  State mutation is internal to this shadow session only.
   */
  processBlock(input, options = {}) {
    if (this.finalized) {
      throw new A17Error("shadow_set_finalized", "finalizeSet() already called; create a new ShadowSession");
    }
    let block = input;
    let arrivalMs = options.arrivalMs ?? options.arrival_ms ?? this.arrivalMs;
    if (input && typeof input === "object" && input.block) {
      block = input.block;
      arrivalMs = input.arrivalMs ?? input.arrival_ms ?? arrivalMs;
    } else if (input && typeof input === "object" && "line" in input) {
      block = input.line;
      arrivalMs = input.arrivalMs ?? input.arrival_ms ?? arrivalMs;
    }
    if (arrivalMs !== null && arrivalMs !== undefined) this._lastArrivalMs = Number(arrivalMs);
    if (typeof block === "string" || block instanceof Uint8Array) {
      const decoded = tryDecodeLine(block, this.step);
      if (!decoded.ok) {
        this.stats.decodeErrors += 1;
        this.step += 1;
        return { status: "decode_error", diagnostic: decoded.diagnostic, boxes: [], candidates: [], ingest_status: null };
      }
      block = decoded.block;
    }
    this.stats.blocksDecoded += 1;
    const sessionId = options.sessionId ?? options.session_id ?? null;
    const ingestResult = this.ingest.pushBlock(block, { arrival_ms: arrivalMs, session_id: sessionId });
    if (ingestResult.status === "session_mismatch") {
      this.stats.sessionMismatchSteps += 1;
      this.step += 1;
      return { status: "session_mismatch", ingest_status: "session_mismatch", boxes: [], candidates: [], diagnostics: [] };
    }
    const outcome = this.detector.pushIngest(ingestResult);
    if (ingestResult.status === "duplicate") this.stats.duplicateSteps += 1;
    else if (ingestResult.status === "accepted") this.stats.acceptedSteps += 1;
    this.stats.boxes += outcome.boxes.length;
    this.stats.candidates += outcome.candidates.length;
    const cov = {};
    const covAvail = {};
    for (const ch of ["emg", "imu", "flex"]) {
      const c = this.ingest.currentCoverage(ch);
      cov[ch] = c ? c.coverage_right_ms : null;
      covAvail[ch] = c ? c.available_at_ms : null;
    }
    const record = {
      status: "ok", step: this.step, ingest_status: ingestResult.status,
      boxes: outcome.boxes, candidates: outcome.candidates, state: outcome.state,
      watermark_ms: outcome.watermarkMs, available_at_ms: outcome.availableAtMs,
      diagnostics: outcome.diagnostics, ingest_gaps: ingestResult.gaps,
      coverage_right_ms: cov, coverage_available_at_ms: covAvail,
      path_watermark_emg_imu: this.ingest.pathWatermark(["emg", "imu"])?.watermark_ms ?? null,
      path_watermark_emg_imu_flex: this.ingest.pathWatermark(["emg", "imu", "flex"])?.watermark_ms ?? null,
    };
    this.step += 1;
    return record;
  }

  /** Finish the shadow set: flush the detector tail (no samples are fabricated). */
  finalizeSet() {
    if (this.finalized) {
      if (this._finalResult !== null) {
        // A17.3b: repeat finalize must keep the terminal state of the first
        // finalize (complete/coverage/watermark/state); candidates were already
        // delivered exactly once, so only the duplicate status is new.
        const dup = JSON.parse(JSON.stringify(this._finalResult));
        dup.status = "duplicate";
        dup.candidates = [];
        return dup;
      }
      return {
        status: "duplicate", candidates: [],
        complete: this.detector.hasPartialSamples ? false : true,
        coverage_complete: !this.detector.hasPartialSamples,
      };
    }
    // S4b: at set end the ingest side may still hold out-of-order blocks.  They
    // must be resolved through the same gap/expire path and fed to the detector
    // before flushing; otherwise the final coverage is stale and "complete"
    // silently ignores the pending data.  Pending is data, not a partial box.
    const pendingBefore = { ...this.ingest.snapshot().n_pending };
    let resolvedGaps = [];
    const pendingCandidates = [];
    let guard = 0;
    while (Object.values(this.ingest.snapshot().n_pending).some((n) => n > 0)) {
      const pending = this.ingest.expirePending(this._lastArrivalMs);
      if (!pending.accepted || pending.accepted.length === 0) break;
      resolvedGaps = resolvedGaps.concat(pending.gaps || []);
      const resolvedOutcome = this.detector.pushIngest(pending);
      this.stats.boxes += resolvedOutcome.boxes.length;
      this.stats.candidates += resolvedOutcome.candidates.length;
      pendingCandidates.push(...resolvedOutcome.candidates);
      this.stats.acceptedSteps += 1;
      guard += 1;
      if (guard > 10000) break;
    }
    const pendingRemaining = { ...this.ingest.snapshot().n_pending };
    const outcome = this.detector.flush();
    this.finalized = true;
    this.stats.candidates += outcome.candidates.length;
    const beforeTotal = Object.values(pendingBefore).reduce((a, b) => a + b, 0);
    const remainingTotal = Object.values(pendingRemaining).reduce((a, b) => a + b, 0);
    const finalResult = {
      // A17.3a: candidates emitted while resolving pending ingest blocks must
      // be delivered together with flush candidates, exactly once.
      status: "finalized", candidates: [...pendingCandidates, ...outcome.candidates], complete: outcome.complete,
      coverage_complete: outcome.coverageComplete, state: outcome.state,
      watermark_ms: outcome.watermarkMs, available_at_ms: outcome.availableAtMs,
      pending: outcome.pending, diagnostics: outcome.diagnostics,
      ingest_pending_before: pendingBefore,
      ingest_pending_resolved: beforeTotal - remainingTotal,
      ingest_pending_remaining: pendingRemaining,
      ingest_gaps: resolvedGaps,
      // Distinguish a confirmed gap from a partial last bin: coverage_complete
      // only means "no residual/partial sample bins".  has_gaps is its own flag.
      has_gaps: this.ingest.gaps.length > 0,
      gap_count: this.ingest.gaps.length,
      has_partial_bins: outcome.coverageComplete !== true,
      has_unresolved_pending: remainingTotal > 0,
    };
    this._finalResult = JSON.parse(JSON.stringify(finalResult));
    return finalResult;
  }

  snapshot() {
    return {
      mode: this.mode, runtime_mode: "shadow", read_only: true,
      session_id: this.sessionId, steps: this.step, finalized: this.finalized,
      flex_polarity: this.flexPolarity, model_source: this.modelSource,
      route: { primary: this.route.primary, allowed_modes: this.route.allowed_modes, flex_gate: this.route.flex_gate },
      switches: this.switches.slice(),
      stats: { ...this.stats }, ingest: this.ingest.snapshot(), detector: this.detector.snapshot(),
    };
  }
}

export function runShadowReplay(lines, options) {
  const session = new ShadowSession(options);
  const records = [];
  const items = Array.isArray(lines) ? lines : lines.lines;
  for (let i = 0; i < items.length; i += 1) {
    const item = items[i];
    const opts = {};
    if (options?.arrivalAt) opts.arrivalMs = options.arrivalAt(i);
    else if (options?.arrivalMs != null) opts.arrivalMs = options.arrivalMs;
    records.push(session.processBlock(item, opts));
  }
  const final = session.finalizeSet();
  return { session, records, final };
}
