// A17 round-2 · narrow JS port of A16 get_reference / update_reference / review_response.
// Scope: pure-mode one-query reference with standard condition profile and at most
// 3 valid median observations; pure-mode update; same-set review of 2 pre + 2 post
// reps with the P2/P3 hardening (conditions, identity, causal time, versions, units,
// MDC).  NOT ported: reference snapshot ledger/revision families, all history scopes,
// next-set/maintenance edge breadth, all error/visibility variants.
// It is an independent JS re-implementation, not a production qualification.

import crypto from "node:crypto";

const FIX_VERSION = "A16-B7FIX-R1";
const FIX_CONFIG_VERSION = "A16-CFG-B7FIX-R1";

export const A16_REVIEW_CONFIG = Object.freeze({
  config_version: FIX_CONFIG_VERSION,
  algorithm_version: FIX_VERSION,
  review_aggregation: "mean",
  review_min_metric_quality: 0.5,
  review_rom_shrink_tolerance_deg: 3.0,
  review_lean_increase_tolerance_deg: 3.0,
  reference_min_quality: 0.5,
  reference_take_first_n: 3,
  condition_profiles: {
    standard: ["action_variant", "load_kg", "camera_position", "side", "wear_orientation", "strap_tightness", "calibration_version"],
    tempo: ["action_variant", "load_kg", "camera_position", "side", "wear_orientation", "strap_tightness", "calibration_version", "target_tempo", "rom_band", "measurement_method"],
    support: ["platform_calibration", "foot_position_orientation", "support_condition", "support_task", "action_variant", "loaded_side", "load_kg", "time_window", "filter_version"],
  },
});

const LEAN_ALIASES = ["trunk_lean_back_deg", "trunk_lean_deg", "lean_back_deg", "trunk_backward_lean_deg"];
const ROM_ALIASES = ["elbow_rom_deg", "elbow_rom", "rom_deg", "elbow_angle_rom_deg"];

function isFiniteNum(v) { return typeof v === "number" && Number.isFinite(v); }
function nonempty(v) { return typeof v === "string" && v.trim().length > 0; }
function digest(text, length = 20) { return crypto.createHash("sha1").update(text, "utf8").digest("hex").slice(0, length); }
function canon(v) {
  if (v === null || v === undefined) return "null";
  if (typeof v !== "object") return JSON.stringify(v);
  if (Array.isArray(v)) return "[" + v.map(canon).join(",") + "]";
  return "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + canon(v[k])).join(",") + "}";
}
function canonPyFloat(v) {
  // Python json.dumps of the parsed A16 fixture: numeric mdc values are floats.
  if (v === null || v === undefined) return "null";
  if (typeof v === "number") return Number.isInteger(v) ? `${v}.0` : JSON.stringify(v);
  if (typeof v !== "object") return JSON.stringify(v);
  if (Array.isArray(v)) return "[" + v.map(canonPyFloat).join(",") + "]";
  return "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + canonPyFloat(v[k])).join(",") + "}";
}
function clone(v) { return JSON.parse(JSON.stringify(v)); }
function sameJson(a, b) { return canon(a) === canon(b); }

function requiredKeys(profile) {
  const keys = A16_REVIEW_CONFIG.condition_profiles[profile ?? "standard"];
  if (!keys) throw Object.assign(new Error("invalid_condition_profile"), { code: "invalid_condition_profile" });
  return keys;
}

function checkConditionRows(promptConditions, rows, keys) {
  const missing = new Set(), mismatched = new Set();
  const checks = [];
  for (const k of keys) {
    const ref = promptConditions ? promptConditions[k] : undefined;
    let rowMissing = false, rowMismatch = false;
    for (const row of rows) {
      if (!row || !(k in row)) rowMissing = true;
      else if (!sameJson(row[k], ref)) rowMismatch = true;
    }
    const status = rowMissing ? "key_missing" : rowMismatch ? "mismatch" : "match";
    if (rowMissing) missing.add(k);
    if (rowMismatch) mismatched.add(k);
    checks.push({ key: k, current: ref ?? null, reference: rowMismatch ? null : ref ?? null, match: status === "match", status });
  }
  const status = missing.size ? "condition_missing" : mismatched.size ? "condition_mismatch" : "comparable";
  return { status, comparable: status === "comparable", required_keys: [...keys], missing_keys: [...missing], mismatched_keys: [...mismatched], matched_keys: checks.filter((c) => c.match).map((c) => c.key), checks };
}

// ---------------------------------------------------------------- reference
function conditionToString(v) {
  if (typeof v === "string") return JSON.stringify(v);
  if (v === false) return "false";
  if (v === true) return "true";
  return String(v);
}
function buildContextKey(conditions, keys) {
  const ordered = [];
  for (const k of [...keys, ...Object.keys(conditions).sort()]) if (!ordered.includes(k)) ordered.push(k);
  return ordered.map((k) => `${k}=${k in conditions ? conditionToString(conditions[k]) : "<missing>"}`).join("|");
}

function median(values) {
  const a = values.slice().sort((x, y) => x - y);
  const n = a.length;
  return n % 2 ? a[(n - 1) / 2] : (a[n / 2 - 1] + a[n / 2]) / 2;
}

/**
 * Pure-mode reference snapshot for one metric query.  Supported context fields:
 * subject_id, conditions, metric_queries[0], observations, optional condition_profile,
 * set_id, as_of.  Contract projection: statuses/values/units/reasons/quality/n_valid.
 */
export function getReference(context, asOf, options = {}) {
  if (!context || typeof context !== "object") throw Object.assign(new Error("invalid_context"), { code: "invalid_context" });
  if (!isFiniteNum(asOf) || asOf < 0) throw Object.assign(new Error("invalid_as_of"), { code: "invalid_as_of" });
  const profile = context.condition_profile ?? "standard";
  const keys = requiredKeys(profile);
  const conditions = context.conditions ?? {};
  const queryRaw = context.metric_queries;
  if (!Array.isArray(queryRaw) || queryRaw.length !== 1) throw Object.assign(new Error("A17_A16_REF_NOT_PORTED"), { code: "A17_A16_REF_NOT_PORTED" });
  const query = queryRaw[0];
  const keysOut = Object.keys(context.conditions ?? {}).length ? context.conditions : {};
  const comp = checkConditionRows(conditions, (context.observations ?? []).map((o) => o.conditions ?? {}), keys);

  const visible = (context.observations ?? []).filter((o) => isFiniteNum(o.available_at_ms) && o.available_at_ms <= asOf);
  // latest revision per (rep_id, metric_key, phase) lineage among visible observations
  const lineage = new Map();
  for (const o of visible) {
    const k = `${o.rep_id}|${o.metric_key}|${o.phase}`;
    const prev = lineage.get(k);
    if (!prev || (o.revision ?? 1) > (prev.revision ?? 1)) lineage.set(k, o);
  }
  const eligible = [];
  for (const o of [...lineage.values()].filter((o) => o.metric_key === query.metric_key && o.phase === query.phase
      && o.unit === query.unit && (o.measurement_definition ?? null) === (query.measurement_definition ?? null)
      && o.status === "available" && o.valid !== false && o.exclude_reason == null
      && isFiniteNum(o.value) && isFiniteNum(o.quality) && o.quality >= A16_REVIEW_CONFIG.reference_min_quality
      && sameJson(o.conditions ?? {}, conditions) && sameJson(o.conditions ?? {}, conditions)).sort((a, b) => ((a.event_time_ms ?? 0) - (b.event_time_ms ?? 0)) || String(a.observation_id).localeCompare(String(b.observation_id)))) eligible.push(o);
  const take = eligible.slice(0, A16_REVIEW_CONFIG.reference_take_first_n);
  const available = take.length >= 3;
  const value = available ? median(take.map((o) => Number(o.value))) : null;
  const quality = take.length ? Math.min(...take.map((o) => Number(o.quality))) : 0.0;
  const version = `${query.measurement_definition ?? "unknown"}|median3|${FIX_VERSION}`;
  const eligibleIds = take.map((o) => o.observation_id);
  const metric = {
    metric_key: query.metric_key, phase: query.phase, value, unit: query.unit, quality, status: available ? "available" : "pending",
    reason: available ? null : (take.length ? "insufficient_valid_repetitions" : "no_observations_visible"), n_required: 3,
    n_valid: take.length, aggregation: "median", measurement_definition: query.measurement_definition ?? null,
    version, contributions: take, eligible_observation_ids: eligibleIds, excluded: [], superseded: [],
  };
  const entry = { metric_key: query.metric_key, value, unit: query.unit, quality, status: metric.status,
    source_ids: eligibleIds, version };
  if (!available) entry.reason = metric.reason;
  const comparability = { ...comp, profile, required_keys: keys };
  const scope = context.scope ?? "set";
  const scopeSetId = context.set_id ?? null;
  const qNorm = Object.fromEntries(Object.entries(query).filter(([k]) => ["metric_key", "phase", "unit", "measurement_definition", "domain"].includes(k)));
  const familySignature = canon({
    subject_id: context.subject_id ?? null, context_key: buildContextKey(conditions, keys), condition_profile: profile,
    queries: [qNorm], scope, scope_set_id: scopeSetId,
    exclude_rep_ids: Array.isArray(context.exclude_rep_ids) ? [...context.exclude_rep_ids].sort() : [],
  });
  const asOfCanon = Number.isInteger(asOf) ? `${asOf}.0` : JSON.stringify(asOf);
  const snapshot_id = "a16refp-" + digest(familySignature + "|as_of=" + asOfCanon, 20);
  const result = {
    snapshot_version: "1.0.0", algorithm_version: FIX_VERSION, snapshot_id, revision: 1, as_of_ms: asOf,
    subject_id: context.subject_id ?? null, context_key: buildContextKey(conditions, keys), condition_profile: profile,
    conditions: clone(conditions), comparability,
    values: { [query.metric_key]: value }, statuses: { [query.metric_key]: metric.status },
    units: { [query.metric_key]: query.unit }, reasons: { [query.metric_key]: metric.reason },
    metrics: { [query.metric_key]: metric }, entries: [entry],
    value(metricKey = query.metric_key) { return this.values[metricKey]; },
  };
  return result;
}

// ------------------------------------------------------------- update_reference
export function updateReference(rep, options = {}) {
  // Pure mode only: validates shape and reports accepted observations.  No persistent ledger.
  if (!rep || typeof rep !== "object") throw Object.assign(new Error("invalid_rep"), { code: "invalid_rep" });
  if (rep.suspected_merge === true) return { accepted: false, status: "frozen", reason: "suspected_merge_frozen", session_id: null, rep_id: rep.rep_id ?? null, accepted_observations: [], superseded_observations: [], rejected_observations: [], watermark_ms: null, epoch: 0 };
  if (rep.confirmed === false || rep.status === "pending_confirmation") return { accepted: false, status: "rejected", reason: "pending_confirmation", session_id: null, rep_id: rep.rep_id ?? null, accepted_observations: [], superseded_observations: [], rejected_observations: [], watermark_ms: null, epoch: 0 };
  const obs = Array.isArray(rep.observations) ? rep.observations : (Array.isArray(rep.reference_inputs) ? rep.reference_inputs : [rep]);
  const ids = obs.map((o) => o.observation_id).filter(Boolean);
  const wm = obs.reduce((m, o) => isFiniteNum(o.available_at_ms) ? Math.max(m, o.available_at_ms) : m, -Infinity);
  return { accepted: true, status: "accepted", reason: null, session_id: null, rep_id: rep.rep_id ?? null,
    accepted_observations: ids, superseded_observations: [], rejected_observations: [],
    watermark_ms: Number.isFinite(wm) ? wm : null, epoch: 0 };
}

// -------------------------------------------------------------- review_response
function repValid(r) {
  if (r.valid === false) return false;
  if (r.superseded === true || r.superseded_by) return false;
  if (["superseded", "retracted", "pending", "pending_confirmation"].includes(r.status)) return false;
  return true;
}
function repId(r) { return r.rep_id !== undefined && r.rep_id !== null ? String(r.rep_id) : "rep-unknown"; }
function repTime(r) { for (const k of ["event_time_ms", "available_at_ms"]) if (isFiniteNum(r[k])) return r[k]; return 0; }
function repRevision(r) { const v = r.revision ?? 1; return typeof v === "number" && Number.isInteger(v) ? v : 1; }
function dedupeReps(reps) {
  const by = new Map();
  for (const r of reps) {
    if (!r || typeof r !== "object") continue;
    const k = repId(r), old = by.get(k);
    if (!old || repRevision(r) >= repRevision(old)) by.set(k, r);
  }
  return [...by.values()].sort((a, b) => (repTime(a) - repTime(b)) || repId(a).localeCompare(repId(b)));
}
function visibilityBlocked(r, kind) {
  const v = r.visibility;
  if (v && typeof v === "object") {
    if (kind === "lean" && v.hip === false) return "hip_landmark_occluded";
    if (kind === "lean" && v.shoulder === false) return "shoulder_landmark_occluded";
    if (kind === "rom" && v.elbow === false) return "elbow_landmark_occluded";
    if (kind === "target" && v.arm === false) return "arm_landmark_occluded";
  }
  if (kind === "lean" && (r.hip_occluded === true || r.hip_visible === false)) return "hip_landmark_occluded";
  if (kind === "rom" && (r.elbow_occluded === true || r.elbow_visible === false)) return "elbow_landmark_occluded";
  return null;
}
function readMetric(rep, names, kind, expectedUnit) {
  const blocked = visibilityBlocked(rep, kind);
  if (blocked) return { value: null, quality: null, reason: blocked, evidence_id: null };
  let raw;
  for (const name of names) {
    if (rep.metrics && name in rep.metrics) { raw = rep.metrics[name]; break; }
    if (name in rep) { raw = rep[name]; break; }
  }
  if (raw === undefined || raw === null) return { value: null, quality: null, reason: "metric_missing", evidence_id: null };
  let value, quality, unit, evidenceId;
  if (typeof raw === "object") {
    const status = raw.status ?? "available";
    if (status !== "available") return { value: null, quality: raw.quality ?? null, reason: raw.reason ?? `metric_${status}`, evidence_id: raw.evidence_id ?? null };
    value = raw.value; quality = raw.quality; unit = raw.unit; evidenceId = raw.evidence_id ?? null;
  } else { value = raw; quality = rep.quality ?? 1.0; unit = rep.unit; evidenceId = rep.evidence_id ?? null; }
  if (!isFiniteNum(value)) return { value: null, quality, reason: "metric_value_missing", evidence_id: evidenceId };
  if (quality === undefined || quality === null) return { value: null, quality: null, reason: "metric_quality_missing", evidence_id: evidenceId };
  if (!isFiniteNum(quality) || quality < 0 || quality > 1) throw Object.assign(new Error("invalid_review_rep"), { code: "invalid_review_rep" });
  if (quality < A16_REVIEW_CONFIG.review_min_metric_quality) return { value: null, quality, reason: "metric_quality_below_threshold", evidence_id: evidenceId };
  if (expectedUnit !== undefined && expectedUnit !== null) {
    if (unit === undefined || unit === null || unit === "") return { value: null, quality, reason: "metric_unit_missing", evidence_id: evidenceId };
    if (String(unit) !== expectedUnit) return { value: null, quality, reason: "metric_unit_mismatch", evidence_id: evidenceId };
  }
  return { value: Number(value), quality: Number(quality), reason: null, evidence_id: evidenceId };
}
function evaluateRep(rep, prompt) {
  const t = readMetric(rep, [String(prompt.target_metric)], "target", String(prompt.unit));
  const l = readMetric(rep, LEAN_ALIASES, "lean", "deg");
  const r = readMetric(rep, ROM_ALIASES, "rom", "deg");
  return { target: t, lean_back: l, elbow_rom: r };
}
function agg(values, aggregation) {
  if (aggregation === "mean") return values.reduce((s, v) => s + v, 0) / values.length;
  if (aggregation === "median") return median(values);
  throw Object.assign(new Error("invalid_aggregation"), { code: "invalid_aggregation" });
}
function emptyChanges(prompt) {
  return { target_metric: prompt.target_metric, unit: prompt.unit, target_deviation_delta: null, trunk_lean_back_delta_deg: null, elbow_rom_delta_deg: null };
}
function dedupe(a) { return [...new Set(a)]; }
function windowIntegrity(prompt, pre, post) {
  const missing = [], mismatch = [];
  const issued = prompt.issued_at_ms;
  if (!isFiniteNum(issued)) missing.push("prompt_issued_at_missing");
  const promptSubject = prompt.subject_id, promptSession = prompt.session_id, promptSet = prompt.set_id;
  if (!nonempty(promptSubject)) missing.push("prompt_subject_missing");
  if (!nonempty(promptSession)) missing.push("prompt_session_missing");
  for (const [label, window] of [["pre", pre], ["post", post]]) {
    const seen = new Set();
    for (const rep of window) {
      const ev = rep.event_time_ms, av = rep.available_at_ms, evv = rep.event_version;
      if (!isFiniteNum(ev)) missing.push(`${label}_event_time_ms_missing`);
      if (!isFiniteNum(av)) missing.push(`${label}_available_at_ms_missing`);
      if (!nonempty(evv)) missing.push(`${label}_event_version_missing`);
      else if (seen.has(evv)) missing.push(`duplicate_event_version_in_${label}_window`);
      else seen.add(evv);
      if ("revision" in rep && (typeof rep.revision !== "number" || !Number.isInteger(rep.revision) || rep.revision < 1)) missing.push(`${label}_revision_invalid`);
      const sub = rep.subject_id;
      if (!nonempty(sub)) missing.push(`${label}_subject_missing`);
      else if (nonempty(promptSubject) && sub !== promptSubject) mismatch.push(`${label}_subject_mismatch`);
      const sess = rep.session_id;
      if (!nonempty(sess)) missing.push(`${label}_session_missing`);
      else if (nonempty(promptSession) && sess !== promptSession) mismatch.push(`${label}_session_mismatch`);
      if (promptSet !== undefined && promptSet !== null) {
        if (!nonempty(rep.set_id)) missing.push(`${label}_set_missing`);
        else if (label === "pre" && String(rep.set_id) !== String(promptSet)) mismatch.push("pre_set_mismatch");
      }
      if (isFiniteNum(ev) && isFiniteNum(av) && av < ev) mismatch.push(`${label}_available_before_event_time`);
      if (isFiniteNum(issued) && isFiniteNum(ev)) {
        if (label === "pre" && ev >= issued) mismatch.push("pre_rep_event_not_before_prompt");
        if (label === "post" && ev <= issued) mismatch.push("post_rep_event_not_after_prompt");
      }
      if (isFiniteNum(issued) && isFiniteNum(av)) {
        if (label === "pre" && av > issued) mismatch.push("pre_available_after_prompt");
        if (label === "post" && av < issued) mismatch.push("post_available_before_prompt");
      }
    }
  }
  const preIds = new Set(pre.map(repId)), postIds = new Set(post.map(repId));
  if ([...preIds].some((x) => postIds.has(x))) mismatch.push("pre_post_rep_overlap");
  const preV = new Set(pre.map((r) => r.event_version).filter(nonempty));
  const postV = new Set(post.map((r) => r.event_version).filter(nonempty));
  if ([...preV].some((x) => postV.has(x))) mismatch.push("pre_post_event_version_overlap");
  return { missing, mismatch };
}

export function reviewResponse(prompt, subsequentReps, options = {}) {
  if (!prompt || typeof prompt !== "object") throw Object.assign(new Error("invalid_prompt"), { code: "invalid_prompt" });
  for (const req of ["feedback_id", "target_metric", "unit", "aggregation"]) {
    if (!nonempty(prompt[req])) throw Object.assign(new Error("invalid_prompt"), { code: "invalid_prompt" });
  }
  const aggName = String(prompt.aggregation);
  if (!["mean", "median"].includes(aggName)) throw Object.assign(new Error("invalid_aggregation"), { code: "invalid_aggregation" });
  let reps = subsequentReps ?? [];
  if (reps && typeof reps === "object" && !Array.isArray(reps)) reps = [reps];
  if (!Array.isArray(reps)) throw Object.assign(new Error("invalid_subsequent_reps"), { code: "invalid_subsequent_reps" });
  const profile = prompt.condition_profile ?? "standard";
  const keys = requiredKeys(profile);
  const promptConditions = prompt.conditions ?? {};
  const promptSetId = prompt.set_id ?? null;
  const deduped = dedupeReps(reps);
  const valid = deduped.filter(repValid);
  const sourceSetIds = [...new Set([...valid.map((r) => r.set_id).filter((v) => v !== undefined && v !== null).map(String), ...(promptSetId ? [String(promptSetId)] : [])])].sort();

  const result = (status, reasons, changes, more = {}) => ({
    review_id: "a16rv-" + digest(canonPyFloat({ feedback_id: prompt.feedback_id, post_ids: valid.map((r) => String(r.rep_id ?? "")), post_event_versions: valid.map((r) => r.event_version ?? null), aggregation: aggName, mdc: more.review_mdc ?? null, scope: more.scope ?? "same_set_short_term" }), 20),
    feedback_id: prompt.feedback_id, status, reasons: dedupe(reasons), scope: more.scope ?? "same_set_short_term",
    target_metric: prompt.target_metric, unit: prompt.unit, aggregation: aggName,
    changes, mdc_valid: more.mdc_valid ?? false, mdc_issues: more.mdc_issues ?? [],
    comparability: more.comparability ?? { comparable: false, status: "not_evaluated" },
    improved: ["short_term_improvement_observed", "next_set_maintenance_observed"].includes(status) ? true : (status === "not_confirmed" ? false : null),
    pre_window: more.pre_window ?? null, post_window: more.post_window ?? null,
    causal_claim: false,
  });

  if (!valid.length) return result("pending", [deduped.length ? "insufficient_followup_valid_reps" : "no_subsequent_reps"], emptyChanges(prompt));
  const validSets = [...new Set(valid.map((r) => r.set_id).filter((v) => v !== undefined && v !== null).map(String))];
  if (validSets.length > 1) return result("not_comparable", ["mixed_set_sources"], emptyChanges(prompt), { scope: "mixed_set_sources" });
  let scope = "same_set_short_term";
  if (validSets.length && promptSetId !== null && validSets[0] !== String(promptSetId)) scope = "next_set_unprompted";
  // This narrow port only implements the same-set branch (A16 next-set rules are NOT ported).
  if (scope !== "same_set_short_term") return result("pending", ["A17_A16_NEXT_SET_NOT_PORTED"], emptyChanges(prompt), { scope });
  const rowConditions = valid.map((r) => r.conditions);
  if (rowConditions.some((x) => !x || typeof x !== "object")) return result("not_comparable", ["condition_missing"], emptyChanges(prompt));
  const comp = checkConditionRows(promptConditions, rowConditions, keys);
  if (!comp.comparable) return result("not_comparable", [comp.status, "same_set_condition_check_failed"], emptyChanges(prompt), { comparability: comp });
  const preRaw = Array.isArray(prompt.pre_reps) ? prompt.pre_reps : [];
  const preValid = dedupeReps(preRaw).filter(repValid);
  const preTwo = preValid.slice(-2), postTwo = valid.slice(0, 2);
  if (postTwo.length < 2) return result("pending", ["insufficient_followup_valid_reps"], emptyChanges(prompt));
  if (preTwo.length < 2) return result("pending", ["insufficient_pre_window"], emptyChanges(prompt));
  const integrity = windowIntegrity(prompt, preTwo, postTwo);
  if (integrity.missing.length) return result("pending", [...dedupe(integrity.missing), "review_window_evidence_missing"], emptyChanges(prompt));
  if (integrity.mismatch.length) return result("not_comparable", dedupe(integrity.mismatch), emptyChanges(prompt));
  const preRows = preTwo.map((r) => r.conditions);
  if (preRows.some((x) => !x || typeof x !== "object")) return result("not_comparable", ["pre_condition_missing"], emptyChanges(prompt));
  const preComp = checkConditionRows(promptConditions, preRows, keys);
  if (!preComp.comparable) return result("not_comparable", [preComp.status, "pre_window_condition_check_failed"], emptyChanges(prompt));
  const preEval = preTwo.map((r) => evaluateRep(r, prompt));
  const postEval = postTwo.map((r) => evaluateRep(r, prompt));
  const firstMissing = (evs, key) => { for (const e of evs) if (e[key].value === null) return e[key].reason ?? `${key}_missing`; return null; };
  for (const [key, prefix, reason] of [["target", "target_metric", "target_metric_evidence_unavailable"], ["lean_back", "compensation", "compensation_evidence_unavailable"], ["elbow_rom", "rom", "rom_evidence_unavailable"]]) {
    const mp = firstMissing(preEval, key), ma = firstMissing(postEval, key);
    if (mp !== null || ma !== null) return result("pending", [reason, `${prefix}:${ma ?? mp}`], emptyChanges(prompt));
  }
  const aggValues = (evs, key) => agg(evs.map((e) => e[key].value), aggName);
  const preT = aggValues(preEval, "target"), postT = aggValues(postEval, "target");
  const preL = aggValues(preEval, "lean_back"), postL = aggValues(postEval, "lean_back");
  const preR = aggValues(preEval, "elbow_rom"), postR = aggValues(postEval, "elbow_rom");
  const changes = { target_metric: prompt.target_metric, unit: prompt.unit, target_deviation_delta: preT - postT, trunk_lean_back_delta_deg: postL - preL, elbow_rom_delta_deg: postR - preR };

  // MDC: only accepts same-condition, same-unit, same-aggregation metadata (P2 hardening).
  const mdc = prompt.mdc;
  const issues = [];
  let mdcValid = true;
  if (!mdc || typeof mdc !== "object") { mdcValid = false; issues.push("mdc_missing"); }
  else {
    if (!(isFiniteNum(mdc.value) && mdc.value > 0)) issues.push("mdc_value_invalid");
    if (mdc.unit !== prompt.unit) issues.push("mdc_unit_mismatch");
    if (mdc.aggregation !== prompt.aggregation) issues.push("mdc_aggregation_mismatch");
    if (!nonempty(mdc.source)) issues.push("mdc_source_missing");
    if (mdc.same_condition === false) issues.push("mdc_condition_mismatch");
    const condOk = mdc.condition_key !== undefined && mdc.condition_key === prompt.condition_key;
    const condEq = mdc.conditions && sameJson(mdc.conditions, promptConditions);
    if (!condOk && !condEq) issues.push("mdc_condition_mismatch");
    mdcValid = issues.length === 0;
  }
  if (!mdcValid) return result("observed_change_only", ["mdc_invalid", ...issues], changes, { mdc_valid: false, mdc_issues: issues });
  const exceeds = changes.target_deviation_delta > mdc.value;
  const reasons = [];
  if (!exceeds) reasons.push("delta_not_above_mdc");
  if (changes.elbow_rom_delta_deg < -A16_REVIEW_CONFIG.review_rom_shrink_tolerance_deg) reasons.push("rom_shrunk");
  if (changes.trunk_lean_back_delta_deg > A16_REVIEW_CONFIG.review_lean_increase_tolerance_deg) reasons.push("lean_back_increased");
  return result(reasons.length ? "not_confirmed" : "short_term_improvement_observed", reasons, changes, { mdc_valid: true, mdc_issues: [], review_mdc: prompt.mdc });
}

export function get_reference(...args) { return getReference(...args); }
export function update_reference(...args) { return updateReference(...args); }
export function review_response(...args) { return reviewResponse(...args); }
