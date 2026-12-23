#!/usr/bin/env node
// A17 7C · prompt suppression / history / audio-dedupe parity on fixed A16 cases.
// Consumes the Python A16 reference (decide_feedback + CoachingLedger) and runs
// the independent JS PromptLedger.  No takeover is exercised here.

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  decideFeedback,
  PromptLedger,
  AudioPromptScheduler,
  A16_PROMPT_CONFIG,
} from "../src/index.mjs";
import { isClose } from "../src/compare.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const REF_REL = "experiments/A17/7c/python_reference_7c.v1.json";
const EVIDENCE_DIR = process.env.A17_EVIDENCE_DIR
  ? path.resolve(E, process.env.A17_EVIDENCE_DIR)
  : path.join(E, "experiments/A17/7c");
fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
const OUT_ABS = path.join(EVIDENCE_DIR, "node_7c_prompt_result.json");
const PARITY_ABS = path.join(EVIDENCE_DIR, "parity_7c_result.json");
const OUT_REL = path.relative(E, OUT_ABS);
const PARITY_REL = path.relative(E, PARITY_ABS);
const ref = JSON.parse(fs.readFileSync(path.join(E, REF_REL), "utf8"));
const tol = { rtol: 1e-9, atol: 1e-12 };

function deepDiff(a, e, p, firstRef) {
  if (firstRef.value !== null) return;
  if (typeof e === "number" && typeof a === "number") {
    if (!isClose(a, e, tol)) firstRef.value = { path: p, expected: e, actual: a };
    return;
  }
  if (Array.isArray(e) || Array.isArray(a)) {
    if (!Array.isArray(a) || !Array.isArray(e) || a.length !== e.length) {
      firstRef.value = { path: `${p}.length`, expected: e?.length, actual: a?.length };
      return;
    }
    for (let i = 0; i < e.length; i += 1) deepDiff(a[i], e[i], `${p}[${i}]`, firstRef);
    return;
  }
  if (e !== null && typeof e === "object") {
    if (a === null || typeof a !== "object") {
      firstRef.value = { path: p, expected: e, actual: a };
      return;
    }
    for (const k of Object.keys(e)) if (!(k in a)) firstRef.value = { path: `${p}.${k}`, expected: "present", actual: "missing" };
    if (firstRef.value !== null) return;
    for (const k of Object.keys(e)) deepDiff(a[k], e[k], `${p}.${k}`, firstRef);
    for (const k of Object.keys(a)) if (!(k in e)) firstRef.value = { path: `${p}.${k}`, expected: "absent", actual: a[k] };
    return;
  }
  if (!Object.is(a, e)) firstRef.value = { path: p, expected: e, actual: a };
}

const checks = [];
let globalFirst = null;
function addCheck(id, ok, first = null, meta = {}) {
  checks.push({ id, kind: meta.kind || "deep", ok, first_divergence: ok ? null : first, ...meta });
  if (!ok && globalFirst === null) globalFirst = { check_id: id, ...(first || { path: id }) };
}

// 1. Per-case full decision deep equality
const jsDecisions = {};
const caseById = {};
for (const c of ref.cases) {
  caseById[c.id] = c;
  const got = decideFeedback(c.rep, c.evidence, c.history);
  jsDecisions[c.id] = got;
  const first = { value: null };
  deepDiff(got, c.expected, `decision.${c.id}`, first);
  addCheck(`decision.${c.id}`, first.value === null, first.value, { kind: "deep" });
}

// 2. PromptLedger stateful flow (same sequence as the Python CoachingLedger flow)
const flowInputs = [
  ["flow_1_issue", "priority_select_rom"],
  ["flow_2_duplicate", "priority_select_rom"],
  ["flow_3_suppressed", "suppressed_cooldown_only_rom"],
  ["flow_4_fallback", "cooldown_fallback_to_lowering_fast"],
  ["flow_5_after", "after_cooldown_issued_rom"],
];
const ledger = new PromptLedger({ sessionId: "s17" });
const jsFlow = [];
for (const [fid, cid] of flowInputs) {
  const c = caseById[cid];
  const d = ledger.decideFeedback(c.rep, c.evidence);
  jsFlow.push({
    id: fid, status: d.status, reason: d.reason, selected: d.selected, duplicate: !!d.duplicate,
    feedback_id: d.feedback ? d.feedback.id : null,
    decision_log_len: ledger.decisionLog().length,
    feedback_log_len: ledger.feedbackLog().length,
  });
}
{
  const first = { value: null };
  deepDiff(jsFlow, ref.ledger_flow, "ledger_flow", first);
  addCheck("ledger_flow", first.value === null, first.value, { kind: "deep" });
}
const beforeSwitch = {
  decision_log_len: ledger.decisionLog().length,
  feedback_log_len: ledger.feedbackLog().length,
  feedback_ids: ledger.feedbackLog().map((d) => d.feedback.id),
};
ledger.startSession("s18");
const afterSwitch = {
  decision_log_len: ledger.decisionLog().length,
  feedback_log_len: ledger.feedbackLog().length,
  feedback_ids: ledger.feedbackLog().map((d) => d.feedback.id),
};
{
  const first = { value: null };
  deepDiff(beforeSwitch, ref.ledger_before_switch, "ledger_before_switch", first);
  if (first.value === null) deepDiff(afterSwitch, ref.ledger_after_switch, "ledger_after_switch", first);
  addCheck("history_archive_survives_session_switch", first.value === null, first.value, { kind: "deep" });
}
{
  const d = ledger.feedbackLog();
  if (d.length) d[0].feedback.message = "MUTATED";
  const unchanged = ledger.feedbackLog()[0].feedback.message === ref.ledger_readonly_message_after_mutate;
  addCheck("history_read_is_deep_copy", unchanged, { path: "feedback_log[0].feedback.message" });
}
{
  const oldS17 = ledger.readHistory({ sessionId: "s17" });
  addCheck("read_history_old_session_after_switch", oldS17.length === ref.ledger_before_switch.decision_log_len, {
    path: "readHistory(s17).length", expected: ref.ledger_before_switch.decision_log_len, actual: oldS17.length,
  });
}

// 3. Audio speech dedupe (JS-only rule, no Python oracle)
const audio = new AudioPromptScheduler();
const dIssue = jsDecisions.priority_select_rom;
const dFallback = jsDecisions.cooldown_fallback_to_lowering_fast;
const a1 = audio.speak(dIssue);
const a2 = audio.speak(dIssue);
const a3 = audio.speak(dFallback);
const a4 = audio.speak(jsDecisions.suppressed_cooldown_only_rom);
const audioChecks = [
  ["audio_first_issue_spoken", a1.spoken === true],
  ["audio_duplicate_same_feedback_suppressed", a2.spoken === false && a2.reason === "already_spoken"],
  ["audio_different_feedback_key_spoken", a3.spoken === true],
  ["audio_non_issued_decision_not_spoken", a4.spoken === false],
  ["audio_spoken_ids_unique", new Set(audio.spokenIds()).size === audio.spokenIds().length && audio.spokenIds().length === 2],
];
for (const [id, ok] of audioChecks) addCheck(id, ok, ok ? null : { path: id });

const failed = checks.filter((c) => !c.ok);
const summary = {
  total_checks: checks.length,
  passed: checks.length - failed.length,
  failed: failed.length,
  ok: failed.length === 0,
  first_divergence: globalFirst,
};
const nodeOut = {
  schema_version: "a17.7c.node_prompt_result.v1",
  delivery_version: "A17-B7C-R1",
  node_version: process.version,
  config_version: A16_PROMPT_CONFIG.config_version,
  decisions: jsDecisions,
  ledger_flow: jsFlow,
  ledger_before_switch: beforeSwitch,
  ledger_after_switch: afterSwitch,
  audio_log: audio.audioLog(),
  audio_spoken_ids: audio.spokenIds(),
};
fs.writeFileSync(OUT_ABS, JSON.stringify(nodeOut, null, 2) + "\n");
const parity = {
  schema_version: "a17.7c.prompt_parity.v1",
  delivery_version: "A17-B7C-R1",
  node_version: process.version,
  source_reference: REF_REL,
  tolerance: tol,
  checks,
  summary,
  scope_note: "prompt suppression / history / audio dedupe only; no takeover is enabled by this parity run",
};
fs.writeFileSync(PARITY_ABS, JSON.stringify(parity, null, 2) + "\n");
console.log(JSON.stringify({
  out: PARITY_REL, node_version: process.version,
  total_checks: summary.total_checks, passed: summary.passed, failed: summary.failed, ok: summary.ok,
  first_divergence: summary.first_divergence,
  n_decisions: Object.keys(jsDecisions).length, ledger_flow: jsFlow.length,
}, null, 2));
process.exitCode = summary.ok ? 0 : 1;
