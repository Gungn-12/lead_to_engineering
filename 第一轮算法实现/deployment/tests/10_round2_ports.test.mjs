// A17 round-2 · narrow JS A09 ledger revision / A11 historical phase / A16 reference+
// review+prompt / three A13 visual candidate -> JS A09 cases.  Not production qualification.

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import {
  RepetitionLedger,
  turnCandidates,
  resolvePhases,
  getReference,
  updateReference,
  reviewResponse,
  decideFeedback,
  turn_candidates,
  resolve_phases,
  get_reference,
  update_reference,
  review_response,
} from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const D = path.join(E, "experiments/A17/round2");
const inp = JSON.parse(fs.readFileSync(path.join(D, "round2_inputs.v1.json"), "utf8"));
const ref = JSON.parse(fs.readFileSync(path.join(D, "python_reference_round2.v1.json"), "utf8"));

test("round2 exports include A09/A11/A16 names required by the acceptance audit (both namings)", () => {
  for (const name of ["RepetitionLedger", "turn_candidates", "resolve_phases", "get_reference", "update_reference", "review_response"]) {
    assert.equal(typeof ({ RepetitionLedger, turn_candidates, resolve_phases, get_reference, update_reference, review_response })[name], "function");
  }
  assert.equal(typeof turnCandidates, "function");
  assert.equal(typeof getReference, "function");
});

test("A09 narrow ledger: candidate -> rev1, duplicate, rev2 replacement, history kept; counts stay 1", () => {
  const { main_candidate: c1, rev2, rev2_conflict } = inp.a09;
  const ledger = new RepetitionLedger({ session_id: c1.session_id, set_id: "set-round2-a09" });
  const r1 = ledger.ingestCandidates({ main: [c1] });
  assert.equal(r1.changed, true);
  assert.equal(r1.counts.completed_roundtrip, 1);
  assert.equal(r1.counts.event_units, 1);
  assert.equal(r1.events[0].revision, 1);
  assert.equal(r1.events[0].start_ms, 5000);
  assert.equal(r1.events[0].end_ms, 5700);
  assert.equal(r1.events[0].side, "right");
  assert.equal(r1.events[0].count_class, "completed_roundtrip");
  assert.deepEqual(r1.accepted_candidate_ids, ["a08:emg_imu:a17-7b-demo:c1"]);
  const dup = ledger.ingestCandidates({ main: [c1] });
  assert.equal(dup.changed, false);
  assert.deepEqual(dup.duplicate_candidate_ids, ["a08:emg_imu:a17-7b-demo:c1"]);
  assert.equal(dup.new_events.length, 0);
  const r2 = ledger.ingestCandidates({ main: [rev2] });
  assert.equal(r2.changed, true);
  assert.equal(r2.events[0].revision, 2);
  assert.equal(r2.events[0].end_ms, 5650);
  assert.equal(r2.counts.completed_roundtrip, 1);
  assert.equal(r2.counts.event_units, 1);
  assert.deepEqual(ledger.historyEvents().map((e) => e.revision), [1, 2]);
  const dup2 = ledger.ingestCandidates({ main: [rev2] });
  assert.equal(dup2.changed, false);
  assert.equal(dup2.new_events.length, 0);
  assert.throws(() => ledger.ingestCandidates({ main: [c1] }), (e) => e.code === "CANDIDATE_REVISION_ORDER");
  assert.throws(() => ledger.ingestCandidates({ main: [rev2_conflict] }), (e) => e.code === "CANDIDATE_REVISION_CONFLICT");
  assert.equal(ledger.activeReps().events[0].revision, 2);
  assert.deepEqual(ledger.activeReps().counts.completed_roundtrip, 1);
});

test("A11 JS historical path: full Python reference equality for turn_candidates and resolve_phases", () => {
  const turn = turnCandidates(inp.a11.rep, inp.a11.signals, { strategy: "historical" });
  assert.deepEqual(turn, ref.a11.turn_candidates);
  assert.equal(turn.preferred, "axis_plus_flex");
  assert.equal(turn.candidates.find((c) => c.name === "axis_plus_flex").time_ms, 1200);
  const res = resolvePhases(inp.a11.rep, turn, null, null);
  assert.deepEqual(res, ref.a11.resolution);
  assert.equal(res.status, "available");
  assert.equal(res.turn_time_ms, 1200);
  assert.deepEqual(res.phases.map((p) => [p.phase_type, p.start_ms, p.end_ms, p.status]), [
    ["concentric", 0, 1200, "pending"], ["eccentric", 1200, 6000, "pending"],
  ]);
  assert.equal(res.four_stage_complete, false);
  // not ported: extended/vision routes must fail closed rather than fake a result
  assert.throws(() => turnCandidates(inp.a11.rep, inp.a11.signals, { strategy: "extended" }),
    (e) => e.code === "A17_A11_EXTENDED_NOT_PORTED");
  assert.throws(() => resolvePhases(inp.a11.rep, turn, "curl", {}),
    (e) => e.code === "A17_A11_VISION_NOT_PORTED");
});

test("A16 get_reference projection equals Python (median3, conditions, snapshot id); update_reference accepted", () => {
  const s = getReference(inp.a16_reference.context, inp.a16_reference.as_of);
  const e = ref.a16.reference_snapshot;
  assert.equal(s.snapshot_id, e.snapshot_id);
  assert.equal(s.revision, 1);
  assert.equal(s.values.elbow_rom_deg, 100);
  assert.equal(s.statuses.elbow_rom_deg, "available");
  assert.equal(s.metrics.elbow_rom_deg.n_valid, 3);
  assert.equal(s.metrics.elbow_rom_deg.aggregation, "median");
  assert.equal(s.metrics.elbow_rom_deg.version, "elbow_rom.v1|median3|A16-B7FIX-R1");
  assert.deepEqual(s.comparability.matched_keys, e.comparability.matched_keys);
  assert.equal(s.comparability.profile, "standard");
  assert.deepEqual(s.entries, e.entries);
  const u = updateReference({ rep_id: "rep-1", observations: inp.a16_reference.context.observations });
  assert.deepEqual(u, ref.a16.update_reference);
  assert.equal(u.accepted, true);
  assert.equal(u.accepted_observations.length, 3);
});

test("A16 review_response: 5 official P2/P3 probe cases match Python fields incl review_id", () => {
  for (const c of inp.a16_review) {
    const r = reviewResponse(c.prompt, c.post);
    const e = c.expected;
    assert.equal(r.status, e.status, c.id);
    assert.equal(r.improved, c.improved, c.id);
    assert.deepEqual(r.reasons, e.reasons, c.id);
    assert.deepEqual(r.changes, e.changes, c.id);
    assert.equal(r.mdc_valid, e.mdc_valid, c.id);
    assert.deepEqual(r.mdc_issues, e.mdc_issues, c.id);
    assert.equal(r.review_id, e.review_id, c.id);
    assert.equal(r.scope, e.scope, c.id);
  }
  const by = Object.fromEntries(inp.a16_review.map((c) => [c.id, reviewResponse(c.prompt, c.post)]));
  assert.equal(by.control.status, "short_term_improvement_observed");
  assert.equal(by.load.status, "not_comparable");
  assert.equal(by.time.status, "not_comparable");
  assert.equal(by.unit.status, "pending");
  assert.equal(by.duplicate.status, "pending");
});

test("A16 prompt after latest A16 revision still deep-equals the fixed decide_feedback decision", () => {
  const got = decideFeedback(inp.a16_feedback.rep, inp.a16_feedback.evidence, inp.a16_feedback.history);
  assert.deepEqual(got, ref.a16_feedback.decision);
});

test("A13 short<800ms / rom<20deg / peak<145deg visual candidates reach JS A09 ledger; replay is idempotent", () => {
  for (let i = 0; i < inp.a13_visual_cases.length; i += 1) {
    const c = inp.a13_visual_cases[i];
    const e = ref.a13_visual_cases[i];
    const ledger = new RepetitionLedger({ session_id: "sess-a13-synth", set_id: "set-a13-synth" });
    const r = ledger.ingestVisualCandidates([c.candidate], c.evidence);
    assert.equal(r.changed, true, c.id);
    assert.equal(r.counts.completed_roundtrip, 1, c.id);
    assert.equal(r.counts.event_units, 1, c.id);
    assert.equal(r.events.length, 1, c.id);
    assert.equal(r.events[0].candidate_ids[0], c.candidate.id, c.id);
    assert.equal(r.events[0].count_class, "completed_roundtrip", c.id);
    const replay = ledger.ingestVisualCandidates([c.candidate], c.evidence);
    assert.equal(replay.changed, false, c.id);
    assert.equal(replay.counts.completed_roundtrip, 1, c.id);
    assert.deepEqual(
      { changed: r.changed, counts: { completed_roundtrip: r.counts.completed_roundtrip, event_units: r.counts.event_units } },
      { changed: e.first.changed, counts: { completed_roundtrip: e.first.counts.completed_roundtrip, event_units: e.first.counts.event_units } },
    );
  }
  const by = Object.fromEntries(inp.a13_visual_cases.map((c) => [c.id, c.metrics]));
  assert.ok(by.short_400ms.duration_ms < 800);
  assert.ok(by.low_15deg.rom_deg < 20);
  assert.ok(by.peak_130_not_145.max_elbow_deg < 145);
});

test("round2 parity CLI: 33/33 checks, first_divergence null, isolated scratch output", () => {
  const scratch = path.join(D, "test_scratch/node_10_round2");
  fs.mkdirSync(scratch, { recursive: true });
  const p = spawnSync(process.execPath, ["deployment/cli/run_round2_parity.mjs"], {
    cwd: E, encoding: "utf8", timeout: 120000,
    env: { ...process.env, A17_EVIDENCE_DIR: path.relative(E, scratch) },
  });
  assert.equal(p.status, 0, p.stderr);
  const parity = JSON.parse(fs.readFileSync(path.join(scratch, "parity_round2_result.json"), "utf8"));
  assert.equal(parity.summary.total_checks, 33);
  assert.equal(parity.summary.passed, 33);
  assert.equal(parity.summary.failed, 0);
  assert.equal(parity.summary.first_divergence, null);
  assert.equal(parity.checks.every((c) => c.ok), true);
  assert.equal(parity.visual_chain.length, 3);
  assert.ok(parity.visual_chain.every((v) => v.reachable));
});
