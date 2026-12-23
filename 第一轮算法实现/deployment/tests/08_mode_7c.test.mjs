// A17 7C · closed / read-only shadow / explicit takeover / rollback state machine.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { RuntimeModeController, A17_MODES, RuntimeModeError } from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

function codeOf(fn) {
  try {
    fn();
    return null;
  } catch (err) {
    return err.code || null;
  }
}

function fixtureOutlets() {
  const calls = { repetition: 0, feedback: 0, readOldSession: 0, legacyWrites: 0 };
  const old = {
    session_id: "old-session",
    feedback: [{ id: "old-fb-1", message: "旧提示" }],
    repetitions: [{ id: "old-rep-1", start_ms: 0, end_ms: 1000 }],
  };
  return {
    calls,
    outlets: {
      emitRepetition() { calls.repetition += 1; },
      emitFeedback() { calls.feedback += 1; },
      readOldSession(sid) {
        calls.readOldSession += 1;
        return sid === old.session_id ? JSON.parse(JSON.stringify(old)) : null;
      },
    },
  };
}

test("production controller: closed default, qualifiedPaths empty, takeover fails closed", () => {
  const c = new RuntimeModeController();
  assert.equal(c.mode, A17_MODES.CLOSED);
  assert.deepEqual(c.status().qualified_paths, []);
  assert.throws(
    () => c.requestTakeover({ path: "a17:candidate-shadow", explicit: true }),
    (e) => e instanceof RuntimeModeError && e.code === "A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH",
  );
  assert.equal(c.mode, A17_MODES.CLOSED);
  assert.throws(
    () => new RuntimeModeController({ qualifiedPaths: ["fixture:test-only-qualified"] }),
    (e) => e.code === "A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN",
  );
  const r = c.emitRepetition({ id: "x" });
  assert.equal(r.emitted, false);
  assert.equal(codeOf(() => c.readOldSession("old")), "A17_OLD_SESSION_READER_MISSING");
});

test("shadow mode uses no outlets; takeover requires explicit=true + testOnly qualification + outlets", () => {
  const { calls, outlets } = fixtureOutlets();
  const c = new RuntimeModeController({ qualifiedPaths: ["fixture:test-only-qualified"], testOnly: true });
  c.enableShadow({ shadowSession: {} });
  assert.equal(c.mode, A17_MODES.SHADOW);
  assert.equal(c.emitRepetition({ id: "s" }).emitted, false);
  assert.equal(c.emitFeedback({ id: "s" }).emitted, false);
  assert.equal(calls.repetition, 0);
  assert.equal(calls.feedback, 0);

  assert.equal(
    codeOf(() => c.requestTakeover({ path: "fixture:test-only-qualified", explicit: false })),
    "A17_TAKEOVER_NOT_EXPLICIT",
  );
  assert.equal(c.mode, A17_MODES.SHADOW);
  assert.equal(
    codeOf(() => c.requestTakeover({ path: "fixture:test-only-qualified", explicit: true })),
    "A17_TAKEOVER_BLOCKED_OUTLET_MISSING",
  );
  assert.equal(c.mode, A17_MODES.SHADOW);
  assert.equal(
    codeOf(() => c.requestTakeover({ path: "not-qualified", explicit: true, outlets })),
    "A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH",
  );
  assert.equal(c.mode, A17_MODES.SHADOW);
});

test("testOnly explicit takeover: only A09/A16 equivalent outlets, old session readable; rollback restores shadow", () => {
  const { calls, outlets } = fixtureOutlets();
  const c = new RuntimeModeController({ qualifiedPaths: ["fixture:test-only-qualified"], testOnly: true });
  c.enableShadow({ shadowSession: {} });
  c.requestTakeover({ path: "fixture:test-only-qualified", explicit: true, outlets });
  assert.equal(c.mode, A17_MODES.TAKEOVER);
  assert.equal(c.status().previous_mode, A17_MODES.SHADOW);

  const r1 = c.emitRepetition({ id: "new-rep-1" });
  const r2 = c.emitFeedback({ id: "new-fb-1" });
  assert.equal(r1.emitted, true);
  assert.equal(r1.outlet, "a09_equivalent");
  assert.equal(r2.emitted, true);
  assert.equal(r2.outlet, "a16_equivalent");
  assert.equal(calls.repetition, 1);
  assert.equal(calls.feedback, 1);
  assert.equal(calls.legacyWrites, 0);

  const old = c.readOldSession("old-session");
  assert.equal(old.feedback[0].id, "old-fb-1");
  old.feedback[0].message = "MUTATED";
  assert.equal(c.readOldSession("old-session").feedback[0].message, "旧提示");

  assert.equal(codeOf(() => c.enableShadow()), "A17_MODE_TRANSITION_INVALID");
  const rb = c.rollback("user_cancel");
  assert.equal(rb.mode, A17_MODES.SHADOW);
  assert.equal(c.mode, A17_MODES.SHADOW);
  const before = calls.repetition;
  assert.equal(c.emitRepetition({ id: "after" }).emitted, false);
  assert.equal(calls.repetition, before);
  assert.ok(c.readOldSession("old-session") !== null);
  assert.equal(c.rollback("close").mode, A17_MODES.CLOSED);
  assert.equal(codeOf(() => c.rollback("again")), "A17_ROLLBACK_NOT_ACTIVE");
});

test("after rollback a new takeover again requires explicit=true", () => {
  const { outlets } = fixtureOutlets();
  const c = new RuntimeModeController({ qualifiedPaths: ["fixture:test-only-qualified"], testOnly: true });
  c.enableShadow({});
  c.requestTakeover({ path: "fixture:test-only-qualified", explicit: true, outlets });
  c.rollback("x");
  assert.equal(c.mode, A17_MODES.SHADOW);
  assert.equal(
    codeOf(() => c.requestTakeover({ path: "fixture:test-only-qualified", explicit: false })),
    "A17_TAKEOVER_NOT_EXPLICIT",
  );
  c.requestTakeover({ path: "fixture:test-only-qualified", explicit: true });
  assert.equal(c.mode, A17_MODES.TAKEOVER);
});

test("7C CLIs: prompt parity 23/23 and mode-controller 30/30 results are consistent", () => {
  const scratch = path.join(E, "experiments/A17/repair1/test_scratch/node_08_7c");
  fs.mkdirSync(scratch, { recursive: true });
  const env = { ...process.env, A17_EVIDENCE_DIR: path.relative(E, scratch) };
  const p = spawnSync(process.execPath, ["deployment/cli/run_7c_parity.mjs"], { cwd: E, encoding: "utf8", timeout: 120000, env });
  assert.equal(p.status, 0, p.stderr);
  const parity = JSON.parse(fs.readFileSync(path.join(scratch, "parity_7c_result.json"), "utf8"));
  assert.equal(parity.summary.ok, true);
  assert.equal(parity.summary.total_checks, 23);
  assert.equal(parity.summary.passed, 23);
  assert.equal(parity.summary.failed, 0);
  assert.equal(parity.summary.first_divergence, null);

  const q = spawnSync(process.execPath, ["deployment/cli/run_7c_mode_check.mjs"], { cwd: E, encoding: "utf8", timeout: 120000, env });
  assert.equal(q.status, 0, q.stderr);
  const mode = JSON.parse(fs.readFileSync(path.join(scratch, "mode_controller_7c_result.json"), "utf8"));
  assert.equal(mode.summary.ok, true);
  assert.equal(mode.summary.total_checks, 30);
  assert.deepEqual(mode.production_qualified_paths, []);
  assert.equal(mode.testOnlyHarness, true);
  assert.equal(mode.calls.legacyWrites, 0);
});
