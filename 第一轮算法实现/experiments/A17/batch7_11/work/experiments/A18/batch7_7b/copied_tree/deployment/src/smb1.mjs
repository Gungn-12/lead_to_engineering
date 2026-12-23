// A17 7B · SMB1 v1 line decoder (JS port of A02 `decode_block` /
// W smartmuscle-protocol.js). Pure function, no device or App IO.
// Bit layout follows W/SMB1_PROTOCOL.md; CRC16-CCITT (init 0xFFFF, poly 0x1021).

export const SMB1_PREFIX = "SMB1:";
export const HEADER_BYTES = 48;
export const CRC_BYTES = 2;
export const FLAG_EMG = 1;
export const FLAG_IMU = 2;
export const FLAG_FLEX = 4;
export const FLAG_MAG = 8;
export const KNOWN_FLAGS = FLAG_EMG | FLAG_IMU | FLAG_FLEX | FLAG_MAG;
export const MAX_CHANNEL_SAMPLES = 1000;
export const SUPPORTED_VERSION = 1;

// Physical conversion constants, identical to smartmuscle/acquisition/protocol.py
export const EMG_SCALE_UV_PER_LSB = 400000.0 / 8388607.0;
export const ACCEL_SCALE_M_S2_PER_LSB = 9.80665 / 16384.0;
export const GYRO_SCALE_RAD_S_PER_LSB = Math.PI / (131.0 * 180.0);
export const MAG_SCALE_UT_PER_LSB = 0.15;
export const EMG_UNIT = "uV";
export const FLEX_UNIT = "ADC";
export const IMU_AXIS_NAMES_9 = [
  "ax_m_s2", "ay_m_s2", "az_m_s2", "gx_rad_s", "gy_rad_s", "gz_rad_s",
  "mx_uT", "my_uT", "mz_uT",
];
export const IMU_AXIS_NAMES_6 = IMU_AXIS_NAMES_9.slice(0, 6);
export const IMU_UNITS_9 = [
  "m/s^2", "m/s^2", "m/s^2", "rad/s", "rad/s", "rad/s", "uT", "uT", "uT",
];
export const IMU_UNITS_6 = IMU_UNITS_9.slice(0, 6);
export const CHANNEL_ORDER = ["emg", "imu", "flex"];
export const CHANNEL_FLAGS = { emg: FLAG_EMG, imu: FLAG_IMU, flex: FLAG_FLEX };

export class SMB1DecodeError extends Error {
  constructor(code, message) {
    super(`[${code}] ${message}`);
    this.name = "SMB1DecodeError";
    this.code = code;
  }
}

export function crc16Ccitt(bytes, end = bytes.length) {
  let crc = 0xffff;
  for (let i = 0; i < end; i += 1) {
    crc ^= bytes[i] << 8;
    for (let bit = 0; bit < 8; bit += 1) {
      crc = crc & 0x8000 ? ((crc << 1) ^ 0x1021) & 0xffff : (crc << 1) & 0xffff;
    }
  }
  return crc;
}

/** logical sample time in microseconds: t0_us + k*1e6/fs (exact int for 500/100/50 Hz) */
export function sampleTimeUs(t0Us, k, fsHz) {
  if (fsHz <= 0) throw new Error("fs_hz must be > 0");
  if (1_000_000 % fsHz === 0) return Number(t0Us) + k * (1_000_000 / fsHz);
  return Number(t0Us) + (k * 1_000_000) / fsHz;
}

function preview(text, limit = 96) {
  const buf = Buffer.from(text, "utf8").subarray(0, limit);
  return buf.toString("ascii");
}

function strictBase64(payload) {
  if (!/^[A-Za-z0-9+/]+={0,2}$/.test(payload) || payload.length % 4 !== 0) {
    throw new SMB1DecodeError("bad_base64", "payload is not valid strict base64");
  }
  const buf = Buffer.from(payload, "base64");
  // round-trip check rejects non-canonical trailing bits ("abc=" style)
  if (buf.toString("base64") !== payload) {
    throw new SMB1DecodeError("bad_base64", "payload is not valid strict base64");
  }
  return buf;
}

/**
 * Strict decode of one SMB1 text line.
 * @param {string|Uint8Array} line
 * @returns normalized decoded block (snake_case matching A02 summaries)
 */
export function decodeLine(line) {
  let raw;
  if (typeof line === "string") raw = Buffer.from(line, "utf8");
  else if (line instanceof Uint8Array) raw = Buffer.from(line);
  else throw new TypeError("line must be a string or Uint8Array");

  // Python bytes.strip(): strip ASCII whitespace at both ends
  const stripped = raw.toString("latin1").replace(/^\s+|\s+$/g, "");
  if (stripped.length === 0) throw new SMB1DecodeError("empty_line", "empty SMB1 line");
  if (!stripped.startsWith(SMB1_PREFIX)) {
    throw new SMB1DecodeError("bad_prefix", "line does not start with ASCII 'SMB1:'");
  }
  const payloadText = stripped.slice(SMB1_PREFIX.length).trim();
  if (payloadText.length === 0) throw new SMB1DecodeError("empty_payload", "SMB1 line has no base64 payload");
  const buf = strictBase64(payloadText);

  if (buf.length < HEADER_BYTES + CRC_BYTES) {
    throw new SMB1DecodeError("too_short", `SMB1 binary is ${buf.length} bytes; need at least ${HEADER_BYTES + CRC_BYTES}`);
  }
  const view = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const version = view.getUint8(0);
  const flags = view.getUint8(1);
  const emgCount = view.getUint16(2, true);
  const imuCount = view.getUint16(4, true);
  const flexCount = view.getUint16(6, true);
  const emgFs = view.getUint16(8, true);
  const imuFs = view.getUint16(10, true);
  const flexFs = view.getUint16(12, true);
  const reserved = view.getUint16(14, true);
  const emgSeq = view.getUint32(16, true);
  const imuSeq = view.getUint32(20, true);
  const flexSeq = view.getUint32(24, true);
  const t0Big = view.getBigUint64(28, true); // *_us via BigInt
  if (t0Big > BigInt(Number.MAX_SAFE_INTEGER)) {
    throw new SMB1DecodeError("t0_us_unsafe", "t0_us exceeds Number.MAX_SAFE_INTEGER; keep BigInt at the caller");
  }
  const t0Us = Number(t0Big);
  const spiErrors = view.getUint32(36, true);
  const imuErrors = view.getUint32(40, true);
  const droppedBlocks = view.getUint32(44, true);

  if (version !== SUPPORTED_VERSION) {
    throw new SMB1DecodeError("unsupported_version", `SMB1 version ${version} is not supported (only v1)`);
  }
  const unknownFlags = flags & ~KNOWN_FLAGS;
  if (unknownFlags) {
    throw new SMB1DecodeError("unknown_flag_bits", `SMB1 flags has unknown bits 0x${unknownFlags.toString(16)}`);
  }

  const counts = { emg: emgCount, imu: imuCount, flex: flexCount };
  const ratesHz = { emg: emgFs, imu: imuFs, flex: flexFs };
  const seq = { emg: emgSeq, imu: imuSeq, flex: flexSeq };
  const warnings = [];
  for (const name of CHANNEL_ORDER) {
    const count = counts[name];
    if (count > MAX_CHANNEL_SAMPLES) {
      throw new SMB1DecodeError("sample_count_limit", `${name} sample count ${count} exceeds limit ${MAX_CHANNEL_SAMPLES}`);
    }
    const flagSet = Boolean(flags & CHANNEL_FLAGS[name]);
    if (count > 0 && !flagSet) {
      throw new SMB1DecodeError("flag_count_mismatch", `${name} has ${count} samples but its channel flag is not set`);
    }
    if (count === 0 && flagSet) warnings.push(`flag_without_samples:${name}`);
    if (count > 0 && ratesHz[name] === 0) {
      throw new SMB1DecodeError("zero_sample_rate", `${name} declares ${count} samples but sample rate 0`);
    }
  }
  const imuAxes = flags & FLAG_MAG ? 9 : 6;
  const expectedLength = HEADER_BYTES + emgCount * 4 + imuCount * imuAxes * 2 + flexCount * 4 + CRC_BYTES;
  if (buf.length !== expectedLength) {
    throw new SMB1DecodeError("length_mismatch", `SMB1 length ${buf.length} does not match expected ${expectedLength}`);
  }
  const storedCrc = view.getUint16(buf.length - CRC_BYTES, true);
  const computedCrc = crc16Ccitt(buf, buf.length - CRC_BYTES);
  if (storedCrc !== computedCrc) {
    throw new SMB1DecodeError(
      "crc_mismatch",
      `SMB1 CRC mismatch: stored 0x${storedCrc.toString(16).padStart(4, "0")} != computed 0x${computedCrc.toString(16).padStart(4, "0")}`,
    );
  }
  if (reserved !== 0) warnings.push("reserved_nonzero");

  const channels = {};
  let offset = HEADER_BYTES;
  if (emgCount) {
    const raw = new Array(emgCount);
    const values = new Array(emgCount);
    for (let i = 0; i < emgCount; i += 1, offset += 4) {
      const v = view.getInt32(offset, true);
      raw[i] = v;
      values[i] = v * EMG_SCALE_UV_PER_LSB;
    }
    channels.emg = {
      channel: "emg", seq_start: emgSeq, fs_hz: emgFs, t0_us: t0Us, sample_count: emgCount,
      axes: 1, raw, values, units: [EMG_UNIT],
    };
  }
  if (imuCount) {
    const nRaw = imuCount * imuAxes;
    const raw = new Array(nRaw);
    for (let k = 0; k < nRaw; k += 1, offset += 2) raw[k] = view.getInt16(offset, true);
    const values = [];
    for (let k = 0; k < imuCount; k += 1) {
      const base = k * imuAxes;
      const ax = raw[base];
      const ay = raw[base + 1];
      const az = raw[base + 2];
      const gx = raw[base + 3];
      const gy = raw[base + 4];
      const gz = raw[base + 5];
      values.push(
        ax * ACCEL_SCALE_M_S2_PER_LSB,
        ay * ACCEL_SCALE_M_S2_PER_LSB,
        az * ACCEL_SCALE_M_S2_PER_LSB,
        gx * GYRO_SCALE_RAD_S_PER_LSB,
        gy * GYRO_SCALE_RAD_S_PER_LSB,
        gz * GYRO_SCALE_RAD_S_PER_LSB,
      );
      if (imuAxes === 9) {
        values.push(
          raw[base + 6] * MAG_SCALE_UT_PER_LSB,
          raw[base + 7] * MAG_SCALE_UT_PER_LSB,
          raw[base + 8] * MAG_SCALE_UT_PER_LSB,
        );
      }
    }
    channels.imu = {
      channel: "imu", seq_start: imuSeq, fs_hz: imuFs, t0_us: t0Us, sample_count: imuCount,
      axes: imuAxes, raw, values, units: imuAxes === 9 ? IMU_UNITS_9.slice() : IMU_UNITS_6.slice(),
    };
  }
  if (flexCount) {
    const raw = new Array(flexCount);
    const values = new Array(flexCount);
    for (let i = 0; i < flexCount; i += 1, offset += 4) {
      const v = view.getInt32(offset, true);
      raw[i] = v;
      values[i] = v;
    }
    channels.flex = {
      channel: "flex", seq_start: flexSeq, fs_hz: flexFs, t0_us: t0Us, sample_count: flexCount,
      axes: 1, raw, values, units: [FLEX_UNIT],
    };
  }
  if (offset !== buf.length - CRC_BYTES) {
    throw new SMB1DecodeError("payload_length_mismatch", "decoded payload length mismatch");
  }

  const present = CHANNEL_ORDER.filter((c) => channels[c]);
  const durationsEqual = present.every(
    (c) => counts[c] * ratesHz[present[0]] === counts[present[0]] * ratesHz[c],
  );
  if (!durationsEqual) warnings.push("block_duration_mismatch");

  return {
    version,
    flags,
    counts,
    rates_hz: ratesHz,
    seq,
    t0_us: t0Us,
    spi_errors: spiErrors,
    imu_errors: imuErrors,
    dropped_blocks: droppedBlocks,
    reserved,
    mag_valid: Boolean(flags & FLAG_MAG),
    imu_axes: imuAxes,
    channels,
    crc16: storedCrc,
    byte_length: buf.length,
    warnings,
  };
}

/** Non-throwing wrapper: returns {ok:true, block} or {ok:false, diagnostic}. */
export function tryDecodeLine(line, lineIndex = null) {
  try {
    return { ok: true, block: decodeLine(line) };
  } catch (err) {
    if (!(err instanceof SMB1DecodeError)) throw err;
    const text = typeof line === "string" ? line : Buffer.from(line).toString("utf8");
    return {
      ok: false,
      diagnostic: {
        code: err.code,
        detail: err.message,
        line_index: lineIndex,
        preview: preview(text),
      },
    };
  }
}

/** Mirror Python DecodedBlock.summary() plus version/reserved (used for parity). */
export function summarizeBlock(block) {
  return {
    version: block.version,
    flags: block.flags,
    counts: { ...block.counts },
    rates_hz: { ...block.rates_hz },
    seq: { ...block.seq },
    t0_us: block.t0_us,
    spi_errors: block.spi_errors,
    imu_errors: block.imu_errors,
    dropped_blocks: block.dropped_blocks,
    reserved: block.reserved,
    mag_valid: block.mag_valid,
    imu_axes: block.imu_axes,
    crc16: block.crc16,
    byte_length: block.byte_length,
    warnings: block.warnings.slice(),
  };
}
