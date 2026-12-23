#!/usr/bin/env node
// A18 independent 7C prompt-runtime probe: production fail-closed + testOnly takeover/rollback.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { RuntimeModeController } from "../../../deployment/src/index.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
function errOf(fn) { try { fn(); return { threw: false }; } catch (e) { return { threw: true, name: e.name, code: e.code ?? null }; } }

const calls = { repetition: 0, feedback: 0, readOldSession: 0, legacyWrites: 0 };
const outlets = {
  emitRepetition: () => { calls.repetition += 1; },
  emitFeedback: () => { calls.feedback += 1; },
  readOldSession: (id) => { calls.readOldSession += 1; return { id, readable: true, source: "mock-old-session" }; },
  legacyWrite: () => { calls.legacyWrites += 1; },
};

const prod = new RuntimeModeController();
const prodReq = errOf(() => prod.requestTakeover({ path: "a17:candidate", explicit: true, outlets }));
const override = errOf(() => new RuntimeModeController({ qualifiedPaths: ["fixture:test-only-qualified"], testOnly: false }));

const c = new RuntimeModeController({ qualifiedPaths: ["fixture:test-only-qualified"], testOnly: true });
c.enableShadow({ shadowSession: null });
const shadowMode = c.mode;
const nonExplicit = errOf(() => c.requestTakeover({ path: "fixture:test-only-qualified", explicit: false, outlets }));
const modeAfterNonExplicit = c.mode;
const missingOutlets = errOf(() => c.requestTakeover({ path: "fixture:test-only-qualified", explicit: true }));
const modeAfterMissing = c.mode;
c.requestTakeover({ path: "fixture:test-only-qualified", explicit: true, outlets });
const takeoverMode = c.mode;
const beforeCalls = { ...calls };
const repResult = c.emitRepetition({ repetition: "probe" });
const feedResult = c.emitFeedback({ feedback: "probe" });
const oldRead = c.readOldSession("s-old");
const outletCallsBeforeRollback = c.status().outlet_calls;
const rollback = c.rollback("a18-probe");
const afterRollbackMode = c.mode;
const afterRollbackCalls = { ...calls };
const afterRollbackEmit = c.emitRepetition({ repetition: "after" });
const afterRollbackCalls2 = { ...calls };
const reNonExplicit = errOf(() => c.requestTakeover({ path: "fixture:test-only-qualified", explicit: false, outlets }));
const modeAfterReNonExplicit = c.mode;
c.requestTakeover({ path: "fixture:test-only-qualified", explicit: true, outlets });
const secondTakeoverMode = c.mode;
const enableWhileTakeover = errOf(() => c.enableShadow({ shadowSession: null }));
c.rollback("a18-probe-2");
const finalShadowMode = c.mode;
const secondRollback = c.rollback("a18-probe-3");
const finalMode = c.mode;
const closedRollback = errOf(() => c.rollback("again"));

const out = {
  schema_version: "a18.batch7_7c.independent_probe.v1",
  node_version: process.version,
  production: { default_mode: prod.mode, qualified_paths: prod.status().qualified_paths,
                request_blocked_code: prodReq.code, mode_after: prod.mode },
  override_forbidden_code: override.code,
  testonly: {
    shadow_mode_after_enable: shadowMode,
    non_explicit_code: nonExplicit.code, mode_after_non_explicit: modeAfterNonExplicit,
    missing_outlets_code: missingOutlets.code, mode_after_missing_outlets: modeAfterMissing,
    takeover_mode: takeoverMode,
    calls_before_takeover_emit: beforeCalls,
    emit_repetition: repResult, emit_feedback: feedResult,
    read_old_session: oldRead,
    outlet_calls_before_rollback: outletCallsBeforeRollback,
    rollback: { mode_after: rollback.mode, rolled_back_from: rollback.rolled_back_from, reason: rollback.reason },
    calls_after_rollback: afterRollbackCalls,
    emit_after_rollback: afterRollbackEmit, calls_after_rollback_emit: afterRollbackCalls2,
    re_takeover_non_explicit_code: reNonExplicit.code, mode_after_re_non_explicit: modeAfterReNonExplicit,
    second_takeover_mode: secondTakeoverMode, enable_shadow_in_takeover_code: enableWhileTakeover.code,
    mode_after_second_rollback: finalShadowMode, final_rollback_mode: secondRollback.mode,
    final_mode: finalMode, rollback_when_closed_code: closedRollback.code,
  },
  calls,
};
fs.writeFileSync(path.join(HERE, "independent_7c_probe.json"), JSON.stringify(out, null, 2) + "\n");
console.log(JSON.stringify(out, null, 2));
