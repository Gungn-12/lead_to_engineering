#!/usr/bin/env node
// A17 7B · raw SMB1 -> JS shadow replay parity against the Python end-to-end reference.
// Uses ShadowSession (read-only, zero ledger/count/prompt/audio writes).
// Writes experiments/A17/7b/node_7b_replay_result.json and parity_7b_result.json.

import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

import { decodeLine, summarizeBlock, runShadowReplay, routePaths } from "../src/index.mjs";
import { isClose, numberArrayCheck, discreteCheck } from "../src/compare.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const STREAM_REL = "experiments/A17/7b/fixed_smb1_stream_7b.v1.json";
const REF_REL = "experiments/A17/7b/python_reference_7b.v1.json";
const EVIDENCE_DIR = process.env.A17_EVIDENCE_DIR
  ? path.resolve(E, process.env.A17_EVIDENCE_DIR)
  : path.join(E, "experiments/A17/7b");
fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
const OUT_ABS = path.join(EVIDENCE_DIR, "node_7b_replay_result.json");
const PARITY_ABS = path.join(EVIDENCE_DIR, "parity_7b_result.json");
const OUT_REL = path.relative(E, OUT_ABS);
const PARITY_REL = path.relative(E, PARITY_ABS);

const stream = JSON.parse(fs.readFileSync(path.join(E, STREAM_REL), "utf8"));
const ref = JSON.parse(fs.readFileSync(path.join(E, REF_REL), "utf8"));
const tol = { rtol: 1e-9, atol: 1e-12 };

function sha256(buf) {
  return crypto.createHash("sha256").update(buf).digest("hex");
}

function deepCheck(actual, expected, pathPrefix, id) {
  let first = null;
  let compared = 0;
  let maxAbs = 0;
  const walk = (a, e, p) => {
    compared += 1;
    if (typeof e === "number" && typeof a === "number") {
      const d = Math.abs(a - e);
      if (d > maxAbs) maxAbs = d;
      if (!isClose(a, e, tol) && first === null) {
        first = { path: p, expected: e, actual: a, abs_diff: d };
      }
      return;
    }
    if (Array.isArray(e) || Array.isArray(a)) {
      if (!Array.isArray(a) || !Array.isArray(e) || a.length !== e.length) {
        if (first === null) first = { path: `${p}.length`, expected: e?.length, actual: a?.length };
        return;
      }
      for (let i = 0; i < e.length; i += 1) walk(a[i], e[i], `${p}[${i}]`);
      return;
    }
    if (e !== null && typeof e === "object") {
      if (a === null || typeof a !== "object") {
        if (first === null) first = { path: p, expected: e, actual: a };
        return;
      }
      for (const k of Object.keys(e)) walk(a[k], e[k], `${p}.${k}`);
      return;
    }
    if (!Object.is(a, e) && first === null) first = { path: p, expected: e, actual: a };
  };
  walk(actual, expected, pathPrefix);
  return { id, kind: "deep", ok: first === null, compared, max_abs_diff: maxAbs, first_divergence: first };
}

const checks = [];
const firstDivergenceRef = { value: null };
function push(c) {
  checks.push(c);
  if (!c.ok && firstDivergenceRef.value === null) {
    firstDivergenceRef.value = { check_id: c.id, ...(c.first_divergence || { path: c.id }) };
  }
  return c;
}

// ------------------------------------------------------------------ decode
const decoded = stream.lines.map((line) => decodeLine(line));
const jsSummaries = decoded.map(summarizeBlock);
push(deepCheck(jsSummaries, ref.decode.summaries, "decode.summaries", "decode.summaries"));

function f64buf(arr) {
  return Buffer.from(new Float64Array(arr).buffer);
}
function i32buf(arr) {
  const b = Buffer.alloc(arr.length * 4);
  arr.forEach((v, i) => b.writeInt32LE(v, i * 4));
  return b;
}
function i16buf(arr) {
  const b = Buffer.alloc(arr.length * 2);
  arr.forEach((v, i) => b.writeInt16LE(v, i * 2));
  return b;
}
const jsHashes = decoded.map((b) => ({
  emg_values: sha256(f64buf(b.channels.emg.values)),
  emg_raw: sha256(i32buf(b.channels.emg.raw)),
  imu_values: sha256(f64buf(b.channels.imu.values)),
  imu_raw: sha256(i16buf(b.channels.imu.raw)),
  flex_values: sha256(f64buf(b.channels.flex.values)),
  flex_raw: sha256(i32buf(b.channels.flex.raw)),
}));
for (const [key, refKey] of [
  ["emg_values", ["emg", "values_sha256_f64le"]],
  ["emg_raw", ["emg", "raw_sha256_i32"]],
  ["imu_values", ["imu", "values_sha256_f64le"]],
  ["imu_raw", ["imu", "raw_sha256_i16"]],
  ["flex_values", ["flex", "values_sha256_f64le"]],
  ["flex_raw", ["flex", "raw_sha256_i32"]],
]) {
  const actual = jsHashes.map((h) => h[key]);
  const expected = ref.decode.channel_hashes.map((h) => h[refKey[0]][refKey[1]]);
  push(discreteCheck(actual, expected, `decode.hashes.${key}`, `decode.hashes.${key}`));
}

// ------------------------------------------------------------------ shadow replay
const replay = runShadowReplay(stream.lines, {
  model: (await import("../src/index.mjs")).loadModel(path.join(E, "models/bundles/a08_causal_streaming_emg_imu")),
  sessionId: stream.session_id,
  sourceIds: stream.source_ids,
  arrivalAt: (i) => (i + 1) * 100,
});
const records = replay.records;
const boxes = records.flatMap((r) => r.boxes);
const candidates = records.flatMap((r) => r.candidates).concat(replay.final.candidates);
const ingestOk = records.every((r) => r.status === "ok");

const jsIngest = {
  status: records.map((r) => r.ingest_status),
  coverage_right_emg: records.map((r) => r.coverage_right_ms.emg),
  coverage_right_imu: records.map((r) => r.coverage_right_ms.imu),
  coverage_right_flex: records.map((r) => r.coverage_right_ms.flex),
  coverage_available_emg: records.map((r) => r.coverage_available_at_ms.emg),
  coverage_available_imu: records.map((r) => r.coverage_available_at_ms.imu),
  coverage_available_flex: records.map((r) => r.coverage_available_at_ms.flex),
  path_watermark_emg_imu: records.map((r) => r.path_watermark_emg_imu),
  path_watermark_emg_imu_flex: records.map((r) => r.path_watermark_emg_imu_flex),
};
const pyIngest = ref.ingest.steps;
push(discreteCheck(jsIngest.status, pyIngest.map((s) => s.status), "ingest.status", "ingest.status"));
for (const ch of ["emg", "imu", "flex"]) {
  push(
    numberArrayCheck(
      jsIngest[`coverage_right_${ch}`],
      pyIngest.map((s) => s.coverage_right_ms[ch]),
      tol,
      `ingest.coverage_right_ms.${ch}`,
      `ingest.coverage_right_ms.${ch}`,
    ),
  );
  push(
    numberArrayCheck(
      jsIngest[`coverage_available_${ch}`],
      pyIngest.map((s) => s.coverage_available_at_ms[ch]),
      tol,
      `ingest.coverage_available_at_ms.${ch}`,
      `ingest.coverage_available_at_ms.${ch}`,
    ),
  );
}
push(
  numberArrayCheck(
    jsIngest.path_watermark_emg_imu,
    pyIngest.map((s) => s.path_watermark_emg_imu),
    tol,
    "ingest.path_watermark_emg_imu",
    "ingest.path_watermark_emg_imu",
  ),
);
push(
  numberArrayCheck(
    jsIngest.path_watermark_emg_imu_flex,
    pyIngest.map((s) => s.path_watermark_emg_imu_flex),
    tol,
    "ingest.path_watermark_emg_imu_flex",
    "ingest.path_watermark_emg_imu_flex",
  ),
);

const jsDetector = {
  state: records.map((r) => r.state),
  watermark_ms: records.map((r) => r.watermark_ms),
  available_at_ms: records.map((r) => r.available_at_ms),
  boxes,
  candidates,
  flush: {
    complete: replay.final.complete,
    coverage_complete: replay.final.coverage_complete,
    state: replay.final.state,
    watermark_ms: replay.final.watermark_ms,
    available_at_ms: replay.final.available_at_ms,
    candidates: replay.final.candidates,
    pending: replay.final.pending,
  },
  final_snapshot: {
    mode: replay.session.detector.snapshot().mode,
    profile: replay.session.detector.snapshot().profile,
    session_id: replay.session.detector.snapshot().session_id,
    segment_id: replay.session.detector.snapshot().segment_id,
    machine_state: replay.session.detector.snapshot().machine_state,
    watermark_ms: replay.session.detector.snapshot().watermark_ms,
    available_at_ms: replay.session.detector.snapshot().available_at_ms,
    next_box_index: replay.session.detector.snapshot().next_box_index,
    last_closed_box_index: replay.session.detector.snapshot().last_closed_box_index,
    rest_ready: replay.session.detector.snapshot().rest_ready,
    rest_reference: replay.session.detector.snapshot().rest_reference,
    coverage: replay.session.detector.snapshot().coverage,
    coverage_available: replay.session.detector.snapshot().coverage_available,
    flushed: replay.session.detector.snapshot().flushed,
    has_partial_samples: replay.session.detector.snapshot().has_partial_samples,
    candidate_seq: replay.session.detector.snapshot().candidate_seq,
  },
};
push(discreteCheck(jsDetector.state, ref.detector.steps.map((s) => s.state), "detector.state", "detector.state"));
push(numberArrayCheck(jsDetector.watermark_ms, ref.detector.steps.map((s) => s.watermark_ms), tol, "detector.watermark_ms", "detector.watermark_ms"));
push(numberArrayCheck(jsDetector.available_at_ms, ref.detector.steps.map((s) => s.available_at_ms), tol, "detector.available_at_ms", "detector.available_at_ms"));
push(deepCheck(jsDetector.boxes, ref.detector.boxes, "detector.boxes", "detector.boxes"));
push(deepCheck(jsDetector.candidates, ref.detector.candidates, "detector.candidates", "detector.candidates"));
const refFlushSubset = {
  complete: ref.detector.flush.complete,
  coverage_complete: ref.detector.flush.coverage_complete,
  state: ref.detector.flush.state,
  watermark_ms: ref.detector.flush.watermark_ms,
  available_at_ms: ref.detector.flush.available_at_ms,
  candidates: ref.detector.flush.candidates,
  pending: ref.detector.flush.pending,
};
push(deepCheck(jsDetector.flush, refFlushSubset, "detector.flush", "detector.flush"));
push(deepCheck(jsDetector.final_snapshot, ref.detector.final_snapshot, "detector.final_snapshot", "detector.final_snapshot"));

// ------------------------------------------------------------------ routing
const routingOut = [];
for (const c of ref.routing) {
  const actual = routePaths(c.gate === null ? null : { flex_gate: c.gate }, { availableModalities: c.available_modalities });
  routingOut.push(actual);
  push(deepCheck(actual, c.expected, `routing.${c.id}`, `routing.${c.id}`));
}

const failed = checks.filter((c) => !c.ok);
const summary = {
  total_checks: checks.length,
  passed: checks.length - failed.length,
  failed: failed.length,
  ok: failed.length === 0,
  first_divergence: firstDivergenceRef.value,
  max_abs_diff_any_float: Math.max(0, ...checks.filter((c) => typeof c.max_abs_diff === "number").map((c) => c.max_abs_diff)),
};

const nodeResult = {
  schema_version: "a17.7b.node_shadow_replay.v1",
  delivery_version: "A17-B7B-R1",
  node_version: process.version,
  runtime_mode: "shadow",
  read_only: true,
  stream_sha256: stream.sha256,
  steps: records.map((r) => ({
    step: r.step,
    ingest_status: r.ingest_status,
    state: r.state,
    watermark_ms: r.watermark_ms,
    available_at_ms: r.available_at_ms,
    coverage_right_ms: r.coverage_right_ms,
    coverage_available_at_ms: r.coverage_available_at_ms,
    path_watermark_emg_imu: r.path_watermark_emg_imu,
    boxes: r.boxes,
    candidates: r.candidates,
    diagnostics: r.diagnostics,
  })),
  final: replay.final,
  stats: replay.session.stats,
  final_snapshot: replay.session.snapshot(),
  routing: routingOut,
};
fs.writeFileSync(OUT_ABS, JSON.stringify(nodeResult, null, 2) + "\n");

const parity = {
  schema_version: "a17.7b.parity.v1",
  delivery_version: "A17-B7B-R1",
  node_version: process.version,
  stream_sha256: stream.sha256,
  tolerance: tol,
  checks,
  summary,
  checks_group_counts: checks.reduce((acc, c) => {
    const g = c.id.split(".")[0];
    acc[g] = (acc[g] || 0) + 1;
    return acc;
  }, {}),
  node_output: OUT_REL,
  not_in_js_scope: [
    "A09 RepetitionLedger (global clustering/split/revision) is NOT ported to JS; python_reference_7b.a09 is the oracle from the same raw stream",
    "A11 turn_candidates/resolve_phases is NOT ported to JS; python_reference_7b.a11 is the oracle from the same raw stream",
    "A16 prompt/feedback, takeover/rollback = 7C, not implemented",
  ],
};
fs.writeFileSync(PARITY_ABS, JSON.stringify(parity, null, 2) + "\n");

console.log(
  JSON.stringify(
    {
      out: PARITY_REL,
      node_version: process.version,
      total_checks: summary.total_checks,
      passed: summary.passed,
      failed: summary.failed,
      ok: summary.ok,
      max_abs_diff_any_float: summary.max_abs_diff_any_float,
      first_divergence: summary.first_divergence,
      shadow_stats: replay.session.stats,
      ingest_ok: ingestOk,
      n_boxes: boxes.length,
      n_candidates: candidates.length,
    },
    null,
    2,
  ),
);
process.exitCode = summary.ok ? 0 : 1;
