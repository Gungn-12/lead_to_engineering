#!/usr/bin/env node
// A18 independent 7B read-only probe: decode, shadow replay, duplicate/noise/guard checks.
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";
import * as api from "../../../deployment/src/index.mjs";
import {
  decodeLine, summarizeBlock, runShadowReplay, loadModel, ShadowSession,
  IngestState, DetectorState,
  configureShadowRuntime, getShadowRuntime, resetShadowRuntime, processBlock,
} from "../../../deployment/src/index.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const E = path.resolve(HERE, "../../..");
const STREAM_REL = "experiments/A17/7b/fixed_smb1_stream_7b.v1.json";
const MODEL_REL = "models/bundles/a08_causal_streaming_emg_imu";
const OUT = path.join(HERE, "independent_replay_7b.json");
const stream = JSON.parse(fs.readFileSync(path.join(E, STREAM_REL), "utf8"));
function sha(buf) { return crypto.createHash("sha256").update(buf).digest("hex"); }
function f64buf(arr) { return Buffer.from(new Float64Array(arr).buffer); }
function i32buf(arr) { const b = Buffer.alloc(arr.length * 4); arr.forEach((v, i) => b.writeInt32LE(v, i * 4)); return b; }
function i16buf(arr) { const b = Buffer.alloc(arr.length * 2); arr.forEach((v, i) => b.writeInt16LE(v, i * 2)); return b; }
function errOf(fn) { try { fn(); return { threw: false }; } catch (e) { return { threw: true, name: e.name, code: e.code ?? null, message: e.message }; } }

const decoded = stream.lines.map((l) => decodeLine(l));
const summaries = decoded.map((b) => summarizeBlock(b));
const hashes = decoded.map((b) => ({
  emg_values: sha(f64buf(b.channels.emg.values)), emg_raw: sha(i32buf(b.channels.emg.raw)),
  imu_values: sha(f64buf(b.channels.imu.values)), imu_raw: sha(i16buf(b.channels.imu.raw)),
  flex_values: sha(f64buf(b.channels.flex.values)), flex_raw: sha(i32buf(b.channels.flex.raw)),
}));

const model = loadModel(path.join(E, MODEL_REL));
const replay = runShadowReplay(stream.lines, {
  model, sessionId: stream.session_id, sourceIds: stream.source_ids, arrivalAt: (i) => (i + 1) * 100,
});
const steps = replay.records.map((r) => ({
  step: r.step, ingest_status: r.ingest_status, state: r.state, watermark_ms: r.watermark_ms,
  available_at_ms: r.available_at_ms, coverage_right_ms: r.coverage_right_ms,
  coverage_available_at_ms: r.coverage_available_at_ms, path_watermark_emg_imu: r.path_watermark_emg_imu,
  path_watermark_emg_imu_flex: r.path_watermark_emg_imu_flex,
  boxes: r.boxes, candidates: r.candidates, diagnostics: r.diagnostics,
}));

// Deep independent ingest pass: compare all accepted metadata fields, not only coverage arrays.
const deepIngest = [];
{
  const ing = new IngestState({ session_id: stream.session_id });
  for (let i = 0; i < decoded.length; i += 1) {
    const r = ing.pushBlock(decoded[i], { arrival_ms: (i + 1) * 100 });
    const accepted = r.accepted.map((a) => ({
      channel: a.channel, seq_start: a.seq_start, sample_count: a.sample_count,
      sample_index_start: a.sample_index_start, t0_us: a.t0_us,
      t_session_ms_first: a.t_session_ms[0], t_session_ms_last: a.t_session_ms[a.t_session_ms.length - 1],
      coverage_right_ms: a.coverage_right_ms, available_at_ms: a.available_at_ms, continuity_id: a.continuity_id,
    }));
    const w = ing.pathWatermark(["emg", "imu"]);
    deepIngest.push({
      step: i, status: r.status, accepted, coverage_right_ms: r.coverages.reduce((o, c) => (o[c.channel] = c.coverage_right_ms, o), {}),
      coverage_available_at_ms: r.coverages.reduce((o, c) => (o[c.channel] = c.available_at_ms, o), {}),
      path_watermark_emg_imu: w?.watermark_ms ?? null, path_watermark_available_emg_imu: w?.available_at_ms ?? null,
      gaps: r.gaps, diagnostics: r.diagnostics,
    });
  }
}

// independent guard checks on a fresh session (not the main replay)
resetShadowRuntime();
const unconfigured = errOf(() => processBlock(stream.lines[0]));
const dup = new ShadowSession({ model, sessionId: stream.session_id, sourceIds: stream.source_ids });
const dupFirst = dup.processBlock(stream.lines[0], { arrivalMs: 100 });
const dupSecond = dup.processBlock(stream.lines[0], { arrivalMs: 200 });
const dupStatsBeforeFinalize = { ...dup.stats };
const dupFinal = dup.finalizeSet();
const dupFinalAgain = dup.finalizeSet();
const afterFinal = errOf(() => dup.processBlock(stream.lines[1], { arrivalMs: 300 }));
const dupSnapshot = dup.snapshot();

resetShadowRuntime();
const cfg = configureShadowRuntime({ model, sessionId: stream.session_id, sourceIds: stream.source_ids });
const configuredProcess = processBlock(stream.lines[0], { arrivalMs: 100 });
const configuredSnapshot = getShadowRuntime().snapshot();
resetShadowRuntime();

const out = {
  schema_version: "a18.batch7_7b.independent_probe.v1",
  node_version: process.version,
  export_audit: {
    export_count: Object.keys(api).length,
    takeover_audio_prompt_ledger_related_names: Object.keys(api).filter((k) => /(takeover|audio|prompt|ledger|counter)/i.test(k)),
    has_RepetitionLedger: Object.prototype.hasOwnProperty.call(api, "RepetitionLedger"),
    has_phase_resolver: Object.prototype.hasOwnProperty.call(api, "turnCandidates") || Object.prototype.hasOwnProperty.call(api, "resolvePhases"),
    has_processBlock: Object.prototype.hasOwnProperty.call(api, "processBlock"),
    has_configureShadowRuntime: Object.prototype.hasOwnProperty.call(api, "configureShadowRuntime"),
  },
  node_platform: `${process.platform}-${process.arch}`,
  stream_sha256_cfg: stream.sha256,
  decode: { summaries, channel_hashes: hashes },
  deep_ingest: deepIngest,
  replay: {
    steps,
    final: replay.final,
    stats: replay.session.stats,
    final_snapshot_detector: replay.session.snapshot().detector,
    final_snapshot_ingest: replay.session.snapshot().ingest,
  },
  duplicate_test: {
    first: { status: dupFirst.status, ingest_status: dupFirst.ingest_status, boxes: dupFirst.boxes.length, candidates: dupFirst.candidates.length },
    second: { status: dupSecond.status, ingest_status: dupSecond.ingest_status, boxes: dupSecond.boxes.length, candidates: dupSecond.candidates.length },
    stats_after_duplicate: dupStatsBeforeFinalize,
    final: { status: dupFinal.status, duplicate: dupFinal.status === "duplicate", candidates: (dupFinal.candidates ?? []).length, complete: dupFinal.complete },
    final_again: { status: dupFinalAgain.status, duplicate: dupFinalAgain.status === "duplicate" },
    after_final_error: afterFinal,
    snapshot_stats: dupSnapshot.stats,
  },
  unconfigured_process_block: unconfigured,
  configured_shadow: {
    process_status: configuredProcess.status, ingest_status: configuredProcess.ingest_status,
    runtime_mode: configuredSnapshot.runtime_mode, read_only: configuredSnapshot.read_only,
    finalized: configuredSnapshot.finalized, session_id: configuredSnapshot.session_id,
  },
};
fs.writeFileSync(OUT, JSON.stringify(out, null, 2) + "\n");
console.log(JSON.stringify({
  out, node_version: process.version, n_decode: decoded.length,
  stats: replay.session.stats, n_steps: steps.length,
  dup_stats: dupStatsBeforeFinalize, dup_final_status: dupFinal.status,
  unconfigured_code: unconfigured.code, configured_mode: configuredSnapshot.runtime_mode,
  configured_read_only: configuredSnapshot.read_only,
}, null, 2));
