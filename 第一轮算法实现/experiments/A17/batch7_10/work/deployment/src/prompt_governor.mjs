// A17 7C · JS port of A16 decide_feedback core for prompt suppression / dedupe.
// Scope: evidence gates + 5 candidate families + priority/cooldown/dedupe/freeze
// + A16 feedback record shape.  It is an independent JS re-implementation of
// smartmuscle/coaching/arbitration.py::decide_feedback (config values unchanged in A16-CFG-B7FIX-R1).
// Not ported: reference snapshot/review_response/reference update.

import crypto from "node:crypto";

export const A16_PROMPT_CONFIG = Object.freeze({
  config_version: "A16-CFG-B7FIX-R1",
  feedback_min_evidence_quality: 0.6,
  feedback_cooldown_ms: 8000,
  feedback_cooldown_min_rep_gap: 1,
  compensation_trunk_lean_deg: 15,
  compensation_arm_forward_deg: 25,
  fast_lowering_ratio_max: 0.8,
  candidates: [
    {
      code: "rom_short", feedback_key: "a16.rom_restore.v1", priority: 10, algorithm_refs: ["16"],
      message: "下一次动作恢复目标幅度，把动作做完整。",
    },
    {
      code: "compensation_obvious", feedback_key: "a16.arm_by_side.v1", priority: 20, algorithm_refs: ["17"],
      message: "下一次让上臂留在身侧，保持躯干稳定。",
    },
    {
      code: "lowering_fast", feedback_key: "a16.slower_lowering.v1", priority: 30, algorithm_refs: ["11", "13", "18"],
      message: "下一次下放放慢一些，保持动作受控。",
    },
    {
      code: "bilateral_onset_lag", feedback_key: "a16.start_together.v1", priority: 35, algorithm_refs: ["18"],
      message: "下一次左右两侧同时起动，保持两侧同步。",
    },
    {
      code: "emg_local_clue", feedback_key: "a16.emg_cue.v1", priority: 40, algorithm_refs: ["01", "06", "08", "15"],
      message: "留意目标肌群的发力，保持动作条件一致。",
    },
  ],
});

const RELEVANT_KINDS = {
  rom_short: ["rom_assessment", "amplitude_assessment", "visual_rom_assessment"],
  compensation_obvious: ["compensation_assessment", "compensation_review", "pose_review"],
  lowering_fast: ["tempo_assessment", "tempo_deviation", "rhythm_assessment"],
  bilateral_onset_lag: ["bilateral_onset_lag"],
  emg_local_clue: ["emg_local_clue", "emg_assessment", "emg_quality_clue"],
};
const MISSING_REASON = {
  rom_short: "amplitude_evidence_missing",
  compensation_obvious: "compensation_evidence_missing",
  lowering_fast: "tempo_evidence_missing",
  bilateral_onset_lag: "bilateral_onset_evidence_missing",
  emg_local_clue: "emg_evidence_missing",
};
const ROM_BELOW = new Set(["below_target", "short", "below", "rom_below_target"]);
const ROM_OK = new Set(["achieved", "within_target", "target", "ok"]);

export class PromptInputError extends Error {
  constructor(code, message) {
    super(`[${code}] ${message}`);
    this.name = "PromptInputError";
    this.code = code;
  }
}

function isFiniteNumber(v) {
  return typeof v === "number" && Number.isFinite(v);
}

/** Python json.dumps(sort_keys=True, separators=(',',':'), ensure_ascii=False) compatible for our JSON values. */
export function pyCanonicalJson(value) {
  if (value === null || value === undefined) return "null";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") {
    if (!Number.isFinite(value)) throw new Error("NON_FINITE_CANONICAL");
    if (Number.isInteger(value)) return String(value);
    return String(value);
  }
  if (typeof value === "string") return JSON.stringify(value);
  if (Array.isArray(value)) return "[" + value.map(pyCanonicalJson).join(",") + "]";
  const keys = Object.keys(value).sort();
  return "{" + keys.map((k) => JSON.stringify(k) + ":" + pyCanonicalJson(value[k])).join(",") + "}";
}

function sha1(text) {
  return crypto.createHash("sha1").update(text, "utf8").digest("hex");
}
function digestText(text, length = 20) {
  return sha1(text).slice(0, length);
}
function digestValue(v, length = 20) {
  return digestText(pyCanonicalJson(v), length);
}

function jsonable(v) {
  return JSON.parse(JSON.stringify(v));
}

function historyEntries(history) {
  if (history === null || history === undefined) return [];
  let h = history;
  if (!Array.isArray(h) && typeof h === "object") {
    for (const key of ["entries", "decisions", "feedback_log", "items"]) {
      if (key in h) {
        h = h[key];
        break;
      }
    }
    if (!Array.isArray(h)) h = [h];
  }
  if (!Array.isArray(h)) throw new PromptInputError("invalid_history", "history must be a list or mapping");
  return h.filter((x) => x && typeof x === "object");
}

function isDecisionEntry(entry) {
  return ["feedback", "dedupe_key", "candidates", "selected"].some((k) => k in entry);
}

function priorDecisions(entries) {
  const out = [];
  for (const entry of entries) {
    if (isDecisionEntry(entry)) out.push(entry);
    else if (entry.record_type === "feedback") {
      out.push({
        status: "issued", reason: null, feedback: entry, selected: null,
        dedupe_key: null, message_id: null, candidates: [], evaluated_at_ms: entry.event_time_ms,
        session_id: null, set_id: null, rep_ordinal: null,
      });
    }
  }
  return out;
}

function evidenceItems(evidence) {
  if (evidence === null || evidence === undefined) return [];
  let raw;
  if (Array.isArray(evidence)) raw = evidence;
  else if (typeof evidence === "object") {
    raw = Array.isArray(evidence.items) ? evidence.items.slice() : [evidence];
  } else throw new PromptInputError("invalid_evidence", "evidence must be a mapping or list");
  const deduped = [];
  const seen = {};
  const seenOrigins = {};
  for (const item of raw) {
    if (!item || typeof item !== "object" || Array.isArray(item)) {
      throw new PromptInputError("invalid_evidence", "each evidence item must be a mapping");
    }
    let evidenceId = item.evidence_id || item.id;
    const payload = item.payload && typeof item.payload === "object" && !Array.isArray(item.payload) ? item.payload : {};
    if (typeof evidenceId !== "string" || !evidenceId) {
      const seed = pyCanonicalJson({
        kind: item.kind ?? null, status: item.status ?? null, quality: item.quality ?? null,
        available_at_ms: item.available_at_ms ?? null, payload: jsonable(payload),
      });
      evidenceId = "ev-" + digestText(seed, 16);
    }
    const contentForDigest = {};
    for (const k of Object.keys(item)) if (k !== "evidence_id" && k !== "id") contentForDigest[k] = item[k];
    const contentDigest = digestValue(jsonable(contentForDigest));
    const origin = typeof item.dedupe_key === "string" ? item.dedupe_key : item.origin_id;
    if (typeof origin === "string" && origin) {
      if (origin in seenOrigins && seenOrigins[origin] === contentDigest) continue;
      seenOrigins[origin] = contentDigest;
    }
    if (evidenceId in seen) {
      if (seen[evidenceId] === contentDigest) continue;
      evidenceId = evidenceId + ":conflict:" + contentDigest.slice(0, 8);
    }
    seen[evidenceId] = contentDigest;
    const copy = { ...item, evidence_id: evidenceId };
    if ("payload" in copy && (!copy.payload || typeof copy.payload !== "object" || Array.isArray(copy.payload))) copy.payload = {};
    deduped.push(copy);
  }
  return deduped;
}

function truthy(v) {
  return v === true;
}
function numOrNull(v) {
  return isFiniteNumber(v) ? Number(v) : null;
}
function payloadOf(item) {
  return item.payload && typeof item.payload === "object" && !Array.isArray(item.payload) ? item.payload : {};
}
function evidenceStatus(item) {
  if (["available", "unavailable", "pending"].includes(item.status)) return item.status;
  if (["achieved", "below_target"].includes(item.status)) return "available";
  if (item.status === "unknown") return "pending";
  return "unavailable";
}

function conditionsEqual(a, b) {
  return pyCanonicalJson(jsonable(a)) === pyCanonicalJson(jsonable(b));
}

function gateEvidence(item, { rep, repConditions, decisionTime, config }) {
  const available = item.available_at_ms;
  if (available === null || available === undefined) return [false, "evidence_visible_time_missing"];
  if (!isFiniteNumber(available)) return [false, "evidence_visible_time_invalid"];
  if (available > decisionTime) return [false, "evidence_not_yet_available"];
  if (item.rep_id !== null && item.rep_id !== undefined && rep.rep_id !== null && rep.rep_id !== undefined && String(item.rep_id) !== String(rep.rep_id)) {
    return [false, "evidence_for_other_rep"];
  }
  if (item.conditions && typeof item.conditions === "object") {
    for (const [key, value] of Object.entries(item.conditions)) {
      if (key in repConditions && !conditionsEqual(value, repConditions[key])) return [false, "evidence_conditions_mismatch"];
    }
  }
  if (item.payload !== null && item.payload !== undefined && (typeof item.payload !== "object" || Array.isArray(item.payload))) {
    return [false, "evidence_payload_invalid"];
  }
  const status = evidenceStatus(item);
  if (status !== "available") return [false, `evidence_${status}`];
  if (payloadOf(item).valid === false || item.valid === false) return [false, "evidence_invalid"];
  const quality = item.quality;
  if (quality === null || quality === undefined) return [false, "evidence_quality_missing"];
  if (!isFiniteNumber(quality) || !(0 <= quality && quality <= 1)) {
    throw new PromptInputError("invalid_evidence", "evidence quality must be within [0, 1]");
  }
  if (quality < config.feedback_min_evidence_quality) return [false, "evidence_quality_below_threshold"];
  return [true, null];
}

function triggerRom(item) {
  const p = payloadOf(item);
  let romClass = p.rom_class || p.rom_status || p.classification || p.status || item.rom_class || item.rom_status;
  if (romClass === null || romClass === undefined) {
    if (item.status === "achieved" || item.status === "below_target" || item.status === "unknown") romClass = item.status;
  }
  if (truthy(p.below_target)) return [true, null, { rom_class: "below_target" }];
  if (ROM_BELOW.has(romClass)) return [true, null, { rom_class: String(romClass) }];
  if (ROM_OK.has(romClass)) return [false, "amplitude_within_target", { rom_class: String(romClass) }];
  return [false, "amplitude_evidence_missing", { rom_class: romClass ?? null }];
}

function triggerCompensation(item, config) {
  const p = payloadOf(item);
  let obvious = p.compensation_obvious;
  if (obvious === null || obvious === undefined) obvious = p.obvious;
  const level = p.compensation_level !== undefined ? p.compensation_level : p.level;
  const trunk = numOrNull(p.trunk_lean_back_deg !== undefined ? p.trunk_lean_back_deg : (p.trunk_lean_deg !== undefined ? p.trunk_lean_deg : item.trunk_lean_back_deg));
  const arm = numOrNull(p.upper_arm_forward_deg !== undefined ? p.upper_arm_forward_deg : (p.arm_forward_deg !== undefined ? p.arm_forward_deg : item.upper_arm_forward_deg));
  const details = { compensation_level: level ?? null, trunk_lean_back_deg: trunk, upper_arm_forward_deg: arm };
  if (truthy(obvious) || ["obvious", "significant"].includes(level)) return [true, null, details];
  if (trunk !== null && trunk >= config.compensation_trunk_lean_deg) return [true, null, details];
  if (arm !== null && arm >= config.compensation_arm_forward_deg) return [true, null, details];
  return [false, "compensation_not_obvious", details];
}

function triggerTempo(item, config) {
  const p = payloadOf(item);
  const ratio = p.tempo_ratio !== undefined ? p.tempo_ratio : (p.ratio !== undefined ? p.ratio : item.tempo_ratio);
  let flag = p.lowering_fast;
  if (flag === null || flag === undefined) flag = p.too_fast;
  if (truthy(flag)) return [true, null, { tempo_ratio: ratio ?? null, lowering_fast: true }];
  if (isFiniteNumber(ratio)) {
    if (ratio < config.fast_lowering_ratio_max) return [true, null, { tempo_ratio: Number(ratio), threshold: config.fast_lowering_ratio_max }];
    return [false, "lowering_not_fast", { tempo_ratio: Number(ratio) }];
  }
  return [false, "tempo_evidence_missing", { tempo_ratio: null }];
}

function triggerEmg(item) {
  const p = payloadOf(item);
  let qualityGate = p.quality_gate_passed !== undefined ? p.quality_gate_passed : item.quality_gate_passed;
  if (qualityGate === null || qualityGate === undefined) qualityGate = p.a09_quality_passed !== undefined ? p.a09_quality_passed : item.a09_quality_passed;
  const conditionsMatch = p.conditions_match !== undefined ? p.conditions_match : item.conditions_match;
  const clue = p.clue !== undefined ? p.clue : (p.local_clue !== undefined ? p.local_clue : p.abnormal);
  const details = { quality_gate_passed: qualityGate ?? null, conditions_match: conditionsMatch ?? null, clue: clue ?? null };
  if (qualityGate !== true) return [false, "emg_quality_gate_not_passed", details];
  if (conditionsMatch !== true) return [false, "emg_conditions_inconsistent", details];
  if (clue !== true) return [false, "emg_clue_missing", details];
  return [true, null, details];
}

function triggerBilateral(item) {
  const p = payloadOf(item);
  const claim = p.claim;
  const difference = numOrNull(p.onset_difference_ms);
  const details = {
    claim: claim ?? null, onset_difference_ms: difference,
    view_qualified: p.view_qualified ?? null, amplitude_comparable: p.amplitude_comparable ?? null,
    group_event_id: p.group_event_id ?? null,
  };
  if (!["left_started_later", "right_started_later"].includes(claim)) return [false, "bilateral_onset_claim_missing", details];
  if (difference === null) return [false, "bilateral_onset_difference_missing", details];
  if (p.view_qualified !== true) return [false, "bilateral_view_not_qualified", details];
  if (p.amplitude_comparable !== true) return [false, "bilateral_amplitude_not_comparable", details];
  return [true, null, details];
}

function evaluateCandidate(spec, evidenceItemsList, { rep, repConditions, decisionTime, config }) {
  const kinds = RELEVANT_KINDS[spec.code];
  const qualifying = [];
  const considered = [];
  let anyRelevant = false;
  for (const item of evidenceItemsList) {
    if (!kinds.includes(String(item.kind ?? ""))) continue;
    anyRelevant = true;
    const [ok, gateReason] = gateEvidence(item, { rep, repConditions, decisionTime, config });
    if (!ok) {
      considered.push({ evidence_id: item.evidence_id, kind: item.kind ?? null, reason: gateReason });
      continue;
    }
    let trig;
    if (spec.code === "rom_short") trig = triggerRom(item);
    else if (spec.code === "compensation_obvious") trig = triggerCompensation(item, config);
    else if (spec.code === "lowering_fast") trig = triggerTempo(item, config);
    else if (spec.code === "bilateral_onset_lag") trig = triggerBilateral(item);
    else trig = triggerEmg(item);
    const [trigger, reason, details] = trig;
    if (trigger) qualifying.push({ evidence_id: item.evidence_id, quality: Number(item.quality), details });
    else considered.push({ evidence_id: item.evidence_id, kind: item.kind ?? null, reason, details });
  }
  const eligible = qualifying.length > 0;
  let suppression;
  if (eligible) suppression = null;
  else if (!anyRelevant) suppression = MISSING_REASON[spec.code];
  else if (considered.length) suppression = String(considered[0].reason);
  else suppression = MISSING_REASON[spec.code];
  return {
    code: spec.code,
    feedback_key: spec.feedback_key,
    priority: spec.priority,
    algorithm_refs: spec.algorithm_refs.slice(),
    eligible,
    suppression_reason: suppression,
    evidence_ids: qualifying.map((q) => q.evidence_id),
    quality: qualifying.length ? Math.min(...qualifying.map((q) => q.quality)) : null,
    considered,
    selected: false,
  };
}

function cooldownConfig(config) {
  return { window_ms: config.feedback_cooldown_ms, min_rep_gap: config.feedback_cooldown_min_rep_gap };
}

function priorIssued(decisions) {
  const out = [];
  for (const entry of decisions) {
    const feedback = entry.feedback;
    if (!feedback || typeof feedback !== "object") continue;
    out.push({
      feedback_id: feedback.id ?? null,
      feedback_key: feedback.feedback_key ?? null,
      event_time_ms: feedback.event_time_ms !== undefined ? feedback.event_time_ms : entry.evaluated_at_ms,
      session_id: entry.session_id ?? null,
      set_id: entry.set_id ?? null,
      rep_ordinal: entry.rep_ordinal ?? null,
      dedupe_key: entry.dedupe_key ?? null,
    });
  }
  return out;
}

function cooldownHit({ feedbackKey, sessionId, repOrdinal, decisionTime, prior, config }) {
  for (const item of prior) {
    if (item.feedback_key !== feedbackKey) continue;
    const priorSession = item.session_id;
    if (sessionId !== null && sessionId !== undefined && priorSession !== null && priorSession !== undefined && String(priorSession) !== String(sessionId)) continue;
    const priorTime = item.event_time_ms;
    if (isFiniteNumber(priorTime)) {
      const elapsed = decisionTime - Number(priorTime);
      if (elapsed >= 0 && elapsed < config.feedback_cooldown_ms) {
        return [true, { rule: "cooldown_ms", last_feedback_id: item.feedback_id, last_event_time_ms: Number(priorTime), elapsed_ms: elapsed, window_ms: config.feedback_cooldown_ms }];
      }
    }
    const priorOrdinal = item.rep_ordinal;
    if (repOrdinal !== null && repOrdinal !== undefined && priorOrdinal !== null && priorOrdinal !== undefined) {
      const gap = Number(repOrdinal) - Number(priorOrdinal);
      if (gap >= 0 && gap <= config.feedback_cooldown_min_rep_gap) {
        return [true, { rule: "cooldown_rep_gap", last_feedback_id: item.feedback_id, last_rep_ordinal: priorOrdinal, rep_gap: gap, min_rep_gap: config.feedback_cooldown_min_rep_gap }];
      }
    }
  }
  return [false, null];
}

function disambiguationKey(rep, feedbackKey) {
  const revision = rep.revision === undefined || rep.revision === null ? 1 : rep.revision;
  return [
    rep.session_id ? String(rep.session_id) : "-",
    rep.set_id ? String(rep.set_id) : "-",
    rep.rep_id || "-",
    `r${revision}`,
    feedbackKey,
  ].join("|");
}

function makeFeedbackRecord({ rep, spec, decisionTime, dedupeKey, evidenceIds, snapshotId, channel }) {
  const feedbackId = "a16fb-" + digestText(dedupeKey, 20);
  let sources = [...new Set(evidenceIds.concat(snapshotId ? [snapshotId] : []))];
  if (sources.length === 0) sources = ["a16evidence-missing"];
  return {
    schema_version: "1.0.0",
    record_type: "feedback",
    id: feedbackId,
    revision: 1,
    source_ids: sources,
    event_time_ms: decisionTime,
    available_at_ms: decisionTime,
    revision_time_ms: decisionTime,
    feedback_key: spec.feedback_key,
    message: spec.message,
    channel,
    status: "issued",
    priority: spec.priority,
    rep_id: rep.rep_id,
    reference_snapshot_id: snapshotId ?? null,
    basis_evidence_ids: [...new Set(evidenceIds)],
    reason: spec.code,
  };
}

function decisionFromMapping(prior) {
  const out = jsonable(prior);
  return out;
}

export function decideFeedback(rep, evidence, history = [], options = {}) {
  if (!rep || typeof rep !== "object") throw new PromptInputError("invalid_rep", "rep must be a mapping");
  const config = { ...A16_PROMPT_CONFIG, ...(options.config || {}) };
  const repId = rep.rep_id;
  if (typeof repId !== "string" || !repId) throw new PromptInputError("invalid_rep", "rep needs a non-empty rep_id");
  const evItems = evidenceItems(evidence);
  const entries = historyEntries(history);
  const decisions = priorDecisions(entries);

  let rawTime = rep.decision_time_ms !== undefined && rep.decision_time_ms !== null ? rep.decision_time_ms : rep.available_at_ms;
  if (rawTime === undefined || rawTime === null) {
    const times = evItems.map((x) => x.available_at_ms).filter(isFiniteNumber);
    rawTime = times.length ? Math.max(...times) : 0;
  }
  if (!isFiniteNumber(rawTime)) throw new PromptInputError("invalid_rep", "decision_time_ms must be finite");
  const decisionTime = Number(rawTime);
  if (decisionTime < 0) throw new PromptInputError("invalid_rep", "decision_time_ms must be >= 0");

  const repConditions = rep.conditions && typeof rep.conditions === "object" ? rep.conditions : {};
  let repOrdinalRaw = rep.ordinal !== undefined ? rep.ordinal : rep.rep_ordinal;
  let repOrdinal = null;
  if (repOrdinalRaw !== undefined && repOrdinalRaw !== null) {
    if (typeof repOrdinalRaw !== "number" || !Number.isInteger(repOrdinalRaw)) throw new PromptInputError("invalid_rep", "ordinal must be an integer");
    repOrdinal = repOrdinalRaw;
  }
  const sessionId = rep.session_id !== undefined && rep.session_id !== null ? rep.session_id : null;
  const setId = rep.set_id !== undefined && rep.set_id !== null ? rep.set_id : null;
  const messageId = typeof rep.message_id === "string" ? rep.message_id : null;
  const inputDigest = digestValue({ rep: jsonable(rep), evidence: jsonable(evItems) }, 20);

  const finish = ({ status, reason = null, feedback = null, selected = null, selectedEvidenceIds = [], dedupeKey = null, cooldown = null, duplicate = false, evaluations = null }) => ({
    status,
    reason,
    feedback: feedback === null ? null : jsonable(feedback),
    candidates: jsonable(evaluations !== null ? evaluations : evaluationsDefault),
    selected,
    selected_evidence_ids: selectedEvidenceIds.slice(),
    cooldown: jsonable(cooldown || { config: cooldownConfig(config), active: false }),
    evaluated_at_ms: decisionTime,
    dedupe_key: dedupeKey,
    review_prompt: null,
    duplicate,
    snapshot_id: null,
    message_id: messageId,
    session_id: sessionId,
    set_id: setId,
    rep_ordinal: repOrdinal,
    input_digest: inputDigest,
  });

  // 1. duplicate message id
  if (messageId) {
    for (const prior of decisions) {
      if (prior.message_id !== messageId || !prior.feedback || typeof prior.feedback !== "object") continue;
      if (prior.session_id !== null && prior.session_id !== undefined && typeof sessionId === "string" && String(prior.session_id) !== sessionId) continue;
      return { ...decisionFromMapping(prior), status: "duplicate", reason: "duplicate_message_id", duplicate: true };
    }
  }

  // 2. evaluate every candidate in priority order
  const specs = A16_PROMPT_CONFIG.candidates.slice().sort((a, b) => a.priority - b.priority);
  const evaluationsDefault = specs.map((spec) => evaluateCandidate(spec, evItems, { rep, repConditions, decisionTime, config }));
  const evaluations = evaluationsDefault;

  // 3. explicit freeze / invalidation
  let blockedReason = null;
  if (rep.suspected_merge === true) blockedReason = "suspected_merge_frozen";
  else if (rep.confirmed === false || rep.status === "pending_confirmation") blockedReason = "pending_confirmation";
  else if (rep.valid === false || ["superseded", "retracted"].includes(rep.status)) blockedReason = "invalid_rep";
  if (blockedReason !== null) {
    for (const row of evaluations) if (row.eligible) row.suppression_reason = blockedReason;
    const status = blockedReason === "suspected_merge_frozen" ? "frozen_suspected_merge" : blockedReason === "pending_confirmation" ? "pending_confirmation" : "not_eligible";
    return finish({ status, reason: blockedReason });
  }

  // 4. dedupe by stable prompt identity before cooldown
  for (const prior of decisions) {
    const priorKey = prior.dedupe_key;
    if (!priorKey) continue;
    for (const row of evaluations) {
      const maybeKey = disambiguationKey(rep, row.feedback_key);
      if (priorKey === maybeKey && prior.feedback && typeof prior.feedback === "object") {
        return { ...decisionFromMapping(prior), status: "duplicate", reason: "duplicate_dedupe_key", duplicate: true };
      }
    }
  }

  // 5. cooldown gate then priority selection
  const priorI = priorIssued(decisions);
  const cooldownRows = [];
  let selected = null;
  for (const row of evaluations) {
    if (!row.eligible) continue;
    const [hit, detail] = cooldownHit({ feedbackKey: row.feedback_key, sessionId, repOrdinal, decisionTime, prior: priorI, config });
    if (hit) {
      row.suppression_reason = "cooldown_active";
      row.cooldown_detail = detail;
      cooldownRows.push({ code: row.code, ...detail });
      continue;
    }
    if (selected === null) selected = row;
    else if (row.suppression_reason === null || row.suppression_reason === undefined) row.suppression_reason = "lower_priority_than_selected";
  }
  const cooldownBlock = { config: cooldownConfig(config), active: cooldownRows.length > 0, hits: cooldownRows };
  if (selected === null) {
    const anyEligible = evaluations.some((r) => r.eligible);
    if (anyEligible) return finish({ status: "suppressed_cooldown", reason: "cooldown_active", cooldown: cooldownBlock });
    const firstReason = evaluations.find((r) => r.suppression_reason)?.suppression_reason || "no_actionable_candidate";
    return finish({ status: "no_actionable_candidate", reason: firstReason, cooldown: cooldownBlock });
  }
  selected.selected = true;
  const spec = A16_PROMPT_CONFIG.candidates.find((s) => s.code === selected.code);
  const dedupeKey = disambiguationKey(rep, spec.feedback_key);
  const channelRaw = rep.channel === undefined ? "app" : rep.channel;
  const channel = ["app", "audio", "haptic", "text"].includes(channelRaw) ? channelRaw : "app";
  const feedback = makeFeedbackRecord({ rep, spec, decisionTime, dedupeKey, evidenceIds: selected.evidence_ids, snapshotId: null, channel });
  return finish({
    status: "issued", reason: null, feedback, selected: selected.code,
    selectedEvidenceIds: selected.evidence_ids, dedupeKey, cooldown: cooldownBlock,
  });
}

// ---------------------------------------------------------------------------
// Append-only prompt ledger (A16 CoachingLedger.decide_feedback subset)
// ---------------------------------------------------------------------------

function deepCopy(v) {
  return JSON.parse(JSON.stringify(v));
}

export class PromptLedger {
  constructor({ sessionId = null, config = null } = {}) {
    this.sessionId = sessionId;
    this.config = config;
    this.epoch = 0;
    this._decisionEntries = [];
    this._feedbackEntries = [];
    this._decisionsByDedupe = new Map();
  }

  /**
   * Mirrors CoachingLedger.decide_feedback: pure decide over archive history,
   * append issued decisions to both logs; other statuses go only to the
   * decision log; duplicates are returned without appending.
   */
  decideFeedback(rep, evidence, history = null) {
    const explicit = historyEntries(history);
    const combined = [...this._decisionEntries, ...explicit];
    const decision = decideFeedback(rep, evidence, combined, { config: this.config });
    if (decision.duplicate) return decision;
    if (decision.status === "issued" && decision.feedback !== null && decision.dedupe_key) {
      const existing = this._decisionsByDedupe.get(decision.dedupe_key);
      if (existing) {
        return { ...deepCopy(existing), status: "duplicate", reason: "duplicate_dedupe_key", duplicate: true };
      }
      const frozen = deepCopy(decision);
      this._decisionEntries.push(frozen);
      this._feedbackEntries.push(frozen);
      this._decisionsByDedupe.set(decision.dedupe_key, frozen);
      return decision;
    }
    this._decisionEntries.push(deepCopy(decision));
    return decision;
  }

  feedbackLog() {
    return deepCopy(this._feedbackEntries);
  }

  decisionLog() {
    return deepCopy(this._decisionEntries);
  }

  /** Read-only filtered history read (returns deep copies; never mutates the archive). */
  readHistory({ sessionId = null, asOfMs = null, status = null, kind = "decision" } = {}) {
    const source = kind === "feedback" ? this._feedbackEntries : this._decisionEntries;
    let out = source;
    if (sessionId !== null) out = out.filter((d) => d.session_id === sessionId);
    if (asOfMs !== null) out = out.filter((d) => d.evaluated_at_ms <= asOfMs);
    if (status !== null) out = out.filter((d) => d.status === status);
    return deepCopy(out);
  }

  startSession(sessionId) {
    if (typeof sessionId !== "string" || !sessionId) throw new PromptInputError("invalid_session", "session id must be non-empty");
    this.sessionId = sessionId;
    this.epoch += 1;
    return { session_id: sessionId, epoch: this.epoch, decision_log_len: this._decisionEntries.length, feedback_log_len: this._feedbackEntries.length };
  }

  resetStream(reason = "stream_lost") {
    this.epoch += 1;
    return { epoch: this.epoch, reason, decision_log_len: this._decisionEntries.length, feedback_log_len: this._feedbackEntries.length };
  }

  snapshot() {
    return {
      session_id: this.sessionId, epoch: this.epoch,
      decision_log_len: this._decisionEntries.length,
      feedback_log_len: this._feedbackEntries.length,
      feedback_ids: this._feedbackEntries.map((d) => d.feedback && d.feedback.id),
    };
  }
}

/**
 * Audio speech dedupe: a given feedback record is spoken at most once.
 * No browser/device audio API is called here: `speak()` is a pure decision.
 */
export class AudioPromptScheduler {
  constructor() {
    this._spoken = new Map();
    this._log = [];
  }

  seedFromHistory(history) {
    for (const entry of historyEntries(history)) {
      const fb = entry && entry.feedback;
      if (fb && fb.id && !this._spoken.has(fb.id)) this._spoken.set(fb.id, fb.feedback_key ?? fb.reason ?? null);
    }
    return this._spoken.size;
  }

  shouldSpeak(decision) {
    if (!decision || decision.status !== "issued" || !decision.feedback) {
      return { speak: false, reason: decision && decision.duplicate ? "duplicate_decision" : "not_issued_feedback" };
    }
    const id = decision.feedback.id;
    if (this._spoken.has(id)) return { speak: false, reason: "already_spoken", feedback_id: id };
    const key = decision.dedupe_key || null;
    if (key && this._log.some((l) => l.dedupe_key === key && l.spoken)) {
      return { speak: false, reason: "already_spoken_dedupe_key", feedback_id: id };
    }
    return { speak: true, reason: null, feedback_id: id };
  }

  speak(decision) {
    const verdict = this.shouldSpeak(decision);
    const row = {
      feedback_id: decision && decision.feedback ? decision.feedback.id : null,
      dedupe_key: decision && decision.dedupe_key ? decision.dedupe_key : null,
      spoken: verdict.speak,
      reason: verdict.reason,
    };
    this._log.push(row);
    if (verdict.speak) this._spoken.set(decision.feedback.id, decision.feedback.feedback_key ?? null);
    return row;
  }

  spokenIds() {
    return [...this._spoken.keys()];
  }

  audioLog() {
    return deepCopy(this._log);
  }
}
