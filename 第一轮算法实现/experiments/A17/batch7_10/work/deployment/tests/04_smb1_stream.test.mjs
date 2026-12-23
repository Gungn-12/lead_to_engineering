// A17 7B · SMB1 decode parity + strict decode errors.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

import {
  decodeLine,
  tryDecodeLine,
  summarizeBlock,
  crc16Ccitt,
  SMB1DecodeError,
} from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const stream = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/fixed_smb1_stream_7b.v1.json"), "utf8"));
const ref = JSON.parse(fs.readFileSync(path.join(E, "experiments/A17/7b/python_reference_7b.v1.json"), "utf8"));
const expected = JSON.parse(fs.readFileSync(path.join(E, "experiments/A00/batch7_prepare/python_expected_outputs.v1.json"), "utf8"));

function sha(buf) {
  return crypto.createHash("sha256").update(buf).digest("hex");
}
function f64(arr) {
  return Buffer.from(new Float64Array(arr).buffer);
}

test("SMB1 decode: the A00 fixed block matches the Python a02_decode node exactly", () => {
  const fixed = JSON.parse(fs.readFileSync(path.join(E, "experiments/A00/batch7_prepare/fixed_replay_input.v1.json"), "utf8"));
  const block = decodeLine(fixed.a02_decode.line);
  const exp = expected.nodes.a02_decode;
  for (const key of ["version", "flags", "counts", "rates_hz", "seq", "t0_us", "spi_errors", "imu_errors",
    "dropped_blocks", "reserved", "mag_valid", "imu_axes", "crc16", "byte_length", "warnings"]) {
    assert.deepEqual(block[key], exp[key], key);
  }
  for (const ch of ["emg", "imu", "flex"]) {
    assert.deepEqual(block.channels[ch], exp.channels[ch], ch);
  }
  assert.equal(exp.crc16, 55110);
  assert.equal(exp.byte_length, 370);
});

test("SMB1 decode parity: all 75 fixed-line summaries and channel value/raw digests equal Python", () => {
  for (let i = 0; i < stream.lines.length; i += 1) {
    const b = decodeLine(stream.lines[i]);
    assert.deepEqual(summarizeBlock(b), ref.decode.summaries[i], `summary ${i}`);
    const h = ref.decode.channel_hashes[i];
    assert.equal(sha(f64(b.channels.emg.values)), h.emg.values_sha256_f64le, `emg values ${i}`);
    assert.equal(sha(f64(b.channels.imu.values)), h.imu.values_sha256_f64le, `imu values ${i}`);
    assert.equal(sha(f64(b.channels.flex.values)), h.flex.values_sha256_f64le, `flex values ${i}`);
    const emgRaw = Buffer.alloc(b.channels.emg.raw.length * 4);
    b.channels.emg.raw.forEach((v, j) => emgRaw.writeInt32LE(v, j * 4));
    assert.equal(sha(emgRaw), h.emg.raw_sha256_i32, `emg raw ${i}`);
    const imuRaw = Buffer.alloc(b.channels.imu.raw.length * 2);
    b.channels.imu.raw.forEach((v, j) => imuRaw.writeInt16LE(v, j * 2));
    assert.equal(sha(imuRaw), h.imu.raw_sha256_i16, `imu raw ${i}`);
  }
});

test("SMB1 crc16Ccitt matches the Python/JS-W reference on known data", () => {
  assert.equal(crc16Ccitt(Buffer.from("123456789")), 0x29b1); // CRC16-CCITT check value
  assert.equal(crc16Ccitt(Buffer.from("SMB1")), 0x7807); // cross-checked with smartmuscle.acquisition.protocol.crc16_ccitt
});

test("SMB1 strict decode errors: prefix, base64, version, CRC, length", () => {
  const good = stream.lines[0];
  const raw = Buffer.from(good.slice(5), "base64");

  assert.throws(() => decodeLine(""), (e) => e instanceof SMB1DecodeError && e.code === "empty_line");
  assert.throws(() => decodeLine("SMB2:" + good.slice(5)), (e) => e.code === "bad_prefix");
  assert.throws(() => decodeLine("SMB1:"), (e) => e.code === "empty_payload");
  assert.throws(() => decodeLine("SMB1:not-base64!!"), (e) => e.code === "bad_base64");

  const v = Buffer.from(raw);
  v[0] = 2;
  assert.throws(() => decodeLine("SMB1:" + v.toString("base64")), (e) => e.code === "unsupported_version");

  const crc = Buffer.from(raw);
  crc[crc.length - 1] ^= 0x01;
  assert.throws(() => decodeLine("SMB1:" + crc.toString("base64")), (e) => e.code === "crc_mismatch");

  assert.throws(() => decodeLine("SMB1:" + raw.subarray(0, 20).toString("base64")), (e) => e.code === "too_short");
  const tooLong = Buffer.concat([raw, Buffer.from([0])]);
  assert.throws(() => decodeLine("SMB1:" + tooLong.toString("base64")), (e) => e.code === "length_mismatch");
});

test("tryDecodeLine returns a no-sample diagnostic instead of throwing", () => {
  const r = tryDecodeLine("SMB1:not-base64!!", 7);
  assert.equal(r.ok, false);
  assert.equal(r.diagnostic.code, "bad_base64");
  assert.equal(r.diagnostic.line_index, 7);
  assert.equal("block" in r, false);
  const ok = tryDecodeLine(stream.lines[0], 0);
  assert.equal(ok.ok, true);
  assert.equal(ok.block.counts.emg, 50);
});
