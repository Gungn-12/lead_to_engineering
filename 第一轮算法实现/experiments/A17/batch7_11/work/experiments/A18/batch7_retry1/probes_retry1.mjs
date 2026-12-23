#!/usr/bin/env node
// A18 independent retry1 counterexample probe: run with an E root argument (current or HEAD snapshot).
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const ROOT = path.resolve(process.argv[2] || process.cwd());
const api = await import(pathToFileURL(path.join(ROOT, "deployment/src/index.mjs")).href);
const { decodeLine, IngestState, ShadowSession, loadModel, RuntimeModeController: Mode } = api;
const fail = (e) => ({ code: e.code ?? null, name: e.name ?? null, message: String(e.message || e) });

const out = { schema_version: "a18.batch7_retry1.probes.v1", root: ROOT, s1: {}, s2: {}, s3: {}, s4: {} };
function outletsWithCounts() {
  const c = { feedback: 0, rep: 0, legacy: 0, readOld: 0 };
  return { c, outlets: {
    emitRepetition() { c.rep += 1; }, emitFeedback() { c.feedback += 1; },
    readOldSession(id) { c.readOld += 1; return { id }; }, legacyWrite() { c.legacy += 1; },
  } };
}

// S1: default / non-empty Set / post-construction public qualification mutation.
for (const kind of ["default", "nonEmptySet", "mutatedSet"]) {
  const ctr = outletsWithCounts();
  try {
    const c = new Mode(kind === "nonEmptySet"
      ? { outlets: ctr.outlets, qualifiedPaths: new Set(["probe"]) }
      : { outlets: ctr.outlets });
    let mutation = null;
    if (kind === "mutatedSet") {
      try { c.qualifiedPaths.add("probe"); } catch (e) { mutation = fail(e); }
    }
    c.enableShadow();
    let request = null;
    try { c.requestTakeover({ path: "probe", explicit: true }); }
    catch (e) { request = fail(e); }
    out.s1[kind] = { mutation, request, mode: c.mode, ...ctr.c };
  } catch (e) {
    out.s1[kind] = { constructor_error: fail(e), mode: null, ...ctr.c };
  }
}

// S2: testOnly explicit takeover, repeated takeover, one rollback, then try to emit.
{
  const ctr = outletsWithCounts();
  const c = new Mode({ testOnly: true, qualifiedPaths: ["probe"], outlets: ctr.outlets });
  c.enableShadow();
  const first = c.requestTakeover({ path: "probe", explicit: true });
  let second = null;
  try { c.requestTakeover({ path: "probe", explicit: true }); } catch (e) { second = fail(e); }
  const afterSecond = { mode: c.mode, previous_mode: c.status().previous_mode, ...ctr.c };
  let rollback = null;
  try { rollback = c.rollback("probe-one-rollback"); } catch (e) { rollback = fail(e); }
  const afterRollbackBeforeEmit = { mode: c.mode, previous_mode: c.status().previous_mode };
  const rr = c.emitRepetition({ repetition: "probe" });
  const rf = c.emitFeedback({ feedback: "probe" });
  out.s2 = { first_mode: first.mode, second, afterSecond, afterRollbackBeforeEmit,
             afterRollback: rollback, emitRepetition: rr, emitFeedback: rf,
             afterRollbackCalls: { ...ctr.c }, mode: c.mode };
}

// S3: calibration route must decide actual model and flex polarity.
const lines = JSON.parse(fs.readFileSync(path.join(ROOT, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8")).lines;
const flexModel = loadModel(path.join(ROOT, "models/bundles/a08_causal_streaming_emg_imu_flex"));
for (const [key, calibration, flexPolarity] of [["uncalibrated", null, undefined], ["negative", { use_flex: true }, -1]]) {
  try {
    const s = new ShadowSession({ model: flexModel, calibration, flexPolarity, sessionId: "a18-probe", sourceIds: ["arm-ring-1"] });
    for (const [i, line] of lines.entries()) s.processBlock(line, { arrivalMs: (i + 1) * 100 });
    out.s3[key] = { mode: s.mode, requested_model_mode: flexModel.manifest.feature_spec.mode,
                    modelSource: s.modelSource, flexPolarity: s.flexPolarity,
                    boxes: s.stats.boxes, candidates: s.stats.candidates, errors: s.stats.decodeErrors };
  } catch (e) { out.s3[key] = { error: fail(e) }; }
}

// S4: absent box after expirePending, recovered box, and clock jump coverage.
{
  const blocks = lines.map((x) => decodeLine(x));
  const s = new IngestState({ session_id: "a18-audit" });
  s.pushBlock(blocks[0], { arrival_ms: 100 }); s.pushBlock(blocks[2], { arrival_ms: 300 }); s.expirePending(300);
  const absent = s.boxClosure(100, 200, ["emg"]); const recovered = s.boxClosure(200, 300, ["emg"]);
  const jump = new IngestState({ session_id: "a18-audit" });
  jump.pushBlock(blocks[0], { arrival_ms: 100 });
  const later = structuredClone(blocks[1]); later.t0_us += 1000000;
  for (const ch of Object.values(later.channels)) ch.t0_us += 1000000;
  const moved = jump.pushBlock(later, { arrival_ms: 1200 });
  out.s4 = { absent: { closed: absent.closed, reason: absent.reason, watermark_ms: absent.watermark_ms },
             recovered: { closed: recovered.closed, reason: recovered.reason },
             clockJump: moved.accepted.map((x) => ({ channel: x.channel, first: x.t_session_ms[0], right: x.coverage_right_ms })) };
}
fs.writeFileSync(process.argv[3] || path.join(ROOT, "experiments/A18/batch7_retry1/probes_retry1.out.json"), JSON.stringify(out, null, 2) + "\n");
console.log(JSON.stringify(out, null, 2));
