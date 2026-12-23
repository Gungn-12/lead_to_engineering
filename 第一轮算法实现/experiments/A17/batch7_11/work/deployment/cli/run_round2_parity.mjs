#!/usr/bin/env node
// A17 round-2 · same fixed inputs -> Python reference vs narrow JS ports.
// Covers: A09 main candidate revision trace (projection), A11 historical
// turn_candidates+resolve_phases, A16 get_reference/update_reference/review_response,
// prompt decide_feedback recheck, and three A13 visual candidate -> JS A09 cases.

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  RepetitionLedger,
  turnCandidates,
  resolvePhases,
  getReference,
  updateReference,
  reviewResponse,
  decideFeedback,
} from "../src/index.mjs";
import { isClose } from "../src/compare.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const DATA = path.join(E, "experiments/A17/round2");
const OUT = process.env.A17_EVIDENCE_DIR ? path.resolve(E, process.env.A17_EVIDENCE_DIR) : DATA;
fs.mkdirSync(OUT, { recursive: true });
const inp = JSON.parse(fs.readFileSync(path.join(DATA, "round2_inputs.v1.json"), "utf8"));
const ref = JSON.parse(fs.readFileSync(path.join(DATA, "python_reference_round2.v1.json"), "utf8"));
const TOL = { rtol: 1e-9, atol: 1e-12 };

const checks = [];
let firstOverall = null;

function findFirstDiff(a, e, p = "", tol = TOL) {
  if (typeof e === "number" && typeof a === "number") {
    return isClose(a, e, tol) ? null : { path: p || "(root)", expected: e, actual: a };
  }
  if (Array.isArray(e) || Array.isArray(a)) {
    if (!Array.isArray(a) || !Array.isArray(e)) return { path: p, expected: Array.isArray(e) ? "array" : typeof e, actual: Array.isArray(a) ? "array" : typeof a };
    if (a.length !== e.length) return { path: `${p}.length`, expected: e.length, actual: a.length };
    for (let i = 0; i < e.length; i += 1) { const d = findFirstDiff(a[i], e[i], `${p}[${i}]`, tol); if (d) return d; }
    return null;
  }
  if (e && typeof e === "object") {
    if (!a || typeof a !== "object") return { path: p, expected: "object", actual: a ?? null };
    for (const k of Object.keys(e)) { if (!(k in a)) return { path: `${p}.${k}`, expected: e[k], actual: "missing" }; const d = findFirstDiff(a[k], e[k], `${p}.${k}`, tol); if (d) return d; }
    for (const k of Object.keys(a)) if (!(k in e)) return { path: `${p}.${k}`, expected: "absent", actual: a[k] };
    return null;
  }
  return Object.is(a, e) ? null : { path: p || "(root)", expected: e, actual: a };
}

function add(id, ok, first = null, extra = {}) {
  checks.push({ id, ok: !!ok, ...(ok ? {} : { first_divergence: first }), ...extra });
  if (!ok && firstOverall === null) firstOverall = { check_id: id, ...(first || {}) };
}

function addDeep(id, actual, expected, extra = {}) {
  const diff = findFirstDiff(actual, expected, id);
  add(id, diff === null, diff, extra);
  return diff === null;
}

// ------------------------------------------------------------- A09 main trace
const { main_candidate: c1, rev2, rev2_conflict } = inp.a09;
const ledger = new RepetitionLedger({ session_id: c1.session_id, set_id: "set-round2-a09" });
function a09Projection(r) {
  const c = r.counts;
  return {
    changed: !!r.changed,
    counts: Object.fromEntries(["completed_roundtrip", "event_units", "attempts", "non_target", "pending", "refused"].map((k) => [k, c[k]])),
    accepted: [...r.accepted_candidate_ids],
    duplicates: [...r.duplicate_candidate_ids],
    new_events: r.new_events.length,
    active: ledger.activeReps().events.map((e) => ({ id: e.id, revision: e.revision, start_ms: e.start_ms, end_ms: e.end_ms, side: e.side, status: e.status, countable: e.countable, count_class: e.count_class })),
    history_revisions: ledger.historyEvents().map((e) => e.revision),
    notice_count: r.recompute_notices.length,
    new_notice_count: r.new_notices.length,
  };
}
const jsTrace = [];
for (const [name, c] of [["ingest_rev1", c1], ["duplicate_rev1", c1], ["ingest_rev2", rev2], ["duplicate_rev2", rev2]]) {
  const r = ledger.ingestCandidates({ main: [c] });
  jsTrace.push({ name, result: a09Projection(r) });
}
for (const [name, c] of [["old_rev1_after_rev2", c1], ["conflicting_rev2", rev2_conflict]]) {
  try { ledger.ingestCandidates({ main: [c] }); jsTrace.push({ name, error: null }); }
  catch (e) { jsTrace.push({ name, error: e.code ?? e.name }); }
}
for (let i = 0; i < ref.a09_trace.length; i += 1) {
  const exp = ref.a09_trace[i].result ?? { error: ref.a09_trace[i].error };
  const got = jsTrace[i].result ?? { error: jsTrace[i].error };
  addDeep(`a09.${ref.a09_trace[i].name}`, got, exp);
}

// ------------------------------------------------------------------- A11 fixed historical vector
const turn = turnCandidates(inp.a11.rep, inp.a11.signals, { strategy: "historical" });
const resolution = resolvePhases(inp.a11.rep, turn, null, null);
addDeep("a11.turn_candidates.historical", turn, ref.a11.turn_candidates);
addDeep("a11.resolve_phases.historical", resolution, ref.a11.resolution);

// ------------------------------------------------------------------- A16 reference projection
const snap = getReference(inp.a16_reference.context, inp.a16_reference.as_of);
const sm = snap.metrics.elbow_rom_deg;
const snapProj = {
  snapshot_id: snap.snapshot_id, revision: snap.revision, as_of_ms: snap.as_of_ms,
  statuses: snap.statuses, values: snap.values, units: snap.units, reasons: snap.reasons,
  comparability: {
    status: snap.comparability.status, comparable: snap.comparability.comparable,
    missing_keys: snap.comparability.missing_keys, mismatched_keys: snap.comparability.mismatched_keys,
    matched_keys: snap.comparability.matched_keys, profile: snap.comparability.profile,
    required_keys: snap.comparability.required_keys,
  },
  metric: {
    value: sm.value, unit: sm.unit, quality: sm.quality, status: sm.status, reason: sm.reason,
    n_required: sm.n_required, n_valid: sm.n_valid, aggregation: sm.aggregation,
    measurement_definition: sm.measurement_definition, version: sm.version,
    eligible_observation_ids: sm.eligible_observation_ids,
  },
  entries: snap.entries,
};
addDeep("a16.get_reference.contract_projection", snapProj, ref.a16.reference_snapshot,
  { note: "projection excludes per-metric checks details / visible_history / record / context_view" });

const update = updateReference({ rep_id: "rep-1", observations: inp.a16_reference.context.observations });
addDeep("a16.update_reference.pure_mode", update, ref.a16.update_reference);

const reviewChecks = {};
for (const c of inp.a16_review) {
  const r = reviewResponse(c.prompt, c.post);
  const e = c.expected;
  const fields = ["review_id", "feedback_id", "status", "reasons", "scope", "target_metric", "unit", "aggregation", "changes", "mdc_valid", "mdc_issues", "causal_claim"];
  const got = Object.fromEntries(fields.map((k) => [k, r[k]]));
  const exp = Object.fromEntries(fields.map((k) => [k, e[k]]));
  const okFields = addDeep(`a16.review.${c.id}.fields`, got, exp);
  add(`a16.review.${c.id}.improved`, r.improved === c.improved, { expected: c.improved, actual: r.improved });
  reviewChecks[c.id] = { status: r.status, improved: r.improved, reasons: r.reasons };
}

// existing prompt decision, recheck after A16-B7FIX-R1 metadata update
const fb = decideFeedback(inp.a16_feedback.rep, inp.a16_feedback.evidence, inp.a16_feedback.history);
addDeep("a16_feedback.decide_feedback.latest", fb, ref.a16_feedback.decision);

// ---------------------------------------------- A13 visual candidates -> JS A09
const visual = [];
for (let i = 0; i < inp.a13_visual_cases.length; i += 1) {
  const c = inp.a13_visual_cases[i];
  const lv = new RepetitionLedger({ session_id: "sess-a13-synth", set_id: "set-a13-synth" });
  const proj = (r) => ({
    changed: !!r.changed,
    counts: Object.fromEntries(["completed_roundtrip", "event_units", "attempts", "non_target", "pending", "refused"].map((k) => [k, r.counts[k]])),
    active: lv.activeReps().events.map((e) => ({ id: e.id, revision: e.revision, start_ms: e.start_ms, end_ms: e.end_ms, side: e.side, status: e.status, countable: e.countable, count_class: e.count_class })),
    accepted: [...r.accepted_candidate_ids], duplicates: [...r.duplicate_candidate_ids],
    evidence_ids: [...lv.activeReps().events[0].evidence_ids],
  });
  const r1 = lv.ingestVisualCandidates([c.candidate], c.evidence);
  const p1 = proj(r1);
  const r2 = lv.ingestVisualCandidates([c.candidate], c.evidence);
  const p2 = proj(r2);
  const expected = ref.a13_visual_cases[i];
  addDeep(`visual.${c.id}.first`, p1, expected.first);
  addDeep(`visual.${c.id}.replay`, p2, expected.replay);
  const m = c.metrics;
  add(`visual.${c.id}.shape_criteria`, c.id === "short_400ms" ? m.duration_ms < 800
    : c.id === "low_15deg" ? m.rom_deg < 20 : m.max_elbow_deg < 145,
    null, { metrics: m, a13: c.a13, note: c.note });
  visual.push({
    id: c.id, note: c.note, metrics: m, a13: c.a13,
    reachable: p1.counts.completed_roundtrip === 1 && p1.active.length === 1,
    first: p1, replay: p2,
  });
  add(`visual.${c.id}.reaches_new_js_a09_ledger`, p1.counts.completed_roundtrip === 1 && p1.active.length === 1,
    null, { counts: p1.counts, active: p1.active });
}

const nodeOut = {
  schema_version: "a17.round2.node_result.v1",
  delivery_version: "A17-B7-ROUND2-R1",
  node_version: process.version,
  a09_trace: jsTrace,
  a11: { turn_candidates: turn, resolution },
  a16: {
    reference_snapshot_projection: snapProj,
    update_reference: update,
    review: Object.fromEntries(inp.a16_review.map((c) => [c.id, reviewResponse(c.prompt, c.post)])),
    feedback_decision: fb,
  },
  a13_visual_cases: visual,
};
fs.writeFileSync(path.join(OUT, "node_round2_result.json"), JSON.stringify(nodeOut, null, 2) + "\n");

const failed = checks.filter((c) => !c.ok);
const parity = {
  schema_version: "a17.round2.parity_result.v1",
  delivery_version: "A17-B7-ROUND2-R1",
  node_version: process.version,
  tolerance: TOL,
  comparison_mode: "contract-field projection; not a claim of full A09/A16 object equality",
  checks,
  summary: { total_checks: checks.length, passed: checks.length - failed.length, failed: failed.length, ok: failed.length === 0, first_divergence: firstOverall },
  review_checks: reviewChecks,
  visual_chain: visual.map((v) => ({ id: v.id, metrics: v.metrics, a13: v.a13, reachable: v.reachable })),
};
fs.writeFileSync(path.join(OUT, "parity_round2_result.json"), JSON.stringify(parity, null, 2) + "\n");
console.log(JSON.stringify({ summary: parity.summary, visual_chain: parity.visual_chain }, null, 2));
process.exitCode = failed.length === 0 ? 0 : 1;
