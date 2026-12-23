#!/usr/bin/env node
// A17 7C · read-only shadow -> explicit takeover -> rollback state-machine check.
// Production qualifiedPaths is EMPTY (no A09/A16 JS end-to-end path).
// The only successful takeover below uses a testOnly harness path/outlets;
// it is NOT a production qualification and cannot enable any real takeover.

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { RuntimeModeController, A17_MODES } from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const EVIDENCE_DIR = process.env.A17_EVIDENCE_DIR
  ? path.resolve(E, process.env.A17_EVIDENCE_DIR)
  : path.join(E, "experiments/A17/7c");
fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
const OUT_ABS = path.join(EVIDENCE_DIR, "mode_controller_7c_result.json");
const OUT_REL = path.relative(E, OUT_ABS);

const checks = [];
function addCheck(id, ok, detail = null) {
  checks.push({ id, ok: !!ok, detail });
}

function codeOf(fn) {
  try {
    fn();
    return null;
  } catch (err) {
    return { name: err.name, code: err.code || null, message: err.message };
  }
}

// ---- production controller: closed default, no qualification -> takeover blocked ----
const prod = new RuntimeModeController();
addCheck("production_default_mode_is_closed", prod.mode === A17_MODES.CLOSED);
addCheck("production_qualified_paths_empty", prod.status().qualified_paths.length === 0);
{
  const e = codeOf(() => prod.requestTakeover({ path: "a17:candidate-only", explicit: true }));
  addCheck("production_takeover_blocked_no_qualified_path", e && e.code === "A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH", e);
  addCheck("production_mode_unchanged_after_block", prod.mode === A17_MODES.CLOSED);
}
{
  const e = codeOf(() => new RuntimeModeController({ qualifiedPaths: ["fixture:test-only-qualified"] }));
  addCheck("qualification_override_without_testOnly_forbidden", e && e.code === "A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN", e);
}
{
  const r = prod.emitRepetition({ id: "x" });
  addCheck("closed_emit_repetition_is_noop", r.emitted === false && r.reason === "not_in_takeover");
  const e = codeOf(() => prod.readOldSession("old"));
  addCheck("closed_without_reader_throws", e && e.code === "A17_OLD_SESSION_READER_MISSING", e);
}

// ---- testOnly harness fixtures ----
const oldSession = {
  session_id: "old-session", feedback: [{ id: "old-fb-1", message: "旧提示" }],
  repetitions: [{ id: "old-rep-1", start_ms: 0, end_ms: 1000 }],
};
const calls = { repetition: 0, feedback: 0, readOldSession: 0, legacyWrites: 0 };
const outlets = {
  emitRepetition(ev) { calls.repetition += 1; },
  emitFeedback(fb) { calls.feedback += 1; },
  readOldSession(sid) {
    calls.readOldSession += 1;
    if (sid !== oldSession.session_id) return null;
    return JSON.parse(JSON.stringify(oldSession));
  },
};

const ctl = new RuntimeModeController({
  qualifiedPaths: ["fixture:test-only-qualified"],
  testOnly: true,
});
ctl.enableShadow({ shadowSession: { stats: { ledgerWrites: 0, countWrites: 0, promptWrites: 0, audioCalls: 0 } } });
addCheck("shadow_entered_from_closed", ctl.mode === A17_MODES.SHADOW);
{
  const r = ctl.emitRepetition({ id: "shadow-rep" });
  addCheck("shadow_emit_repetition_noop", r.emitted === false && calls.repetition === 0);
  const r2 = ctl.emitFeedback({ id: "shadow-fb" });
  addCheck("shadow_emit_feedback_noop", r2.emitted === false && calls.feedback === 0);
}
{
  const e = codeOf(() => ctl.requestTakeover({ path: "fixture:test-only-qualified", explicit: false }));
  addCheck("takeover_needs_explicit_true", e && e.code === "A17_TAKEOVER_NOT_EXPLICIT", e);
  addCheck("mode_shadow_after_non_explicit_attempt", ctl.mode === A17_MODES.SHADOW);
}
{
  const e = codeOf(() => ctl.requestTakeover({ path: "fixture:test-only-qualified", explicit: true }));
  addCheck("takeover_needs_outlet_functions", e && e.code === "A17_TAKEOVER_BLOCKED_OUTLET_MISSING", e);
  addCheck("mode_shadow_after_missing_outlet_attempt", ctl.mode === A17_MODES.SHADOW);
}
{
  const e = codeOf(() => ctl.requestTakeover({ path: "not-qualified", explicit: true, outlets }));
  addCheck("unqualified_path_blocked", e && e.code === "A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH", e);
}
{
  // THE testOnly takeover — not production qualification.
  ctl.requestTakeover({ path: "fixture:test-only-qualified", explicit: true, outlets });
  addCheck("testOnly_explicit_takeover_entered", ctl.mode === A17_MODES.TAKEOVER);
  addCheck("takeover_prev_mode_is_shadow", ctl.status().previous_mode === A17_MODES.SHADOW);
  const e = codeOf(() => ctl.enableShadow());
  addCheck("enableShadow_in_takeover_rejected", e && e.code === "A17_MODE_TRANSITION_INVALID", e);
  const r1 = ctl.emitRepetition({ id: "new-rep-1" });
  const r2 = ctl.emitFeedback({ id: "new-fb-1" });
  addCheck("takeover_emit_uses_only_a09_equiv_outlet", r1.emitted === true && calls.repetition === 1 && r1.outlet === "a09_equivalent");
  addCheck("takeover_emit_uses_only_a16_equiv_outlet", r2.emitted === true && calls.feedback === 1 && r2.outlet === "a16_equivalent");
  addCheck("legacy_writer_not_called_during_takeover", calls.legacyWrites === 0);
  const old = ctl.readOldSession("old-session");
  addCheck("old_session_still_readable_during_takeover", old !== null && old.feedback[0].id === "old-fb-1" && calls.readOldSession === 1);
  old.feedback[0].message = "MUTATED";
  const again = ctl.readOldSession("old-session");
  addCheck("old_session_read_is_a_copy_not_a_write", again.feedback[0].message === "旧提示");
}
{
  const r = ctl.rollback("user_cancel");
  addCheck("rollback_returns_to_previous_shadow", r.mode === A17_MODES.SHADOW && ctl.mode === A17_MODES.SHADOW);
  const before = calls.repetition;
  const e2 = ctl.emitRepetition({ id: "after-rollback-should-not-emit" });
  addCheck("after_rollback_outlets_not_called", e2.emitted === false && calls.repetition === before);
  const old = ctl.readOldSession("old-session");
  addCheck("old_session_readable_after_rollback", old !== null && old.repetitions[0].id === "old-rep-1");
  const r2 = ctl.rollback("close");
  addCheck("rollback_from_shadow_closes", r2.mode === A17_MODES.CLOSED && r2.rolled_back_from === A17_MODES.SHADOW);
  const e3 = codeOf(() => ctl.rollback("again"));
  addCheck("rollback_when_closed_throws", e3 && e3.code === "A17_ROLLBACK_NOT_ACTIVE", e3);
}
{
  // re-enter shadow + takeover again requires explicit again
  ctl.enableShadow({ shadowSession: null });
  const e = codeOf(() => ctl.requestTakeover({ path: "fixture:test-only-qualified", explicit: false }));
  addCheck("re_takeover_still_requires_explicit", e && e.code === "A17_TAKEOVER_NOT_EXPLICIT" && ctl.mode === A17_MODES.SHADOW, e);
  ctl.requestTakeover({ path: "fixture:test-only-qualified", explicit: true });
  addCheck("re_takeover_with_explicit_ok", ctl.mode === A17_MODES.TAKEOVER);
  ctl.rollback("end_test");
}

const failed = checks.filter((c) => !c.ok);
const out = {
  schema_version: "a17.7c.mode_controller_result.v1",
  delivery_version: "A17-B7C-R1",
  node_version: process.version,
  testOnlyHarness: true,
  production_qualified_paths: [],
  note: "The only successful takeover uses the testOnly fixture path and mock outlets. It is NOT a production qualification; production requestTakeover always fails closed because no end-to-end JS A09/A16 path exists.",
  summary: { total_checks: checks.length, passed: checks.length - failed.length, failed: failed.length, ok: failed.length === 0 },
  checks,
  calls,
  first_failure: failed[0] || null,
};
fs.writeFileSync(OUT_ABS, JSON.stringify(out, null, 2) + "\n");
console.log(JSON.stringify({ out: OUT_REL, summary: out.summary, first_failure: out.first_failure }, null, 2));
process.exitCode = failed.length === 0 ? 0 : 1;
