// A17 7B · read-only shadow replay session: SMB1 line -> A02-like ingest ->
// A08 streaming detector -> candidate events.  It owns only in-memory state;
// it never writes a ledger, never changes a repetition count and never emits audio.

import { tryDecodeLine } from "./smb1.mjs";
import { IngestState } from "./ingest_state.mjs";
import { DetectorState } from "./detector_stream.mjs";
import { A17Error } from "./errors.mjs";

export class ShadowSession {
  constructor({ model, sessionId, sourceIds = [], arrivalMs = null } = {}) {
    if (!model) throw new A17Error("missing_model", "ShadowSession needs a loaded A08 streaming bundle");
    if (model.streamingEligible !== true || model.modelKind !== "activity_detector") {
      throw new A17Error("shadow_model_not_streaming", "ShadowSession accepts only causal streaming activity bundles");
    }
    this.model = model;
    this.mode = model.manifest.feature_spec.mode;
    this.sessionId = sessionId ?? "shadow-session";
    this.sourceIds = Array.from(sourceIds);
    this.arrivalMs = arrivalMs;
    this.ingest = new IngestState({ session_id: this.sessionId });
    this.detector = new DetectorState({
      mode: this.mode,
      model,
      sessionId: this.sessionId,
      warmupBins: 50,
      sourceIds: this.sourceIds,
    });
    this.step = 0;
    this.finalized = false;
    this.stats = {
      blocksDecoded: 0,
      decodeErrors: 0,
      acceptedSteps: 0,
      duplicateSteps: 0,
      sessionMismatchSteps: 0,
      boxes: 0,
      candidates: 0,
      ledgerWrites: 0,
      countWrites: 0,
      promptWrites: 0,
      audioCalls: 0,
    };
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
    if (typeof block === "string" || block instanceof Uint8Array) {
      const decoded = tryDecodeLine(block, this.step);
      if (!decoded.ok) {
        this.stats.decodeErrors += 1;
        this.step += 1;
        return {
          status: "decode_error",
          diagnostic: decoded.diagnostic,
          boxes: [],
          candidates: [],
          ingest_status: null,
        };
      }
      block = decoded.block;
    }
    this.stats.blocksDecoded += 1;
    const sessionId = options.sessionId ?? options.session_id ?? null;
    const ingestResult = this.ingest.pushBlock(block, { arrival_ms: arrivalMs, session_id: sessionId });
    if (ingestResult.status === "session_mismatch") {
      this.stats.sessionMismatchSteps += 1;
      this.step += 1;
      return {
        status: "session_mismatch",
        ingest_status: "session_mismatch",
        boxes: [],
        candidates: [],
        diagnostics: [],
      };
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
      status: "ok",
      step: this.step,
      ingest_status: ingestResult.status,
      boxes: outcome.boxes,
      candidates: outcome.candidates,
      state: outcome.state,
      watermark_ms: outcome.watermarkMs,
      available_at_ms: outcome.availableAtMs,
      diagnostics: outcome.diagnostics,
      ingest_gaps: ingestResult.gaps,
      coverage_right_ms: cov,
      coverage_available_at_ms: covAvail,
      path_watermark_emg_imu: this.ingest.pathWatermark(["emg", "imu"])?.watermark_ms ?? null,
      path_watermark_emg_imu_flex: this.ingest.pathWatermark(["emg", "imu", "flex"])?.watermark_ms ?? null,
    };
    this.step += 1;
    return record;
  }

  /** Finish the shadow set: flush the detector tail (no samples are fabricated). */
  finalizeSet() {
    if (this.finalized) {
      return {
        status: "duplicate",
        candidates: [],
        complete: this.detector.hasPartialSamples ? false : true,
        coverage_complete: !this.detector.hasPartialSamples,
      };
    }
    const outcome = this.detector.flush();
    this.finalized = true;
    this.stats.candidates += outcome.candidates.length;
    return {
      status: "finalized",
      candidates: outcome.candidates,
      complete: outcome.complete,
      coverage_complete: outcome.coverageComplete,
      state: outcome.state,
      watermark_ms: outcome.watermarkMs,
      available_at_ms: outcome.availableAtMs,
      pending: outcome.pending,
      diagnostics: outcome.diagnostics,
    };
  }

  snapshot() {
    return {
      mode: this.mode,
      runtime_mode: "shadow",
      read_only: true,
      session_id: this.sessionId,
      steps: this.step,
      finalized: this.finalized,
      stats: { ...this.stats },
      ingest: this.ingest.snapshot(),
      detector: this.detector.snapshot(),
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
