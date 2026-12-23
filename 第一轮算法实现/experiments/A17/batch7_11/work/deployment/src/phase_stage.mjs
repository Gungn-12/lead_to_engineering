// A17 round-2 · narrow JS port of A11 historical single-turn candidate/phase resolution.
// Supported: rep on the native IMU 10 ms / FLEX 20 ms grid, strategy="historical",
// complete gyro (from imu columns 3:6) + FLEX, predicted_class not "curl".
// NOT ported: strategy="extended", A13 elbow-vision resolution, PhaseLedger,
// missing-modality validation breadth.  Unsupported inputs throw A17Error.

import { A17Error } from "./errors.mjs";

export const A11_HISTORICAL_CONFIG = Object.freeze({
  baseline_low_phase: 0.2,
  baseline_high_phase: 0.8,
  early_low_phase: 0.1,
  early_high_phase: 0.3,
  late_low_phase: 0.7,
  late_high_phase: 0.9,
  smoothing_window_samples: 7,
  normalization_floor: 1e-9,
  axis_degenerate_rad_s: 1e-6,
  boundary_error_ms: 35.0,
  vision_boundary_error_ms: 20.0,
  elbow_min_prominence_deg: 5.0,
  elbow_hold_tolerance_deg: 5.0,
  elbow_max_gap_ms: 250.0,
  imu_step_ms: 10.0,
  flex_step_ms: 20.0,
  module_version: "A11-B5-R1",
  config_version: "A11-CFG-B5-R1",
});

function isFiniteNum(v) { return typeof v === "number" && Number.isFinite(v); }
function arr(x) { return Array.isArray(x) ? x : Array.from(x ?? []); }

function convSame7(x) {
  const out = new Array(x.length);
  const half = 3;
  for (let i = 0; i < x.length; i += 1) {
    let s = 0;
    for (let k = -half; k <= half; k += 1) {
      const j = i + k;
      if (j >= 0 && j < x.length) s += x[j];
    }
    out[i] = s / 7;
  }
  return out;
}
function normRange(x, floor) {
  let lo = Infinity, hi = -Infinity;
  for (const v of x) { if (v < lo) lo = v; if (v > hi) hi = v; }
  const ptp = hi - lo;
  const denom = Math.max(ptp, floor);
  return x.map((v) => (v - lo) / denom);
}
function minIndex(x) {
  let idx = 0;
  for (let i = 1; i < x.length; i += 1) if (x[i] < x[idx]) idx = i; // np.argmin first
  return idx;
}
function costConfidence(cost, idx, floor) {
  let hi = -Infinity, lo = Infinity;
  for (const v of cost) { if (v > hi) hi = v; if (v < lo) lo = v; }
  const val = 1.0 - (cost[idx] - lo) / Math.max(hi - lo, floor);
  return Math.max(0, Math.min(1, val));
}
function linearInterp(x, xp, fp) {
  // numpy.interp: clamps at ends; xp is ascending
  if (x <= xp[0]) return fp[0];
  if (x >= xp[xp.length - 1]) return fp[fp.length - 1];
  let lo = 0, hi = xp.length - 1;
  while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (xp[mid] <= x) lo = mid; else hi = mid; }
  const x0 = xp[lo], x1 = xp[hi], y0 = fp[lo], y1 = fp[hi];
  return y0 + (y1 - y0) * ((x - x0) / (x1 - x0));
}
function repBounds(rep) {
  const a = Number(rep.start_ms), b = Number(rep.end_ms);
  if (!isFiniteNum(a) || !isFiniteNum(b) || !(b > a)) throw new A17Error("A17_A11_INVALID_REP", "rep needs finite start_ms<end_ms");
  return [a, b];
}

function makeCandidate(name, method, { time_ms = null, phase = null, cost = null, confidence = null, available = true, reason = null, low = 0.2, high = 0.8 } = {}) {
  return { name, method, time_ms, phase, cost, confidence, available, reason, search_low_phase: low, search_high_phase: high };
}

function buildGrid(rep, signals) {
  const a = Number(rep.start_ms), b = Number(rep.end_ms);
  const imu = arr(signals.imu);
  const flex = arr(signals.flex);
  if (!imu.length || !flex.length) throw new A17Error("A17_A11_SIGNAL_NOT_PORTED", "port supports only complete imu+flex arrays on native grids");
  const t = [];
  for (let k = Math.floor((a + 9) / 10); k < Math.floor((b + 9) / 10); k += 1) t.push(k * 10);
  const phase = t.map((v) => (v - a) / (b - a));
  const gyro = t.map((v) => {
    const row = imu[Math.floor(v / 10)];
    if (!row || row.length < 6) throw new A17Error("A17_A11_SIGNAL_NOT_PORTED", "imu rows need >=6 columns (gyro 3:6)");
    return [Number(row[3]), Number(row[4]), Number(row[5])];
  });
  const flexStartSource = Math.floor(a / 20);
  const flexEndSource = Math.floor(b / 20);
  if (flexEndSource + 1 > flex.length) throw new A17Error("A17_A11_SIGNAL_NOT_PORTED", "flex array lacks the last anchor for this rep");
  const flexT = [];
  for (let k = flexStartSource; k <= flexEndSource; k += 1) flexT.push(k * 20);
  const flexAnchors = flex.slice(flexStartSource, flexEndSource + 1);
  const flexAtT = t.map((v) => linearInterp(v, flexT, flexAnchors));
  return {
    a, b, t, phase, gyro, flexT, flexAtT,
    sampleCount: t.length,
    flexAnchorFirst: flexT[0], flexAnchorLast: flexT[flexT.length - 1], flexAnchorCount: flexT.length,
    flexLastSourceIndex: flexEndSource,
  };
}

export function turnCandidates(rep, signals, options = {}) {
  const strategy = options.strategy ?? "historical";
  if (strategy !== "historical") throw new A17Error("A17_A11_EXTENDED_NOT_PORTED", "extended turn strategy is not ported to JS");
  const cfg = { ...A11_HISTORICAL_CONFIG, ...(options.config ? options.config : {}) };
  const [a, b] = repBounds(rep);
  if (a !== Math.floor(a) || b !== Math.floor(b)) throw new A17Error("A17_A11_INVALID_REP", "rep must be integer ms");
  const g = buildGrid(rep, signals);
  const phase = g.phase, gyro = g.gyro;
  const early = phase.map((p) => p >= cfg.early_low_phase && p < cfg.early_high_phase);
  const late = phase.map((p) => p >= cfg.late_low_phase && p < cfg.late_high_phase);
  const earlyCount = early.filter(Boolean).length, lateCount = late.filter(Boolean).length;
  let axis = { vector_rad_s: null, norm_rad_s: null, epsilon_rad_s: cfg.axis_degenerate_rad_s, early_sample_count: earlyCount, late_sample_count: lateCount, status: "unavailable", reason: "axis_window_empty" };
  let axisVec = null;
  if (earlyCount && lateCount) {
    const e = [0, 0, 0], l = [0, 0, 0];
    for (let i = 0; i < phase.length; i += 1) {
      if (early[i]) for (let k = 0; k < 3; k += 1) e[k] += gyro[i][k];
      if (late[i]) for (let k = 0; k < 3; k += 1) l[k] += gyro[i][k];
    }
    for (let k = 0; k < 3; k += 1) e[k] /= earlyCount, l[k] /= lateCount;
    axisVec = e.map((v, k) => v - l[k]);
    const norm = Math.sqrt(axisVec.reduce((s, v) => s + v * v, 0));
    if (norm < cfg.axis_degenerate_rad_s) {
      axis = { vector_rad_s: axisVec, norm_rad_s: norm, epsilon_rad_s: cfg.axis_degenerate_rad_s, early_sample_count: earlyCount, late_sample_count: lateCount, status: "degenerate", reason: "axis_degenerate" };
    } else {
      axis = { vector_rad_s: axisVec, norm_rad_s: norm, epsilon_rad_s: cfg.axis_degenerate_rad_s, early_sample_count: earlyCount, late_sample_count: lateCount, status: "available", reason: null };
    }
  }
  const mid = phase.map((p) => p >= cfg.baseline_low_phase && p <= cfg.baseline_high_phase);
  const midIdx = phase.map((_, i) => i).filter((i) => mid[i]);
  const reasons = [];
  if (midIdx.length === 0) reasons.push("candidate_window_empty");

  const smoothFlex = convSame7(g.flexAtT);
  const amp = midIdx.length ? normRange(midIdx.map((i) => smoothFlex[i]), cfg.normalization_floor) : [];
  const speed = gyro.map((v) => Math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]));
  const smoothSpeed = convSame7(speed);
  const speedNorm = midIdx.length ? normRange(midIdx.map((i) => smoothSpeed[i]), cfg.normalization_floor) : [];
  let proj = null, signedNorm = null;
  if (axisVec) {
    proj = gyro.map((v, i) => v[0] * axisVec[0] + v[1] * axisVec[1] + v[2] * axisVec[2]);
    const sm = convSame7(proj);
    signedNorm = midIdx.length ? normRange(midIdx.map((i) => Math.abs(sm[i])), cfg.normalization_floor) : [];
  }
  const candidates = [];
  function add(name, costs, fail = null) {
    const method = "historical_" + name;
    if (!costs || !costs.length) { candidates.push(makeCandidate(name, method, { available: false, reason: fail, low: cfg.baseline_low_phase, high: cfg.baseline_high_phase })); return; }
    const idx = minIndex(costs);
    const gi = midIdx[idx];
    candidates.push(makeCandidate(name, method, {
      time_ms: g.t[gi], phase: phase[gi], cost: costs[idx],
      confidence: costConfidence(costs, idx, cfg.normalization_floor),
      low: cfg.baseline_low_phase, high: cfg.baseline_high_phase,
    }));
  }
  add("flex_only", amp.length ? amp.map((v) => 1 - v) : null, "flex_unavailable");
  add("magnitude", speedNorm.length ? speedNorm : null, "imu_unavailable");
  add("magnitude_plus_flex", amp.length && speedNorm.length ? speedNorm.map((v, i) => v + 1 - amp[i]) : null, "flex_unavailable");
  add("axis", signedNorm && signedNorm.length ? signedNorm : null, axis.reason ?? "axis_unavailable");
  add("axis_plus_flex", amp.length && signedNorm && signedNorm.length ? signedNorm.map((v, i) => v + 1 - amp[i]) : null, axis.reason ?? "flex_unavailable");

  const byName = Object.fromEntries(candidates.map((c) => [c.name, c]));
  let preferred = null;
  if (byName.axis_plus_flex.available) preferred = "axis_plus_flex";
  else if (byName.axis.available) preferred = "axis";
  let status;
  if (axis.status === "degenerate") status = "axis_degenerate";
  else if (preferred === null) status = "unknown";
  else status = "available";
  const grid = {
    rep_start_ms: a, rep_end_ms: b, denominator_ms: b - a, sample_count: g.sampleCount,
    first_t_ms: g.t[0] ?? null, last_t_ms: g.t.at(-1) ?? null,
    first_phase: phase[0] ?? null, last_phase: phase.at(-1) ?? null,
    imu_first_index: Math.floor(g.t[0] / 10), imu_last_index: Math.floor(g.t[g.t.length - 1] / 10), imu_sample_count: g.sampleCount,
    imu_status: "available", imu_reason: null,
    flex_anchor_first_ms: g.flexAnchorFirst, flex_anchor_last_ms: g.flexAnchorLast,
    flex_anchor_count: g.flexAnchorCount, flex_last_source_index: g.flexLastSourceIndex,
    flex_status: "available", flex_reason: null, flex_right_clamped_count: 0, flex_interrupts: 0,
    smoothing_window_samples: cfg.smoothing_window_samples, normalization_floor: cfg.normalization_floor,
    config_version: cfg.config_version,
  };
  return {
    strategy: "historical",
    rep_id: rep.id ?? rep.rep_id ?? null,
    session_id: rep.session_id ?? null,
    set_id: rep.set_id ?? null,
    revision: rep.revision ?? 1,
    start_ms: a, end_ms: b,
    grid, axis, candidates, preferred, status,
    reason: reasons[0] ?? null, reasons,
    search_low_phase: cfg.baseline_low_phase, search_high_phase: cfg.baseline_high_phase,
    extended: {},
    module_version: cfg.module_version, config_version: cfg.config_version,
  };
}

function boundaryError(rep, cfg) {
  const u = rep.start_uncertainty_ms !== undefined && rep.start_uncertainty_ms !== null ? Number(rep.start_uncertainty_ms) : cfg.boundary_error_ms;
  return isFiniteNum(u) && u >= 0 ? u : cfg.boundary_error_ms;
}

export function resolvePhases(rep, candidates, predictedClass = null, vision = null, options = {}) {
  const cfg = { ...A11_HISTORICAL_CONFIG, ...(options.config ? options.config : {}) };
  if (!candidates || candidates.strategy !== "historical") throw new A17Error("A17_A11_EXTENDED_NOT_PORTED", "resolvePhases JS port supports historical candidates only");
  if (predictedClass === "curl" || vision !== null) throw new A17Error("A17_A11_VISION_NOT_PORTED", "A11 vision elbow resolution is not ported to JS");
  const [a, b] = repBounds(rep);
  const chosen = candidates.candidates?.find((c) => c.name === candidates.preferred && c.available && c.time_ms !== null) ?? null;
  if (!chosen) throw new A17Error("A17_A11_NO_CANDIDATE", "no available preferred historical turn candidate");
  const t = Number(chosen.time_ms);
  if (!(a <= t && t < b)) throw new A17Error("A17_A11_TURN_OUTSIDE_REP", "turn outside rep");
  const conf = chosen.confidence ?? null;
  const err = cfg.boundary_error_ms;
  const boundary = { name: "turn", time_ms: t, status: "available", reason: null, error_ms: err, confidence: conf, method: chosen.method };
  const sErr = boundaryError(rep, cfg);
  const eErr = (rep.end_uncertainty_ms !== undefined && rep.end_uncertainty_ms !== null) ? Number(rep.end_uncertainty_ms) : err;
  const phases = [];
  if (t > a) phases.push({ phase_type: "concentric", start_ms: a, end_ms: t, start_error_ms: sErr, end_error_ms: err, status: "pending", reason: "historical_phase_awaiting_confirmation", start_boundary: "rep_start", end_boundary: "turn", confidence: conf, method: chosen.method });
  if (t < b) phases.push({ phase_type: "eccentric", start_ms: t, end_ms: b, start_error_ms: err, end_error_ms: eErr, status: "pending", reason: "historical_phase_awaiting_confirmation", start_boundary: "turn", end_boundary: "rep_end", confidence: conf, method: chosen.method });
  const reasons = [];
  const out = {
    strategy: "historical", rep_id: rep.id ?? rep.rep_id ?? null, session_id: rep.session_id ?? null,
    set_id: rep.set_id ?? null, revision: options.revision ?? 1,
    supersedes_revision: options.supersedes_revision ?? null,
    start_ms: a, end_ms: b, status: "available", reason: null, reasons,
    method: chosen.method, confidence: conf, turn_time_ms: t, turn_candidate: chosen.name,
    boundaries: [boundary], phases, rest_interval: null, four_stage_complete: false,
    diagnostics: {
      candidate_status: candidates.status, candidate_reasons: candidates.reasons ?? [],
      selected_candidate: chosen, vision: null, vision_requested: false, vision_used: false,
      selected_turn_method: chosen.method, revision: options.revision ?? 1,
      supersedes_revision: options.supersedes_revision ?? null,
      source_ids: Array.isArray(rep.source_ids) ? [...rep.source_ids] : [],
      quality: conf, mode: "historical_single_turn_offline_only",
    },
    module_version: cfg.module_version, config_version: cfg.config_version,
    source_ids: Array.isArray(rep.source_ids) ? [...rep.source_ids] : [], quality: conf,
  };
  return out;
}

export function resolve_phases(...args) { return resolvePhases(...args); }
export function turn_candidates(...args) { return turnCandidates(...args); }
