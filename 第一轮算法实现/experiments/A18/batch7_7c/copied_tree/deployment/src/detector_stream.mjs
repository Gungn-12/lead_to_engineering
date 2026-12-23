// A17 7B · causal streaming DetectorState (JS port of A08 state.py core).
// 100 ms bins, required channel coverage watermark, 50-bin rest warmup,
// causal trailing feature row, real forest positive probability, enter/exit
// hysteresis -> candidates with available_at_ms / onset_available_at_ms.
//
// Scope: the shadow replay path for A02 IngestState PushResults (real SMB1
// decode).  It is NOT a general-purpose DetectorState: arbitrary mapping chunks,
// message_id dedupe and every A02 clock/reset corner are intentionally not
// ported and are listed as gaps in the 7B handoff.

import { FeatureInputError } from "./errors.mjs";
import { MODE_COMPONENTS, CAUSAL_OFFSETS, SAMPLES_PER_BIN, BASE_DIMS } from "./detection_features.mjs";

export const BIN_MS = 100.0;
export const REST_BINS = 50;
export const PERIOD_MS = { emg: 2.0, imu: 10.0, flex: 20.0 };

export class DetectorStateError extends Error {
  constructor(code, message) {
    super(`[${code}] ${message}`);
    this.name = "DetectorStateError";
    this.code = code;
  }
}

function medianSorted(sorted) {
  const n = sorted.length;
  if (n === 0) return null;
  if (n % 2 === 1) return sorted[(n - 1) >> 1];
  return (sorted[n / 2 - 1] + sorted[n / 2]) / 2;
}

function median(values) {
  const a = Array.from(values, Number).sort((x, y) => x - y);
  return medianSorted(a);
}

function emgBaseFromBin(samples50, rest) {
  let s = 0;
  for (let i = 0; i < 50; i += 1) s += samples50[i] * samples50[i];
  const rms = Math.sqrt(s / 50);
  return [Math.log1p(rms), Math.log((1.0 + rms) / (1.0 + rest.emgRmsMedianUv))];
}

function imuBaseFromBin(rows, axes, rest) {
  // rows: array of 10 sample arrays (at least first 6 axes: ax,ay,az,gx,gy,gz)
  let gyroNormSum = 0;
  const means = new Array(6).fill(0);
  for (let k = 0; k < 10; k += 1) {
    const r = rows[k];
    const gx = r[3];
    const gy = r[4];
    const gz = r[5];
    gyroNormSum += Math.sqrt(gx * gx + gy * gy + gz * gz);
    for (let a = 0; a < 6; a += 1) means[a] += r[a];
  }
  for (let a = 0; a < 6; a += 1) means[a] /= 10;
  const gyroDeg = (gyroNormSum / 10) * (180.0 / Math.PI);
  return [
    Math.log1p(gyroDeg),
    means[3], means[4], means[5],
    means[0] - rest.accel[0], means[1] - rest.accel[1], means[2] - rest.accel[2],
  ];
}

function flexWrap(rest, prevScaled, samples5) {
  let s = 0;
  for (let i = 0; i < 5; i += 1) s += samples5[i];
  const scaled = (s / 5 - rest.flexMedianAdc) / 100000.0;
  const diff = prevScaled === null ? 0.0 : scaled - prevScaled;
  return { scaled, row: [scaled, diff] };
}

function causalRowFromHistory(history, mode) {
  const components = MODE_COMPONENTS[mode];
  const pieces = [];
  for (const m of components) {
    const arr = history[m];
    const take = arr.slice(-9);
    for (const off of CAUSAL_OFFSETS) {
      let idx = take.length - 1 + off;
      if (idx < 0) idx = 0;
      const row = take[idx];
      for (let d = 0; d < row.length; d += 1) pieces.push(row[d]);
    }
  }
  const out = new Float32Array(pieces.length);
  for (let i = 0; i < pieces.length; i += 1) out[i] = pieces[i];
  return out;
}

export class DetectorState {
  constructor({
    mode = "emg_imu_flex",
    model = null,
    sessionId = null,
    warmupBins = REST_BINS,
    sourceIds = [],
    pathId = null,
    side = "right",
    flexPolarity = 1,
    restReference = null,
    retentionBins = 9,
  } = {}) {
    if (model !== null) {
      if (model.streamingEligible !== true) {
        throw new DetectorStateError("offline_model_not_streamable", "model is not a causal streaming bundle");
      }
      if (model.modelKind !== "activity_detector") {
        throw new DetectorStateError("not_an_activity_detector", `model kind ${model.modelKind}`);
      }
      mode = model.manifest.feature_spec.mode;
    }
    if (!MODE_COMPONENTS[mode]) throw new DetectorStateError("unknown_mode", `unknown mode ${mode}`);
    if (![0, REST_BINS].includes(warmupBins)) {
      throw new DetectorStateError("invalid_warmup", "warmupBins supports 0 (with restReference) or 50");
    }
    if (warmupBins === 0) {
      throw new DetectorStateError("warmup_zero_not_ported", "7B shadow detector supports warmupBins=50 only");
    }
    if (![1, -1].includes(flexPolarity)) {
      throw new DetectorStateError("invalid_flex_polarity", "flexPolarity must be +1 or -1");
    }
    this.mode = mode;
    this.profile = "causal_streaming";
    this.model = model;
    this.sessionId = sessionId;
    this.pathId = pathId || `a08:causal_streaming:${mode}`;
    this.sourceIds = Array.from(sourceIds);
    this.side = side;
    this.flexPolarity = flexPolarity;
    this.warmupBins = warmupBins;
    this.retentionBins = retentionBins;
    this._initialRest = restReference; // internal camelCase rest (only for warmupBins 0)
    this._configuredWarmup = warmupBins;
    this._initRuntimeState();
  }

  get requiredChannels() {
    return MODE_COMPONENTS[this.mode];
  }

  get watermarkMs() {
    const vals = this.requiredChannels.map((ch) => this._coverage[ch]);
    if (vals.some((v) => v === null || v === undefined)) return null;
    return Math.min(...vals);
  }

  get availableAtMs() {
    const vals = this.requiredChannels.map((ch) => this._coverageAvail[ch]);
    if (vals.some((v) => v === null || v === undefined)) return null;
    return Math.max(...vals);
  }

  get hasPartialSamples() {
    for (const box of this._binSamples.values()) {
      for (const arr of Object.values(box)) if (arr && arr.length > 0) return true;
    }
    return false;
  }

  get pending() {
    if (this._active !== null) {
      const a = this._active;
      return {
        kind: "active_candidate",
        state: this._machineState,
        start_ms: a.startBoxIndex * BIN_MS,
        current_end_ms: (a.lastActiveBoxIndex + 1) * BIN_MS,
        max_probability: a.maxProbability,
        confirmed: true,
      };
    }
    if (this._highCount > 0) {
      return {
        kind: "enter_confirmation",
        state: this._machineState,
        candidate_start_ms: (this._highStartBox || 0) * BIN_MS,
        high_streak: this._highCount,
        confirmed: false,
      };
    }
    return null;
  }

  _initRuntimeState() {
    this.flushed = false;
    this._coverage = { emg: null, imu: null, flex: null };
    this._coverageAvail = { emg: null, imu: null, flex: null };
    this._continuity = { emg: null, imu: null, flex: null };
    this._nextSampleIndex = { emg: 0, imu: 0, flex: 0 };
    this._lastT = { emg: null, imu: null, flex: null };
    this._binSamples = new Map();
    this._nextBoxIndex = 0;
    this._needsStartBoundary = false;
    this._lastClosedBoxIndex = null;
    this._segmentId = 0;
    this._lastAvailableAtMs = null;
    this._candidateSeq = 0;
    this._machineState = "prep";
    this._highCount = 0;
    this._highStartBox = null;
    this._highMaxProb = 0.0;
    this._lowCount = 0;
    this._active = null;
    this._currentBoxes = [];
    this._currentCandidates = [];
    this._baseHistory = { emg: [], imu: [], flex: [] };
    this._lastFlexScaled = null;
    this._warm = { emg: [], imu: [], flex: [] };
    this._restReady = false;
    this.restReference = null;
    this._diagnostics = [];
    this._clockSegmentId = null;
  }

  _softResetPath(reason, newStartMs = null, resetRest = true) {
    this._diagnostics.push(`reset:${reason}`);
    this._finishActiveInterrupted(reason);
    this._segmentId += 1;
    for (const ch of ["emg", "imu", "flex"]) {
      this._coverage[ch] = null;
      this._coverageAvail[ch] = null;
      this._lastT[ch] = null;
      this._nextSampleIndex[ch] = null;
      this._continuity[ch] = null;
    }
    this._binSamples.clear();
    if (newStartMs !== null && Number.isFinite(newStartMs)) {
      this._nextBoxIndex = Math.max(0, Math.ceil((newStartMs - 1e-9) / BIN_MS));
      this._needsStartBoundary = false;
    } else {
      this._nextBoxIndex = 0;
      this._needsStartBoundary = true;
    }
    this._lastClosedBoxIndex = null;
    this._lastAvailableAtMs = null;
    this._baseHistory = { emg: [], imu: [], flex: [] };
    this._lastFlexScaled = null;
    this._highCount = 0;
    this._highStartBox = null;
    this._highMaxProb = 0.0;
    this._lowCount = 0;
    this._machineState = "prep";
    if (resetRest) {
      this._warm = { emg: [], imu: [], flex: [] };
      this._restReady = false;
      this.restReference = null;
    }
  }

  _resetSession(newSessionId, reason = "session_switch") {
    this._finishActiveInterrupted(reason);
    const oldSegment = this._segmentId;
    this.sessionId = newSessionId;
    this._initRuntimeState();
    this._segmentId = oldSegment + 1;
  }

  _finishActive(args) {
    if (this._active === null) return;
    const a = this._active;
    let startIdx = a.startBoxIndex;
    let endIdx = args.endIndex;
    if (endIdx <= startIdx) endIdx = startIdx + 1;
    const seq = this._candidateSeq + 1;
    this._candidateSeq = seq;
    const safe = String(this.sessionId ?? "nosession").replace(/[^A-Za-z0-9._:-]/g, "_");
    const candidate = {
      candidate_id: `a08:${this.mode}:${safe}:c${seq}`,
      path_id: this.pathId,
      mode: this.mode,
      profile: this.profile,
      source_path: this.pathId,
      start_ms: startIdx * BIN_MS,
      end_ms: endIdx * BIN_MS,
      score: Math.max(0.0, Math.min(1.0, args.maxProbability)),
      status: args.status,
      complete: args.complete,
      reason: args.reason,
      event_time_ms: startIdx * BIN_MS,
      available_at_ms: args.availableAtMs ?? null,
      onset_available_at_ms: a.enterConfirmAvailableAtMs ?? null,
      n_bins: endIdx - startIdx,
      segment_id: this._segmentId,
      session_id: this.sessionId,
      source_ids: this.sourceIds.slice(),
      model_id: this.model ? this.model.modelId : null,
    };
    this._currentCandidates.push(candidate);
    this._active = null;
  }

  _finishActiveInterrupted(reason) {
    if (this._active === null) return;
    const a = this._active;
    this._finishActive({
      endIndex: a.lastActiveBoxIndex + 1,
      maxProbability: a.maxProbability,
      complete: false,
      status: "interrupted",
      reason,
      availableAtMs: this._lastAvailableAtMs,
    });
    this._machineState = "prep";
    this._lowCount = 0;
    this._highCount = 0;
    this._highStartBox = null;
    this._highMaxProb = 0.0;
  }

  _thresholds() {
    if (this.model === null) return [0.6, 0.3, 2];
    const t = this.model.manifest.model.thresholds || {};
    const enter = Number(t.enter);
    const exit = Number(t.exit);
    const confirm = Number(t.confirm_frames);
    if (!Number.isFinite(enter) || !Number.isFinite(exit) || !Number.isInteger(confirm)) {
      throw new DetectorStateError("missing_thresholds", "causal model lacks enter/exit/confirm_frames");
    }
    return [enter, exit, confirm];
  }

  _boxAvailable() {
    return this.availableAtMs;
  }

  _updateMachine(k, p) {
    const [enter, exit, confirm] = this._thresholds();
    if (this.model === null) return ["prep", "no_model_probability"];
    if (this._active !== null) {
      const a = this._active;
      if (p < exit) this._lowCount += 1;
      else {
        this._lowCount = 0;
        a.lastActiveBoxIndex = k;
        a.maxProbability = Math.max(a.maxProbability, p);
      }
      if (this._lowCount >= confirm) {
        const endIdx = k - this._lowCount + 1;
        this._finishActive({
          endIndex: endIdx,
          maxProbability: a.maxProbability,
          complete: true,
          status: "closed",
          reason: "hysteresis_exit_confirmed",
          availableAtMs: this._boxAvailable(),
        });
        this._lowCount = 0;
        this._machineState = "rest";
        return ["rest", "exit_confirmed"];
      }
      return ["active", null];
    }
    if (p >= enter) {
      if (this._highCount === 0) {
        this._highStartBox = k;
        this._highMaxProb = p;
      } else {
        this._highMaxProb = Math.max(this._highMaxProb, p);
      }
      this._highCount += 1;
      if (this._highCount >= confirm) {
        const startIdx = this._highStartBox !== null ? this._highStartBox : k - confirm + 1;
        this._active = {
          startBoxIndex: startIdx,
          lastActiveBoxIndex: k,
          enterConfirmIndex: k,
          enterConfirmAvailableAtMs: this._boxAvailable(),
          maxProbability: this._highMaxProb,
        };
        this._highCount = 0;
        this._highStartBox = null;
        this._highMaxProb = 0.0;
        this._lowCount = 0;
        this._machineState = "active";
        return ["active", "enter_confirmed"];
      }
    } else {
      this._highCount = 0;
      this._highStartBox = null;
      this._highMaxProb = 0.0;
    }
    return [this._machineState, null];
  }

  _channelExpect(ch) {
    return SAMPLES_PER_BIN[ch];
  }

  _applyCoverage(ch, coverageRightMs, availableAtMs) {
    if (coverageRightMs === null || coverageRightMs === undefined) return;
    const cov = Number(coverageRightMs);
    if (!Number.isFinite(cov)) throw new DetectorStateError("non_finite_time", `${ch}: non-finite coverage_right_ms`);
    const old = this._coverage[ch];
    if (old === null || cov > old + 1e-9) {
      this._coverage[ch] = cov;
      const avail = availableAtMs !== null && availableAtMs !== undefined ? Number(availableAtMs) : cov;
      const oldAvail = this._coverageAvail[ch];
      this._coverageAvail[ch] = oldAvail === null ? avail : Math.max(oldAvail, avail);
    }
  }

  _acceptChannelEntry(ch, entry) {
    const t = entry.tMs;
    let vals = entry.values;
    const n = t.length;
    if (n === 0) {
      this._applyCoverage(ch, entry.coverageRightMs, entry.availableAtMs);
      return;
    }
    let start = entry.sampleIndexStart;
    const exp = this._nextSampleIndex[ch];
    if (start === null || start === undefined) start = exp === null ? 0 : exp;
    start = Number(start);
    if (exp !== null && exp !== undefined && start < exp) {
      const trim = exp - start;
      if (trim >= n) return; // fully old duplicate
      vals = vals.slice(trim * (entry.axes || 1));
      t.splice(0, trim);
      start = exp;
    }
    if (exp !== null && exp !== undefined && start > exp) {
      // not expected when A02 ingest already confirmed a gap/reset; conservatively ignore
      this._diagnostics.push(`out_of_order_buffered:${ch}:${start}>${exp}`);
      return;
    }
    // split values by axes for imu
    const count = t.length;
    const axes = entry.axes || 1;
    for (let i = 0; i < count; i += 1) {
      const ti = Number(t[i]);
      const bi = Math.floor(ti / BIN_MS + 1e-9);
      if (bi < this._nextBoxIndex) continue;
      let box = this._binSamples.get(bi);
      if (!box) {
        box = {};
        this._binSamples.set(bi, box);
      }
      if (!box[ch]) box[ch] = [];
      if (ch === "imu") {
        const row = new Array(axes);
        for (let a = 0; a < axes; a += 1) {
          let v = vals[i * axes + a];
          if (ch === "flex" && this.flexPolarity === -1) v = -v;
          row[a] = v;
        }
        box[ch].push(row);
      } else {
        let v = vals[i];
        if (ch === "flex" && this.flexPolarity === -1) v = -v;
        box[ch].push(v);
      }
    }
    this._lastT[ch] = Number(t[count - 1]);
    this._nextSampleIndex[ch] = start + count;
    this._applyCoverage(ch, entry.coverageRightMs, entry.availableAtMs);
  }

  _boxReady(k) {
    const end = (k + 1) * BIN_MS;
    for (const ch of this.requiredChannels) {
      const cov = this._coverage[ch];
      if (cov === null || cov + 1e-9 < end) return false;
      const box = this._binSamples.get(k);
      const n = box && box[ch] ? box[ch].length : 0;
      if (n !== this._channelExpect(ch)) return false;
    }
    return true;
  }

  _rawBox(k) {
    const b = this._binSamples.get(k) || {};
    const out = {};
    for (const ch of ["emg", "imu", "flex"]) {
      if (this.requiredChannels.includes(ch) && b[ch]) out[ch] = b[ch];
    }
    return out;
  }

  _closeReadyBoxes() {
    for (;;) {
      const k = this._nextBoxIndex;
      if (this._boxReady(k)) {
        const raw = this._rawBox(k);
        this._binSamples.delete(k);
        this._nextBoxIndex += 1;
        this._lastClosedBoxIndex = k;
        this._processClosedBox(k, raw);
        continue;
      }
      const end = (k + 1) * BIN_MS;
      const allCovPast = this.requiredChannels.every(
        (ch) => this._coverage[ch] !== null && this._coverage[ch] + 1e-9 >= end,
      );
      if (allCovPast) {
        const box = this._binSamples.get(k) || {};
        const missing = this.requiredChannels.some((ch) => (box[ch] ? box[ch].length : 0) !== this._channelExpect(ch));
        if (missing) {
          this._binSamples.delete(k);
          this._nextBoxIndex += 1;
          this._lastClosedBoxIndex = k;
          this._emitBox(k, null, "unavailable", "unavailable", "residual_or_gap_box");
          continue;
        }
      }
      break;
    }
  }

  _emitBox(k, probability, state, status, reason) {
    const avail = this._boxAvailable();
    if (avail !== null) {
      this._lastAvailableAtMs = this._lastAvailableAtMs === null ? avail : Math.max(this._lastAvailableAtMs, avail);
    }
    this._currentBoxes.push({
      box_index: k,
      start_ms: k * BIN_MS,
      end_ms: (k + 1) * BIN_MS,
      probability: probability === null ? null : probability,
      state,
      status,
      reason,
      available_at_ms: avail,
      watermark_ms: this.watermarkMs,
      segment_id: this._segmentId,
      path_id: this.pathId,
      mode: this.mode,
      profile: this.profile,
    });
  }

  _processClosedBox(k, raw) {
    if (this.model === null && !this._restReady) {
      this._emitBox(k, null, "prep", "closed", "no_model_probability");
      return;
    }
    if (!this._restReady) {
      for (const ch of this.requiredChannels) {
        if (ch === "emg") this._warm.emg.push(raw.emg.slice());
        else if (ch === "imu") this._warm.imu.push(raw.imu.map((r) => r.slice()));
        else if (ch === "flex") this._warm.flex.push(raw.flex.slice());
      }
      const nWarm = Math.max(
        this._warm.emg.length,
        this._warm.imu.length,
        this._warm.flex.length,
      );
      if (nWarm < this.warmupBins) {
        this._emitBox(k, null, "warmup", "warmup", "rest_reference_learning");
        return;
      }
      const rest = this._restFromWarm();
      const history = { emg: [], imu: [], flex: [] };
      let prevScaled = null;
      for (let i = 0; i < nWarm; i += 1) {
        if (this.requiredChannels.includes("emg")) {
          history.emg.push(Float64Array.from(emgBaseFromBin(this._warm.emg[i], rest)));
        }
        if (this.requiredChannels.includes("imu")) {
          history.imu.push(Float64Array.from(imuBaseFromBin(this._warm.imu[i], this._imuAxesFor(rest), rest)));
        }
        if (this.requiredChannels.includes("flex")) {
          const fb = flexWrap(rest, prevScaled, this._warm.flex[i]);
          prevScaled = fb.scaled;
          history.flex.push(Float64Array.from(fb.row));
        }
      }
      this.restReference = rest;
      this._restReady = true;
      this._baseHistory = {
        emg: history.emg.slice(-this.retentionBins),
        imu: history.imu.slice(-this.retentionBins),
        flex: history.flex.slice(-this.retentionBins),
      };
      this._lastFlexScaled = this.requiredChannels.includes("flex") && history.flex.length
        ? history.flex[history.flex.length - 1][0]
        : null;
      this._warm = { emg: [], imu: [], flex: [] };
      this._emitBox(k, null, "warmup", "warmup", "rest_reference_ready");
      return;
    }

    if (this.model === null) {
      this._emitBox(k, null, "prep", "closed", "no_model_probability");
      return;
    }
    const rest = this.restReference;
    if (this.requiredChannels.includes("emg")) {
      this._baseHistory.emg.push(Float64Array.from(emgBaseFromBin(raw.emg, rest)));
      if (this._baseHistory.emg.length > 9) this._baseHistory.emg.shift();
    }
    if (this.requiredChannels.includes("imu")) {
      this._baseHistory.imu.push(Float64Array.from(imuBaseFromBin(raw.imu, this._imuAxesFor(rest), rest)));
      if (this._baseHistory.imu.length > 9) this._baseHistory.imu.shift();
    }
    if (this.requiredChannels.includes("flex")) {
      const fb = flexWrap(rest, this._lastFlexScaled, raw.flex);
      this._lastFlexScaled = fb.scaled;
      this._baseHistory.flex.push(Float64Array.from(fb.row));
      if (this._baseHistory.flex.length > 9) this._baseHistory.flex.shift();
    }
    const x = causalRowFromHistory(this._baseHistory, this.mode);
    const p = this.model.positiveProbability([x])[0];
    if (!Number.isFinite(p) || p < 0 || p > 1) {
      throw new DetectorStateError("invalid_probability", `model returned ${p}`);
    }
    const [st, reason] = this._updateMachine(k, p);
    this._emitBox(k, p, st, "closed", reason);
  }

  _imuAxesFor(rest) {
    return 9;
  }

  _restFromWarm() {
    const comps = this.requiredChannels;
    const rest = {
      emgRmsMedianUv: null,
      accel: null,
      flexMedianAdc: null,
      emg_bins: 50,
      imu_bins: 50,
      flex_raw_points: 250,
    };
    if (comps.includes("emg")) {
      const rms = this._warm.emg.map((s) => Math.sqrt(s.reduce((a, v) => a + v * v, 0) / s.length));
      rest.emgRmsMedianUv = median(rms.slice(0, 50));
    }
    if (comps.includes("imu")) {
      const acc = [0, 0, 0].map((_, axis) => {
        const vals = [];
        for (let i = 0; i < 50; i += 1) {
          let s = 0;
          for (const row of this._warm.imu[i]) s += row[axis];
          vals.push(s / this._warm.imu[i].length);
        }
        return median(vals);
      });
      rest.accel = acc;
    }
    if (comps.includes("flex")) {
      const flat = [];
      for (let i = 0; i < 50; i += 1) for (const v of this._warm.flex[i]) flat.push(v);
      rest.flexMedianAdc = median(flat.slice(0, 250));
    }
    return rest;
  }

  /**
   * Consume one JS IngestState PushResult and return the 7B PushOutcome subset.
   */
  pushIngest(res) {
    if (this.flushed) throw new DetectorStateError("state_flushed", "cannot push after flush; create a new state");
    this._currentBoxes = [];
    this._currentCandidates = [];
    this._diagnostics = [];
    const accepted = res && res.accepted ? res.accepted : [];
    if (accepted.length === 0) {
      return {
        accepted: false,
        duplicate: false,
        reset: false,
        boxes: [],
        candidates: [],
        pending: this.pending,
        state: this._machineState,
        watermarkMs: this.watermarkMs,
        availableAtMs: this.availableAtMs,
        mode: this.mode,
        diagnostics: [],
        flushed: false,
      };
    }
    const perCh = { emg: [], imu: [], flex: [] };
    for (const c of accepted) {
      if (!perCh[c.channel]) continue;
      perCh[c.channel].push(c);
    }
    const entries = {};
    for (const ch of ["emg", "imu", "flex"]) {
      const list = perCh[ch];
      if (list.length === 0) continue;
      let t;
      let values;
      let axes;
      if (list.length === 1) {
        t = Array.from(list[0].t_session_ms);
        values = list[0].values;
        axes = list[0].axes;
      } else {
        t = [];
        values = [];
        for (const c of list) {
          t.push(...c.t_session_ms);
          if (ch === "imu") {
            for (let i = 0; i < c.values.length; i += 1) values.push(c.values[i]);
          } else {
            for (let i = 0; i < c.values.length; i += 1) values.push(c.values[i]);
          }
        }
        axes = list[0].axes;
      }
      entries[ch] = {
        tMs: t,
        values,
        axes,
        coverageRightMs: Math.max(...list.map((c) => c.coverage_right_ms)),
        availableAtMs: Math.max(...list.map((c) => c.available_at_ms)),
        sampleIndexStart: list[0].sample_index_start,
        continuityId: list[0].continuity_id,
      };
    }
    const beforeSegment = this._segmentId;
    const reasons = [];
    for (const ch of Object.keys(entries)) {
      const cid = entries[ch].continuityId;
      if (cid !== undefined && cid !== null && this._continuity[ch] !== null && cid !== this._continuity[ch]) {
        reasons.push(`continuity_changed:${ch}`);
      }
    }
    const anySamples = Object.values(entries).some((e) => e.tMs.length > 0);
    let newStart = null;
    if (anySamples) {
      const starts = Object.values(entries).filter((e) => e.tMs.length > 0).map((e) => Number(e.tMs[0]));
      newStart = Math.min(...starts);
    }
    if (reasons.length) {
      this._softResetPath(reasons.join(";"), newStart);
      for (const ch of Object.keys(entries)) {
        if (entries[ch].continuityId !== undefined && entries[ch].continuityId !== null) {
          this._continuity[ch] = entries[ch].continuityId;
        }
      }
    }
    if (!reasons.length && anySamples) {
      let jump = false;
      for (const [ch, ent] of Object.entries(entries)) {
        const t = ent.tMs;
        if (t.length === 0) continue;
        const last = this._lastT[ch];
        const period = PERIOD_MS[ch];
        if (last !== null && (t[0] < last - 1e-9 || t[0] - (last + period) > Math.max(1.5 * period, 1e-6))) {
          jump = true;
          break;
        }
      }
      if (jump) {
        this._softResetPath("time_gap_or_regression", newStart);
        for (const ch of Object.keys(entries)) {
          if (entries[ch].continuityId !== undefined && entries[ch].continuityId !== null) {
            this._continuity[ch] = entries[ch].continuityId;
          }
        }
      }
    }
    if (this._needsStartBoundary && anySamples && newStart !== null) {
      this._nextBoxIndex = Math.max(0, Math.ceil((newStart - 1e-9) / BIN_MS));
      this._lastClosedBoxIndex = null;
      this._needsStartBoundary = false;
    }
    for (const ch of Object.keys(entries)) {
      if (entries[ch].continuityId !== undefined && entries[ch].continuityId !== null) {
        this._continuity[ch] = entries[ch].continuityId;
      }
    }
    for (const ch of ["emg", "imu", "flex"]) {
      if (entries[ch]) this._acceptChannelEntry(ch, entries[ch]);
    }
    this._closeReadyBoxes();
    return {
      accepted: true,
      duplicate: false,
      reset: this._segmentId !== beforeSegment,
      resetReason: null,
      boxes: this._currentBoxes.slice(),
      candidates: this._currentCandidates.slice(),
      pending: this.pending,
      state: this._machineState,
      watermarkMs: this.watermarkMs,
      availableAtMs: this.availableAtMs,
      mode: this.mode,
      diagnostics: this._diagnostics.slice(),
      flushed: false,
    };
  }

  flush() {
    this._currentBoxes = [];
    this._currentCandidates = [];
    this._diagnostics = [];
    const coverageComplete = !this.hasPartialSamples;
    if (this.flushed) {
      return {
        accepted: false,
        duplicate: true,
        reset: false,
        boxes: [],
        candidates: [],
        pending: null,
        state: this._machineState,
        watermarkMs: this.watermarkMs,
        availableAtMs: this.availableAtMs,
        mode: this.mode,
        diagnostics: [],
        flushed: true,
        complete: coverageComplete,
        coverageComplete,
      };
    }
    let tail = null;
    if (this._active !== null) {
      const a = this._active;
      const lastIdx = a.lastActiveBoxIndex;
      this._finishActive({
        endIndex: lastIdx + 1,
        maxProbability: a.maxProbability,
        complete: false,
        status: "flushed",
        reason: "stream_flushed_before_exit_confirmation",
        availableAtMs: this._lastAvailableAtMs,
      });
      tail = this._currentCandidates.length ? this._currentCandidates[this._currentCandidates.length - 1] : null;
    }
    const complete = coverageComplete && tail === null;
    this._highCount = 0;
    this._highStartBox = null;
    this._highMaxProb = 0.0;
    this._lowCount = 0;
    this.flushed = true;
    return {
      accepted: false,
      duplicate: false,
      reset: false,
      boxes: [],
      candidates: this._currentCandidates.slice(),
      pending: null,
      state: this._machineState,
      watermarkMs: this.watermarkMs,
      availableAtMs: this.availableAtMs,
      mode: this.mode,
      diagnostics: [],
      flushed: true,
      complete,
      coverageComplete,
    };
  }

  snapshot() {
    return {
      mode: this.mode,
      profile: this.profile,
      flex_polarity: this.flexPolarity,
      session_id: this.sessionId,
      segment_id: this._segmentId,
      machine_state: this._machineState,
      watermark_ms: this.watermarkMs,
      available_at_ms: this.availableAtMs,
      next_box_index: this._nextBoxIndex,
      last_closed_box_index: this._lastClosedBoxIndex,
      rest_ready: this._restReady,
      rest_reference: this.restReference
        ? {
            emg_rms_median_uv: this.restReference.emgRmsMedianUv ?? null,
            imu_accel_median_m_s2: this.restReference.accel ?? null,
            flex_median_adc: this.restReference.flexMedianAdc ?? null,
            emg_bins: 50,
            imu_bins: 50,
            flex_raw_points: 250,
          }
        : null,
      coverage: { ...this._coverage },
      coverage_available: { ...this._coverageAvail },
      pending: this.pending,
      flushed: this.flushed,
      has_partial_samples: this.hasPartialSamples,
      candidate_seq: this._candidateSeq,
    };
  }
}

export const __test__ = { causalRowFromHistory, emgBaseFromBin, imuBaseFromBin, flexWrap };
