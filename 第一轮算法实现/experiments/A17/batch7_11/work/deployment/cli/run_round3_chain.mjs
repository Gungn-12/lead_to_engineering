#!/usr/bin/env node
// A17 round-3 · ONE fixed 7B SMB1 stream through decode -> A08 candidate -> A10
// whole-session features/probability/class -> A09 event revision -> A11 historical
// phase -> A16 feedback -> prompt ledger/audio speak-once.  Same raw input is
// processed by Python (python_reference_round3) and this JS chain.

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  decodeLine, ShadowSession, loadModel, wholeSessionFeatures, classifyWholeSession,
  RepetitionLedger, turnCandidates, resolvePhases, decideFeedback,
  PromptLedger, AudioPromptScheduler,
} from "../src/index.mjs";
import { isClose } from "../src/compare.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const DATA = path.join(E, "experiments/A17/round3");
const OUT = process.env.A17_EVIDENCE_DIR ? path.resolve(E, process.env.A17_EVIDENCE_DIR) : DATA;
fs.mkdirSync(OUT, { recursive: true });
const inp = JSON.parse(fs.readFileSync(path.join(DATA, "round3_inputs.v1.json"), "utf8"));
const ref = JSON.parse(fs.readFileSync(path.join(DATA, "python_reference_round3.v1.json"), "utf8"));
const stream = JSON.parse(fs.readFileSync(path.join(E, inp.stream_path), "utf8"));
const TOL = { rtol: 1e-9, atol: 1e-12 };

const checks = [];
let firstOverall = null;
function firstDiff(a, e, p = "") {
  if (typeof e === "number" && typeof a === "number") {
    return isClose(a, e, TOL) ? null : { path: p || "(root)", expected: e, actual: a };
  }
  if (Array.isArray(e) || Array.isArray(a)) {
    if (!Array.isArray(a) || !Array.isArray(e)) return { path: p, expected: "array", actual: typeof a };
    if (a.length !== e.length) return { path: `${p}.length`, expected: e.length, actual: a.length };
    for (let i = 0; i < e.length; i += 1) { const d = firstDiff(a[i], e[i], `${p}[${i}]`); if (d) return d; }
    return null;
  }
  if (e && typeof e === "object") {
    if (!a || typeof a !== "object") return { path: p, expected: "object", actual: a ?? null };
    for (const k of Object.keys(e)) { if (!(k in a)) return { path: `${p}.${k}`, expected: e[k], actual: "missing" }; const d = firstDiff(a[k], e[k], `${p}.${k}`); if (d) return d; }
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
  const d = firstDiff(actual, expected, id);
  add(id, d === null, d, extra);
  return d === null;
}

// ---- stage 0: raw decode ----
const blocks = stream.lines.map((line) => decodeLine(line));
const nEmg = blocks.reduce((n, b) => n + b.channels.emg.values.length, 0);
const nImu = blocks.reduce((n, b) => n + b.channels.imu.values.length, 0) / 9;
const nFlex = blocks.reduce((n, b) => n + b.channels.flex.values.length, 0);
addDeep("decode.counts", { n_lines: stream.lines.length, n_decoded: blocks.length, n_emg: nEmg, n_imu: nImu, n_flex: nFlex }, ref.decode);

// ---- stage 1: stream candidate from ShadowSession ----
const modelA08 = loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu"));
const shadow = new ShadowSession({ model: modelA08, sessionId: stream.session_id, sourceIds: stream.source_ids });
let candidate = null;
for (let i = 0; i < stream.lines.length; i += 1) {
  const rec = shadow.processBlock(stream.lines[i], { arrivalMs: (i + 1) * 100 });
  if (rec.candidates && rec.candidates.length) candidate = rec.candidates[0];
}
const fin = shadow.finalizeSet();
add("stream.candidate_present", candidate !== null, { path: "candidate", expected: "present", actual: null });
addDeep("stream.candidate", candidate, ref.candidate);
add("stream.shadow_readonly", shadow.stats.ledgerWrites === 0 && shadow.stats.countWrites === 0 && shadow.stats.promptWrites === 0 && shadow.stats.audioCalls === 0,
  null, { stats: shadow.stats });

// ---- stage 2: assemble same decoded signals, whole-session A10 ----
const emg = [], flex = [], imu = [];
for (const b of blocks) {
  emg.push(...b.channels.emg.values);
  flex.push(...b.channels.flex.values);
  const v = b.channels.imu.values;
  for (let i = 0; i < v.length; i += 9) imu.push(v.slice(i, i + 9));
}
const repWhole = { start_ms: candidate.start_ms, end_ms: candidate.end_ms, rep_id: candidate.candidate_id, set_id: stream.set_id, session_id: stream.session_id };
const feats = wholeSessionFeatures({ emg, flex }, repWhole);
const a10 = loadModel(path.join(E, inp.a10_model));
const cl = classifyWholeSession(a10, { emg, flex }, repWhole);
const wholeProj = { status: feats.status, values: feats.values, names: feats.names, units: feats.units, n_windows: feats.n_windows, window_start_ms: feats.window_start_ms, feature_version: feats.feature_spec?.feature_version ?? a10.manifest?.feature_spec?.feature_version ?? null };
addDeep("whole_session.features", wholeProj, ref.whole_session);
const probDict = Object.fromEntries(cl.classOrder.map((k, i) => [k, cl.probabilities[i]]));
const clsProj = { status: cl.status, reason: cl.reason, predicted_class: cl.predictedClass, probabilities: probDict, class_order: cl.classOrder, confidence: cl.confidence, feature_version: cl.feature_version, model_id: cl.model_id, model_version: cl.model_version };
addDeep("classification", clsProj, ref.classification);
add("classification.available", cl.status === "available" && cl.predictedClass === "lateral_raise", null, { predicted: cl.predictedClass });
add("classification.top_gap", isClose(cl.topGap, cl.confidence - Math.max(...cl.probabilities.filter((p) => p !== cl.confidence)), TOL), null);

// ---- stage 3: A09 event + revision 2 ----
const ledger = new RepetitionLedger({ session_id: inp.a09_ledger.session_id, set_id: inp.a09_ledger.set_id });
const mainCand = { ...candidate, side: "right", kind: "activity" };
const r1 = ledger.ingestCandidates({ main: [mainCand] });
const ev1 = r1.events[0];
const r2 = ledger.ingestCandidates({ main: [inp.rev2] });
const ev2 = r2.events[0];
const evProj = (e) => Object.fromEntries(["id", "revision", "session_id", "set_id", "ordinal", "start_ms", "end_ms", "side", "status", "countable", "count_class", "candidate_ids"].map((k) => [k, e[k]]));
addDeep("a09.rev1", evProj(ev1), ref.a09.rev1);
addDeep("a09.rev2", evProj(ev2), ref.a09.rev2);
addDeep("a09.rev2.counts", { completed_roundtrip: r2.counts.completed_roundtrip, event_units: r2.counts.event_units }, ref.a09.counts);
add("a09.rev2.history_revisions", JSON.stringify(ledger.historyEvents().map((e) => e.revision)) === "[1,2]", null,
  { history_revisions: ledger.historyEvents().map((e) => e.revision) });

// ---- stage 4: A11 historical phase on the revised event + same signals ----
const repA11 = { id: ev2.id, session_id: ev2.session_id, set_id: ev2.set_id, revision: ev2.revision, start_ms: ev2.start_ms, end_ms: ev2.end_ms, source_ids: ev2.source_ids };
const turn = turnCandidates(repA11, { imu, flex });
const resolution = resolvePhases(repA11, turn, null, null);
addDeep("a11.turn_candidates", turn, ref.a11.turn_candidates);
addDeep("a11.resolution", resolution, ref.a11.resolution);
add("a11.selected", turn.preferred === "axis_plus_flex" && resolution.turn_time_ms === 5520, null,
  { preferred: turn.preferred, turn_time_ms: resolution.turn_time_ms });

// ---- stage 5: A16 feedback from the same event, then prompt ledger/audio ----
const feedbackDecision = decideFeedback(inp.feedback_rep, [inp.feedback_evidence], []);
addDeep("a16.feedback_decision", feedbackDecision, ref.feedback.decision);
const promptLedger = new PromptLedger({ sessionId: stream.session_id });
const pd = promptLedger.decideFeedback(inp.feedback_rep, inputsEvidence());
function inputsEvidence() { return [inp.feedback_evidence]; }
const audio = new AudioPromptScheduler();
const spoke1 = audio.speak(pd);
const spoke2 = audio.speak(pd);
add("prompt.issued_once", pd.status === "issued" && promptLedger.feedbackLog().length === 1 && promptLedger.feedbackLog()[0].feedback.id === feedbackDecision.feedback.id, null,
  { status: pd.status, log_len: promptLedger.feedbackLog().length, feedback_id: pd.feedback?.id });
add("prompt.audio_speak_once", spoke1.spoken === true && spoke2.spoken === false && spoke2.reason === "already_spoken", null,
  { first: spoke1, second: spoke2, spoken_ids: audio.spokenIds() });

const stages = {
  decode: { n_lines: stream.lines.length, n_decoded: blocks.length, n_emg: nEmg, n_imu: nImu, n_flex: nFlex },
  candidate: candidate,
  whole_session: wholeProj,
  classification: clsProj,
  a09: { rev1: evProj(ev1), rev2: evProj(ev2), counts: { completed_roundtrip: r2.counts.completed_roundtrip, event_units: r2.counts.event_units }, history_revisions: ledger.historyEvents().map((e) => e.revision) },
  a11: { turn_candidates: turn, resolution },
  feedback: { decision: feedbackDecision, prompt_status: pd.status, prompt_feedback_id: pd.feedback?.id, prompt_log_len: promptLedger.feedbackLog().length },
  audio: { log: audio.audioLog(), spoken_ids: audio.spokenIds() },
};
const failed = checks.filter((c) => !c.ok);
const out = {
  schema_version: "a17.round3.single_chain_parity.v1",
  delivery_version: "A17-B7-ROUND3-R1",
  node_version: process.version,
  source_stream: { path: inp.stream_path, sha256: stream.sha256, n_lines: stream.lines.length },
  chain: ["decode", "ShadowSession/candidate", "wholeSessionFeatures", "classifyWholeSession", "RepetitionLedger rev1→rev2", "turnCandidates/resolvePhases", "decideFeedback", "PromptLedger", "AudioPromptScheduler"],
  comparison_mode: "single fixed-vector chain; stage projections (plus A11 full to_dict deep-equal); numeric tolerance 1e-9",
  checks,
  summary: { total_checks: checks.length, passed: checks.length - failed.length, failed: failed.length, ok: failed.length === 0, first_divergence: firstOverall },
  stages,
};
fs.writeFileSync(path.join(OUT, "chain_parity_round3_result.json"), JSON.stringify(out, null, 2) + "\n");
console.log(JSON.stringify({ summary: out.summary, candidate: candidate.candidate_id, predicted: cl.predictedClass,
  turn_time: resolution.turn_time_ms, feedback: feedbackDecision.status, selected: feedbackDecision.selected }, null, 2));
process.exitCode = failed.length === 0 ? 0 : 1;
