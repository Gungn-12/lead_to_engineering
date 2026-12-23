// A17 7B · minimal independent JS port of A02 IngestState for shadow replay.
// Covers the 7B fixed sequential stream (identity clock, one clock segment) plus
// duplicate / out-of-order / pending-gap / explicit reset / session-mismatch
// guards.  ClockFit fitting is NOT ported (only identity mapping): real clock
// sync remains an offline A02 concern (documented gap).
//
// Time semantics follow A02: coverage right = map(t0_us + N*1e6/fs), NOT the
// last sample time and NOT arrival time.  available_at_ms = arrival_ms when it
// is >= coverage right, otherwise coverage right (basis recorded).

import { IngestContractError } from "./errors.mjs";

export const DEFAULT_INGEST_CONFIG = {
  warmup_ms: 1000.0,
  reorder_window_blocks: 4,
  t0_tolerance_us: 1000,
  box_ms: 100.0,
};

function u32(v) {
  return v >>> 0;
}

function signedSeqDelta(seq, expected) {
  const d = (u32(seq) - u32(expected)) >>> 0;
  return d >= 0x80000000 ? d - 0x100000000 : d;
}

function sampleTimeUs(t0Us, k, fsHz) {
  if (1_000_000 % fsHz === 0) return t0Us + k * (1_000_000 / fsHz);
  return t0Us + (k * 1_000_000) / fsHz;
}

function blockDigest(raw) {
  // cheap deterministic content digest (raw arrays + t0 + count)
  let h = 2166136261;
  const mix = (v) => {
    h ^= v | 0;
    h = Math.imul(h, 16777619) >>> 0;
  };
  mix(raw.t0_us);
  mix(raw.sample_count);
  for (let i = 0; i < Math.min(raw.raw.length, 64); i += 1) mix(raw.raw[i]);
  mix(raw.raw.length);
  return h;
}

function emptyResult(code = "empty") {
  return {
    status: code,
    channel_status: {},
    accepted: [],
    gaps: [],
    resets: [],
    coverages: [],
    diagnostics: [],
    error_counter_deltas: {},
  };
}

class ChannelState {
  constructor(channel) {
    this.channel = channel;
    this.fs_hz = null;
    this.stream_seq = 0;
    this.continuity_seq = 0;
    this.stream_id = null;
    this.continuity_id = null;
    this.expected_seq = null;
    this.expected_t0_us = null;
    this.last_t0_us = null;
    this.next_sample_index = 0;
    this.continuity_start_index = 0;
    this.continuity_start_ms = null;
    this.grid_origin_us = null;
    this.coverage_right_ms = null;
    this.coverage_available_at_ms = null;
    this.coverage_available_basis = null;
    this.coverage_sample_count = 0;
    this.warmup_until_ms = null;
    this.seen = new Map(); // seq_start -> {t0_us, count, digest}
    this.pending = new Map(); // seq -> block
    this.accepted_blocks = 0;
    this.accepted_samples = 0;
    this.late = [];
  }
}

export class IngestState {
  constructor({ session_id, device_id = "device:0", config = {}, clock = null } = {}) {
    if (typeof session_id !== "string" || session_id.length === 0) {
      throw new IngestContractError("invalid_session_id", "session_id must be a non-empty string");
    }
    this.session_id = session_id;
    this.device_id = device_id;
    this.config = { ...DEFAULT_INGEST_CONFIG, ...config };
    this.clock = clock;
    if (clock !== null && clock !== undefined) {
      throw new IngestContractError(
        "clock_fit_not_ported",
        "7B shadow ingest supports the identity clock only (A02 ClockFit is not ported)",
      );
    }
    this.clock_segment_seq = 0;
    this.clock_segment_id = `${session_id}:clock:0`;
    this.channels = new Map();
    this.gaps = [];
    this.resets = [];
    this.late_blocks = [];
    this.diagnostics = [];
    this.late_seen = new Set();
    // Common physical source-block identity: one pushBlock call gets one id
    // shared by all channel chunks, including chunks released from pending.
    this._sourceBlockSeq = 0;
    this._sourceBlockIdByCb = new WeakMap();
  }

  _ch(channel) {
    if (!this.channels.has(channel)) this.channels.set(channel, new ChannelState(channel));
    return this.channels.get(channel);
  }

  _allocContinuity(cs) {
    cs.continuity_seq += 1;
    cs.continuity_id = `${this.session_id}:${cs.channel}:c${cs.continuity_seq}`;
    return cs.continuity_id;
  }

  _allocStream(cs) {
    cs.stream_seq += 1;
    cs.stream_id = `${this.session_id}:${cs.channel}:s${cs.stream_seq}`;
    return cs.stream_id;
  }

  currentCoverage(channel) {
    const cs = this.channels.get(channel);
    if (!cs || cs.coverage_right_ms === null) return null;
    return {
      channel,
      stream_id: cs.stream_id,
      clock_segment_id: this.clock_segment_id,
      continuity_id: cs.continuity_id,
      first_sample_index: cs.continuity_start_index,
      sample_count: cs.coverage_sample_count,
      coverage_right_ms: cs.coverage_right_ms,
      available_at_ms: cs.coverage_available_at_ms,
      availability_basis: cs.coverage_available_basis,
    };
  }

  pathWatermark(requiredChannels) {
    const components = {};
    for (const ch of requiredChannels) {
      const cov = this.currentCoverage(ch);
      if (!cov) return null;
      components[ch] = cov;
    }
    if (requiredChannels.length === 0) return null;
    return {
      required_channels: [...requiredChannels],
      watermark_ms: Math.min(...Object.values(components).map((c) => c.coverage_right_ms)),
      available_at_ms: Math.max(...Object.values(components).map((c) => c.available_at_ms)),
      components,
    };
  }

  boxClosure(startMs, endMs, requiredChannels, { asOfMs = null } = {}) {
    if (!(endMs > startMs)) throw new RangeError("box_end_ms must be > box_start_ms");
    const chs = [...requiredChannels];
    const pw = this.pathWatermark(chs);
    if (pw === null) {
      return { box_start_ms: startMs, box_end_ms: endMs, closed: false, reason: "missing_coverage", watermark_ms: null, available_at_ms: null, required_channels: chs, as_of_ms: asOfMs };
    }
    if (asOfMs !== null && pw.available_at_ms > asOfMs) {
      return { box_start_ms: startMs, box_end_ms: endMs, closed: false, reason: "not_yet_visible", watermark_ms: pw.watermark_ms, available_at_ms: pw.available_at_ms, required_channels: chs, as_of_ms: asOfMs };
    }
    if (pw.watermark_ms + 1e-9 < endMs) {
      return { box_start_ms: startMs, box_end_ms: endMs, closed: false, reason: "watermark_below_box_end", watermark_ms: pw.watermark_ms, available_at_ms: pw.available_at_ms, required_channels: chs, as_of_ms: asOfMs };
    }
    for (const ch of chs) {
      const cs = this.channels.get(ch);
      if (!cs || cs.continuity_start_ms === null) {
        return { box_start_ms: startMs, box_end_ms: endMs, closed: false, reason: "missing_coverage", watermark_ms: pw.watermark_ms, available_at_ms: pw.available_at_ms, required_channels: chs, as_of_ms: asOfMs };
      }
      if (cs.continuity_start_ms > startMs + 1e-9) {
        return { box_start_ms: startMs, box_end_ms: endMs, closed: false, reason: "residual_box", watermark_ms: pw.watermark_ms, available_at_ms: pw.available_at_ms, required_channels: chs, as_of_ms: asOfMs };
      }
    }
    return { box_start_ms: startMs, box_end_ms: endMs, closed: true, reason: "closed", watermark_ms: pw.watermark_ms, available_at_ms: pw.available_at_ms, required_channels: chs, as_of_ms: asOfMs };
  }

  _accept(cs, cb, arrivalMs, acc, statusLabel = "accepted") {
    const count = cb.sample_count;
    const fs = cb.fs_hz;
    if (cs.fs_hz === null) cs.fs_hz = fs;
    if (cb.fs_hz !== cs.fs_hz) {
      throw new IngestContractError("fs_mismatch", `${cs.channel}: cannot accept fs ${cb.fs_hz} into ${cs.fs_hz}`);
    }
    const tDevice = new Array(count);
    const tSession = new Array(count);
    for (let k = 0; k < count; k += 1) {
      tDevice[k] = sampleTimeUs(cb.t0_us, k, fs);
      tSession[k] = tDevice[k] / 1000.0; // identity ClockFit.map_time
    }
    const warmup = new Array(count);
    for (let k = 0; k < count; k += 1) {
      warmup[k] = cs.warmup_until_ms !== null && tSession[k] < cs.warmup_until_ms;
    }
    const startIndex = cs.next_sample_index;
    // REPAIR-1 (S4): rebuild the coverage grid from this accepted block's own
    // t0 (not a stale grid origin) after a clock jump / gap.  boundary =
    // t0 + N*1e6/fs = coverage right, never the last sample or arrival time.
    cs.grid_origin_us = cb.t0_us - startIndex * (1_000_000 / fs);
    const boundaryUs = cb.t0_us + (count * 1_000_000) / fs;
    const coverageRight = boundaryUs / 1000.0;
    let available;
    let basis;
    if (arrivalMs !== null && arrivalMs !== undefined && arrivalMs >= coverageRight) {
      available = Number(arrivalMs);
      basis = "arrival_ms";
    } else if (arrivalMs !== null && arrivalMs !== undefined) {
      available = coverageRight;
      basis = "coverage_right_floor";
    } else {
      available = coverageRight;
      basis = "coverage_right_assumed";
    }
    cs.next_sample_index = startIndex + count;
    cs.coverage_sample_count = cs.next_sample_index - cs.continuity_start_index;
    cs.coverage_right_ms = coverageRight;
    cs.coverage_available_at_ms = available;
    cs.coverage_available_basis = basis;
    const chunk = {
      channel: cs.channel,
      stream_id: cs.stream_id,
      clock_segment_id: this.clock_segment_id,
      continuity_id: cs.continuity_id,
      source_block_id: this._sourceBlockIdByCb.get(cb) ?? null,
      seq_start: cb.seq_start ?? cb.seqStart,
      sample_count: count,
      fs_hz: fs,
      t0_us: cb.t0_us,
      sample_index_start: startIndex,
      t_device_us: tDevice,
      t_session_ms: tSession,
      values: cb.values,
      raw: cb.raw,
      axes: cb.axes,
      units: cb.units,
      warmup,
      coverage_right_ms: coverageRight,
      available_at_ms: available,
      arrival_ms: arrivalMs ?? null,
    };
    acc.accepted.push(chunk);
    acc.coverages.push(this.currentCoverage(cs.channel));
    acc.channel_status[cs.channel] = statusLabel;
    cs.expected_seq = u32((cb.seq_start ?? 0) + count);
    cs.expected_t0_us = sampleTimeUs(cb.t0_us, count, fs);
    cs.last_t0_us = cb.t0_us;
    cs.coverage_available_ms = available;
    cs.accepted_blocks += 1;
    cs.accepted_samples += count;
    cs.seen.set(cb.seq_start, { t0_us: cb.t0_us, count, digest: blockDigest(cb) });
  }

  _startContinuity(cs, startMs, startIndex) {
    this._allocStream(cs);
    this._allocContinuity(cs);
    cs.continuity_start_index = startIndex;
    cs.continuity_start_ms = startMs;
    cs.coverage_right_ms = null;
    cs.coverage_available_at_ms = null;
    cs.warmup_until_ms = startMs + this.config.warmup_ms;
    cs.next_sample_index = startIndex;
    cs.coverage_sample_count = 0;
  }

  _rotateContinuityOnly(cs, startMs, startIndex) {
    this._allocContinuity(cs);
    cs.continuity_start_index = startIndex;
    cs.continuity_start_ms = startMs;
    cs.coverage_right_ms = null;
    cs.coverage_available_at_ms = null;
    cs.coverage_available_basis = null;
    cs.warmup_until_ms = startMs + this.config.warmup_ms;
    cs.next_sample_index = startIndex;
    cs.coverage_sample_count = 0;
  }

  _gapAndContinue(cs, pendingSeq, cb, arrivalMs, acc) {
    // confirm the missing range [expected_seq, pendingSeq) as a gap: new continuity,
    // warmup rest, never fill the gap. Stream id is kept (A02 does the same).
    const missingSamples = u32(pendingSeq - cs.expected_seq);
    const gapStartIndex = cs.next_sample_index;
    const gapEndIndex = gapStartIndex + missingSamples;
    const startMs = cs.continuity_start_ms === null ? 0 : cs.continuity_start_ms;
    const oldContinuity = cs.continuity_id;
    // REPAIR-1 (S4): the recovered continuity starts at the *actually received*
    // block's first sample time (not the missing interval's nominal end), so a
    // pre-gap box can never be reported closed from the new continuity.
    const recoverStartMs = cb.t0_us / 1000.0;
    this._rotateContinuityOnly(cs, recoverStartMs, gapEndIndex);
    const newContinuity = cs.continuity_id;
    // S4c: sample indices are an index-space concept; start_ms/end_ms are the
    // session-time interval of the missing samples.  When the whole stream is
    // offset (t0 != 0) the old index*period formula reported the wrong times.
    const periodMs = 1000 / cs.fs_hz;
    const gapStartMs = cs.expected_t0_us !== null ? cs.expected_t0_us / 1000.0 : gapStartIndex * periodMs;
    const gapEndMs = gapStartMs + missingSamples * periodMs;
    const g = {
      channel: cs.channel,
      stream_id: cs.stream_id,
      clock_segment_id: this.clock_segment_id,
      continuity_id: oldContinuity,
      next_continuity_id: newContinuity,
      start_ms: gapStartMs,
      end_ms: gapEndMs,
      start_sample_index: gapStartIndex,
      end_sample_index: gapEndIndex,
      reason: "packet_loss",
      confirmed: true,
    };
    acc.gaps.push(g);
    this.gaps.push(g);
    acc.channel_status[cs.channel] = "accepted_after_gap";
    this._accept(cs, cb, arrivalMs, acc, "accepted_after_gap");
  }

  _ingestChannel(cs, cb, arrivalMs, acc) {
    // initial accept
    if (cs.expected_seq === null) {
      // initial stream or after an explicit reset: keep the global sample index
      // grid (A02 continues sample_index_start across continuities).
      const startIdx = cs.next_sample_index === null ? 0 : cs.next_sample_index;
      this._startContinuity(cs, cb.t0_us / 1000.0, startIdx);
      this._accept(cs, cb, arrivalMs, acc);
      this._drainPending(cs, arrivalMs, acc);
      return;
    }
    const delta = signedSeqDelta(cb.seq_start, cs.expected_seq);
    if (delta === 0) {
      // t0 may jump beyond tolerance after a seq-contiguous block: new continuity
      const jump = cs.expected_t0_us !== null && Math.abs(cb.t0_us - cs.expected_t0_us) > this.config.t0_tolerance_us;
      if (jump) {
        // time jump: new stream/continuity (same clock segment), warmup
        this._startContinuity(cs, cb.t0_us / 1000.0, cs.next_sample_index);
        acc.channel_status[cs.channel] = "accepted_after_gap";
        this._accept(cs, cb, arrivalMs, acc, "accepted_after_gap");
      } else {
        this._accept(cs, cb, arrivalMs, acc);
      }
      this._drainPending(cs, arrivalMs, acc);
      return;
    }
    if (delta > 0) {
      cs.pending.set(cb.seq_start, cb);
      acc.channel_status[cs.channel] = "buffered_out_of_order";
      acc.diagnostics.push(`out_of_order_buffered:${cs.channel}:${cb.seq_start}>${cs.expected_seq}`);
      this.diagnostics.push(`out_of_order_buffered:${cs.channel}:${cb.seq_start}>${cs.expected_seq}`);
      if (cs.pending.size >= this.config.reorder_window_blocks) {
        this._releaseOnePending(cs, arrivalMs, acc);
      }
      return;
    }
    // delta < 0: older block. exact duplicate -> duplicate; otherwise late backfill
    const seen = cs.seen.get(cb.seq_start);
    if (seen && seen.t0_us === cb.t0_us && seen.count === cb.sample_count && seen.digest === blockDigest(cb)) {
      acc.channel_status[cs.channel] = "duplicate";
      return;
    }
    acc.channel_status[cs.channel] = "late_backfill";
    const key = `${cs.channel}:${cb.seq_start}:${cb.sample_count}`;
    if (!this.late_seen.has(key)) {
      this.late_seen.add(key);
      this.late_blocks.push({ channel: cs.channel, seq_start: cb.seq_start, t0_us: cb.t0_us, sample_count: cb.sample_count, reason: "late_backfill" });
    }
  }

  /** Pick the pending block nearest ahead of expected_seq in u32 modular
   * distance.  Raw Math.min is wrong across a wrap: 0 can be newer than near-2^32.
   * Entries behind expected (stale/late/unresolvable direction) are discarded
   * with an explicit diagnostic, never turned into a giant positive gap. */
  _nearestPendingSeq(cs, acc) {
    if (cs.expected_seq === null) return null;
    const exp = u32(cs.expected_seq);
    let best = null;
    let bestDist = null;
    for (const seq of Array.from(cs.pending.keys())) {
      const raw = (u32(seq) - exp) >>> 0;
      if (raw === 0) return seq; // already the expected block (no gap)
      if (raw === 0x80000000) {
        const msg = `pending_discarded:${cs.channel}:${seq}:ambiguous_direction`;
        this.diagnostics.push(msg);
        if (acc) acc.diagnostics.push(msg);
        cs.pending.delete(seq);
        continue;
      }
      if (raw < 0x80000000) {
        if (best === null || raw < bestDist) { best = seq; bestDist = raw; }
      } else {
        const msg = `pending_discarded:${cs.channel}:${seq}:behind_expected`;
        this.diagnostics.push(msg);
        if (acc) acc.diagnostics.push(msg);
        cs.pending.delete(seq);
      }
    }
    return best;
  }

  _releaseOnePending(cs, arrivalMs, acc) {
    const pendingSeq = this._nearestPendingSeq(cs, acc);
    if (pendingSeq === null) return false;
    const nextBlock = cs.pending.get(pendingSeq);
    cs.pending.delete(pendingSeq);
    if (pendingSeq === cs.expected_seq) {
      acc.channel_status[cs.channel] = "accepted_from_pending";
      const msg = `out_of_order_filled:${cs.channel}:${pendingSeq}`;
      acc.diagnostics.push(msg);
      this.diagnostics.push(msg);
      this._accept(cs, nextBlock, arrivalMs, acc, "accepted_from_pending");
    } else {
      this._gapAndContinue(cs, pendingSeq, nextBlock, arrivalMs, acc);
    }
    this._drainPending(cs, arrivalMs, acc);
    return true;
  }

  _drainPending(cs, arrivalMs, acc) {
    for (;;) {
      if (cs.expected_seq === null) return;
      const key = cs.expected_seq;
      if (!cs.pending.has(key)) return;
      const cb = cs.pending.get(key);
      cs.pending.delete(key);
      acc.diagnostics.push(`out_of_order_filled:${cs.channel}:${key}`);
      this.diagnostics.push(`out_of_order_filled:${cs.channel}:${key}`);
      // S4a: a queued block must pass the same clock-jump check as a block
      // arriving in order.  Otherwise a delayed block with a later t0 would be
      // stitched onto the old grid and a no-sample interval could look closed.
      const jump = cs.expected_t0_us !== null && Math.abs(cb.t0_us - cs.expected_t0_us) > this.config.t0_tolerance_us;
      if (jump) {
        this._startContinuity(cs, cb.t0_us / 1000.0, cs.next_sample_index);
        acc.channel_status[cs.channel] = "accepted_after_gap";
        this._accept(cs, cb, arrivalMs, acc, "accepted_after_gap");
      } else {
        this._accept(cs, cb, arrivalMs, acc, "accepted_from_pending");
      }
    }
  }

  pushBlock(block, { arrival_ms = null, session_id = null } = {}) {
    if (session_id !== null && session_id !== this.session_id) {
      const r = emptyResult("session_mismatch");
      r.channel_status = {};
      return r;
    }
    if (block == null || typeof block !== "object" || !block.channels) {
      throw new IngestContractError("invalid_block", "pushBlock expects a decoded SMB1 block");
    }
    const acc = emptyResult("empty");
    const sourceBlockId = ++this._sourceBlockSeq;
    let any = false;
    for (const ch of ["emg", "imu", "flex"]) {
      const cb = block.channels[ch];
      if (!cb) continue;
      any = true;
      this._sourceBlockIdByCb.set(cb, sourceBlockId);
      const cs = this._ch(ch);
      this._ingestChannel(cs, cb, arrival_ms, acc);
    }
    if (!any) {
      acc.status = "empty";
      return acc;
    }
    const statuses = Object.values(acc.channel_status);
    if (statuses.every((s) => s === "duplicate")) acc.status = "duplicate";
    else if (statuses.some((s) => s === "accepted" || s === "accepted_after_gap" || s === "accepted_from_pending")) acc.status = "accepted";
    else if (statuses.includes("buffered_out_of_order")) acc.status = "buffered_out_of_order";
    else if (statuses.includes("late_backfill")) acc.status = "late_backfill";
    else acc.status = statuses[0] || "empty";
    return acc;
  }

  expirePending(nowMs = null) {
    const acc = emptyResult("accepted");
    for (const cs of this.channels.values()) {
      if (cs.pending.size === 0) continue;
      this._releaseOnePending(cs, nowMs, acc);
    }
    if (acc.accepted.length === 0) acc.status = "empty";
    return acc;
  }

  resetStream(reason = "stream_end") {
    for (const cs of this.channels.values()) {
      const atMs = cs.coverage_right_ms ?? (cs.last_t0_us === null ? 0 : cs.last_t0_us / 1000.0);
      cs.pending.clear();
      const oldContinuity = cs.continuity_id;
      this._rotateContinuityOnly(cs, atMs, cs.next_sample_index);
      this.resets.push({
        channel: cs.channel, reason, at_ms: atMs,
        old_stream_id: cs.stream_id, new_stream_id: cs.stream_id,
        old_continuity_id: oldContinuity, new_continuity_id: cs.continuity_id,
        warmup_until_ms: cs.warmup_until_ms,
      });
      cs.expected_seq = null;
      cs.expected_t0_us = null;
      cs.last_t0_us = null;
    }
    return this.resets.slice();
  }

  switchSession(newSessionId) {
    if (typeof newSessionId !== "string" || newSessionId.length === 0) {
      throw new IngestContractError("invalid_session_id", "new session id must be a non-empty string");
    }
    this.session_id = newSessionId;
    this.clock_segment_id = `${newSessionId}:clock:0`;
    this.channels = new Map();
    this.gaps = [];
    this.resets = [];
    this.late_blocks = [];
    this.late_seen = new Set();
    this.diagnostics = [];
    return { session_id: newSessionId };
  }

  snapshot() {
    return {
      session_id: this.session_id,
      clock_segment_id: this.clock_segment_id,
      channels: [...this.channels.keys()],
      watermark_emg_imu: this.pathWatermark(["emg", "imu"])?.watermark_ms ?? null,
      watermark_emg_imu_flex: this.pathWatermark(["emg", "imu", "flex"])?.watermark_ms ?? null,
      coverage: Object.fromEntries(["emg", "imu", "flex"].map((c) => [c, this.currentCoverage(c)])),
      n_gaps: this.gaps.length,
      n_late_blocks: this.late_blocks.length,
      n_pending: Object.fromEntries([...this.channels].map(([c, cs]) => [c, cs.pending.size])),
    };
  }
}
