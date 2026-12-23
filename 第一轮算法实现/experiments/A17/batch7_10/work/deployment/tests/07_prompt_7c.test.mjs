// A17 7C · prompt suppression / dedupe / cooldown / history / audio dedupe parity.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { isDeepStrictEqual } from "node:util";

import {
  decideFeedback,
  PromptLedger,
  AudioPromptScheduler,
  A16_PROMPT_CONFIG,
} from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const ref = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7c/python_reference_7c.v1.json"), "utf8"));
const caseById = Object.fromEntries(ref.cases.map((c) => [c.id, c]));

test("7C prompt parity: all 14 fixed A16 decisions deep-equal the Python reference", () => {
  assert.equal(A16_PROMPT_CONFIG.config_version, "A16-CFG-B7FIX-R1");
  for (const c of ref.cases) {
    const got = decideFeedback(c.rep, c.evidence, c.history);
    assert.deepEqual(got, c.expected, c.id);
  }
});

test("prompt suppression: priority selects rom_short, lower eligible gets lower_priority_than_selected", () => {
  const d = decideFeedback(caseById.priority_select_rom.rep, caseById.priority_select_rom.evidence, []);
  assert.equal(d.status, "issued");
  assert.equal(d.selected, "rom_short");
  assert.deepEqual(d.selected_evidence_ids, ["ev-rom-1"]);
  assert.equal(d.feedback.id, "a16fb-8fc2b348bad8a07f7823");
  const lowering = d.candidates.find((c) => c.code === "lowering_fast");
  assert.equal(lowering.eligible, true);
  assert.equal(lowering.suppression_reason, "lower_priority_than_selected");
  const rom = d.candidates.find((c) => c.code === "rom_short");
  assert.equal(rom.selected, true);
});

test("prompt suppression: duplicate dedupe_key and duplicate message_id do not add prompts", () => {
  const dup = caseById.duplicate_dedupe_key;
  const d = decideFeedback(dup.rep, dup.evidence, dup.history);
  assert.equal(d.status, "duplicate");
  assert.equal(d.reason, "duplicate_dedupe_key");
  assert.equal(d.duplicate, true);
  assert.equal(d.selected, "rom_short");
  assert.equal(d.feedback.id, "a16fb-8fc2b348bad8a07f7823");

  const md = caseById.duplicate_message_id;
  const m = decideFeedback(md.rep, md.evidence, md.history);
  assert.equal(m.status, "duplicate");
  assert.equal(m.reason, "duplicate_message_id");
  assert.equal(m.duplicate, true);
});

test("prompt suppression: cooldown only -> suppressed_cooldown; cooldown fallback to next candidate; expiry issues again", () => {
  const sup = decideFeedback(
    caseById.suppressed_cooldown_only_rom.rep,
    caseById.suppressed_cooldown_only_rom.evidence,
    caseById.suppressed_cooldown_only_rom.history,
  );
  assert.equal(sup.status, "suppressed_cooldown");
  assert.equal(sup.reason, "cooldown_active");
  assert.equal(sup.feedback, null);
  const rom = sup.candidates.find((c) => c.code === "rom_short");
  assert.equal(rom.suppression_reason, "cooldown_active");
  assert.equal(rom.cooldown_detail.rule, "cooldown_ms");
  assert.equal(rom.cooldown_detail.elapsed_ms, 5000);
  assert.equal(rom.cooldown_detail.window_ms, 8000);

  const fb = decideFeedback(
    caseById.cooldown_fallback_to_lowering_fast.rep,
    caseById.cooldown_fallback_to_lowering_fast.evidence,
    caseById.cooldown_fallback_to_lowering_fast.history,
  );
  assert.equal(fb.status, "issued");
  assert.equal(fb.selected, "lowering_fast");
  assert.equal(fb.candidates.find((c) => c.code === "rom_short").suppression_reason, "cooldown_active");
  assert.equal(fb.candidates.find((c) => c.code === "lowering_fast").selected, true);

  const after = decideFeedback(caseById.after_cooldown_issued_rom.rep, caseById.after_cooldown_issued_rom.evidence, caseById.after_cooldown_issued_rom.history);
  assert.equal(after.status, "issued");
  assert.equal(after.selected, "rom_short");
});

test("prompt suppression: suspected merge / pending confirmation / invalid rep freeze prompts", () => {
  const frozen = decideFeedback(caseById.frozen_suspected_merge.rep, caseById.frozen_suspected_merge.evidence, []);
  assert.equal(frozen.status, "frozen_suspected_merge");
  assert.equal(frozen.reason, "suspected_merge_frozen");
  assert.equal(frozen.feedback, null);
  assert.ok(frozen.candidates.filter((c) => c.eligible).every((c) => c.suppression_reason === "suspected_merge_frozen"));

  const pending = decideFeedback(caseById.pending_confirmation.rep, caseById.pending_confirmation.evidence, []);
  assert.equal(pending.status, "pending_confirmation");
  assert.equal(pending.reason, "pending_confirmation");
  assert.equal(pending.feedback, null);

  const invalid = decideFeedback(caseById.invalid_rep.rep, caseById.invalid_rep.evidence, []);
  assert.equal(invalid.status, "not_eligible");
  assert.equal(invalid.reason, "invalid_rep");
  assert.equal(invalid.feedback, null);
});

test("prompt: missing amplitude evidence cannot claim rom_short; quality below threshold is rejected", () => {
  const tempoOnly = decideFeedback(caseById.tempo_only_lowering_fast.rep, caseById.tempo_only_lowering_fast.evidence, []);
  assert.equal(tempoOnly.status, "issued");
  assert.equal(tempoOnly.selected, "lowering_fast");
  const noEv = decideFeedback(caseById.no_evidence_missing_amplitude.rep, [], []);
  assert.equal(noEv.status, "no_actionable_candidate");
  assert.equal(noEv.reason, "amplitude_evidence_missing");
  const lowQ = decideFeedback(caseById.quality_below_threshold.rep, caseById.quality_below_threshold.evidence, []);
  assert.equal(lowQ.status, "no_actionable_candidate");
  assert.equal(lowQ.candidates.find((c) => c.code === "rom_short").suppression_reason, "evidence_quality_below_threshold");
});

test("PromptLedger flow equals Python CoachingLedger: suppressed goes only to decision_log", () => {
  const ledger = new PromptLedger({ sessionId: "s17" });
  const order = [
    ["flow_1_issue", "priority_select_rom"],
    ["flow_2_duplicate", "priority_select_rom"],
    ["flow_3_suppressed", "suppressed_cooldown_only_rom"],
    ["flow_4_fallback", "cooldown_fallback_to_lowering_fast"],
    ["flow_5_after", "after_cooldown_issued_rom"],
  ];
  const flow = [];
  for (const [fid, cid] of order) {
    const c = caseById[cid];
    const d = ledger.decideFeedback(c.rep, c.evidence);
    flow.push({
      id: fid, status: d.status, reason: d.reason, selected: d.selected, duplicate: !!d.duplicate,
      feedback_id: d.feedback ? d.feedback.id : null,
      decision_log_len: ledger.decisionLog().length,
      feedback_log_len: ledger.feedbackLog().length,
    });
  }
  assert.deepEqual(flow, ref.ledger_flow);
  assert.equal(ledger.feedbackLog().length, 3);
  assert.equal(ledger.decisionLog().length, 4);
});

test("history read: archive survives session switch / reset, filtered reads, deep-copy read-only", () => {
  const ledger = new PromptLedger({ sessionId: "s17" });
  const c1 = caseById.priority_select_rom;
  ledger.decideFeedback(c1.rep, c1.evidence);
  const before = ledger.feedbackLog();
  ledger.startSession("s18");
  assert.deepEqual(ledger.feedbackLog(), before);
  ledger.resetStream("stream_lost");
  assert.deepEqual(ledger.feedbackLog(), before);
  const old = ledger.readHistory({ sessionId: "s17" });
  assert.equal(old.length, 1);
  assert.equal(ledger.readHistory({ sessionId: "s18" }).length, 0);
  old[0].feedback.message = "MUTATED";
  assert.equal(ledger.feedbackLog()[0].feedback.message, before[0].feedback.message);
  const snap = ledger.snapshot();
  assert.equal(snap.feedback_log_len, 1);
  assert.equal(snap.feedback_ids[0], "a16fb-8fc2b348bad8a07f7823");
});

test("audio dedupe: one feedback id speaks once; new feedback key speaks; non-issued never speaks", () => {
  const audio = new AudioPromptScheduler();
  const d1 = decideFeedback(caseById.priority_select_rom.rep, caseById.priority_select_rom.evidence, []);
  const d2 = decideFeedback(caseById.cooldown_fallback_to_lowering_fast.rep, caseById.cooldown_fallback_to_lowering_fast.evidence, caseById.cooldown_fallback_to_lowering_fast.history);
  const sup = decideFeedback(caseById.suppressed_cooldown_only_rom.rep, caseById.suppressed_cooldown_only_rom.evidence, caseById.suppressed_cooldown_only_rom.history);
  assert.equal(audio.speak(d1).spoken, true);
  const second = audio.speak(d1);
  assert.equal(second.spoken, false);
  assert.equal(second.reason, "already_spoken");
  assert.equal(audio.speak(d2).spoken, true);
  assert.equal(audio.speak(sup).spoken, false);
  assert.equal(audio.spokenIds().length, 2);
  assert.equal(new Set(audio.spokenIds()).size, 2);
  // seeding from history avoids re-speaking an already issued prompt
  const seeded = new AudioPromptScheduler();
  seeded.seedFromHistory([d1]);
  assert.equal(seeded.speak(d1).spoken, false);
});
