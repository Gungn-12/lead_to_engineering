// A17 7A · numerics: welch_v04 window rules, FFT self-check, refusal statuses,
// feature-name generator.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  welchV04,
  welchWindowCount,
  hannPeriodic,
  fftRadix2,
  wholeSessionFeatures,
  percentileLinear,
  expectedFeatureNames,
  buildBaseFeatures,
} from "../src/index.mjs";

const E = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

test("welch_v04 window count rule: complete 256-sample windows, step 128", () => {
  assert.equal(welchWindowCount(255), 0);
  assert.equal(welchWindowCount(256), 1);
  assert.equal(welchWindowCount(383), 1);
  assert.equal(welchWindowCount(384), 2);
  assert.equal(welchWindowCount(512), 3);
  assert.equal(welchWindowCount(500), 2);
});

test("periodic Hann: 0.5-0.5*cos(2*pi*i/n), sum of squares = 96 for n=256", () => {
  const w = hannPeriodic(256);
  assert.ok(Math.abs(w[0]) < 1e-15);
  assert.ok(Math.abs(w[128] - 1.0) < 1e-15);
  assert.ok(Math.abs(w[64] - 0.5) < 1e-15);
  let ss = 0;
  for (const v of w) ss += v * v;
  assert.ok(Math.abs(ss - 96.0) < 1e-12);
});

test("radix-2 FFT: delta -> flat spectrum; single cosine -> two symmetric peaks", () => {
  const re = Float64Array.from([1, 0, 0, 0]);
  const im = new Float64Array(4);
  fftRadix2(re, im);
  assert.deepEqual(Array.from(re), [1, 1, 1, 1]);
  assert.ok(Array.from(im).every((v) => Math.abs(v) < 1e-15));
  const n = 64;
  const r2 = new Float64Array(n);
  const i2 = new Float64Array(n);
  for (let k = 0; k < n; k += 1) r2[k] = Math.cos((2 * Math.PI * 5 * k) / n);
  fftRadix2(r2, i2);
  // cosine at bin 5 and n-5 each magnitude n/2
  assert.ok(Math.abs(Math.hypot(r2[5], i2[5]) - n / 2) < 1e-10);
  assert.ok(Math.abs(Math.hypot(r2[n - 5], i2[n - 5]) - n / 2) < 1e-10);
  assert.ok(Math.hypot(r2[3], i2[3]) < 1e-10);
});

test("welch_v04 refusal: window_too_short and zero_power; no silent value", () => {
  const short = welchV04(new Float64Array(200).fill(1.0));
  assert.equal(short.status, "unavailable");
  assert.equal(short.reason, "window_too_short");
  assert.equal(short.n_windows, 0);
  assert.equal(short.mdf_hz, null);
  const zeros = welchV04(new Float64Array(400));
  assert.equal(zeros.status, "unavailable");
  assert.equal(zeros.reason, "zero_power");
  assert.equal(zeros.mdf_hz, null);
  assert.equal(zeros.n_windows, 2); // complete windows were formed; power refused
});

test("welch_v04 available: MDF in band, band ratios sum to 1, n_windows correct", () => {
  const n = 600;
  const x = new Float64Array(n);
  for (let i = 0; i < n; i += 1) x[i] = Math.sin((2 * Math.PI * 80 * i) / 500) + 0.01 * Math.cos(i);
  const r = welchV04(x);
  assert.equal(r.status, "available");
  assert.equal(r.n_windows, 1 + Math.floor((n - 256) / 128));
  assert.ok(r.mdf_hz >= 20 && r.mdf_hz <= 210);
  const sumRatio = r.band_ratios["20_60"] + r.band_ratios["60_120"] + r.band_ratios["120_210"];
  assert.ok(Math.abs(sumRatio - 1.0) < 1e-12);
  assert.ok(Math.abs(r.mdf_hz - r.mnf_hz) < 10); // sanity only; equality not implied
});

test("whole-session refusal for short/out-of-bounds/zero-power input keeps values null", () => {
  const flex = new Array(500).fill(1.0);
  // 200-sample EMG slice -> window_too_short
  const short = wholeSessionFeatures({ emg: new Array(200).fill(1.0), flex }, { start_ms: 0, end_ms: 400 });
  assert.equal(short.status, "unavailable");
  assert.equal(short.reason, "window_too_short");
  assert.equal(short.values, null);
  // out of bounds
  const oob = wholeSessionFeatures({ emg: new Array(5000).fill(1.0), flex }, { start_ms: 12000, end_ms: 13000 });
  assert.equal(oob.status, "unavailable");
  assert.equal(oob.reason, "emg_window_out_of_bounds");
  // zero signal -> welch zero_power before the quarter profiles
  const zero = wholeSessionFeatures({ emg: new Array(5000).fill(0.0), flex }, { start_ms: 1000, end_ms: 2000 });
  assert.equal(zero.status, "unavailable");
  assert.equal(zero.reason, "zero_power");
  assert.equal(zero.values, null);
  // flex baseline needs 250 raw samples -> 200 flex is refused (EMG must have power)
  const emgWithPower = new Array(5000).fill(0).map((_, i) => Math.sin((2 * Math.PI * 80 * i) / 500));
  const flexShort = wholeSessionFeatures(
    { emg: emgWithPower, flex: new Array(200).fill(1.0) },
    { start_ms: 1000, end_ms: 2000 },
  );
  assert.equal(flexShort.status, "unavailable");
  assert.equal(flexShort.reason, "flex_baseline_too_short");
});

test("percentile linear (numpy default) and A08 feature-name generator", () => {
  const p = percentileLinear([0, 1, 2, 3, 4], [10, 50, 90, 100]);
  assert.ok(Math.abs(p[0] - 0.4) < 1e-15);
  assert.equal(p[1], 2);
  assert.ok(Math.abs(p[2] - 3.6) < 1e-15);
  assert.equal(p[3], 4);

  const emgOnly = expectedFeatureNames("emg");
  assert.equal(emgOnly.names.length, 10);
  assert.equal(emgOnly.names[0], "emg_log1p_rms_uv[offset=-8bin]");
  assert.equal(emgOnly.names[1], "emg_log_ratio_to_rest[offset=-8bin]");
  assert.equal(emgOnly.names[8], "emg_log1p_rms_uv[offset=+0bin]");
  assert.deepEqual(emgOnly.units.slice(0, 2), ["log1p(uV)", "1"]);
  const all = expectedFeatureNames("emg_imu_flex");
  assert.equal(all.names.length, 55);
  assert.equal(all.names[0], "emg_log1p_rms_uv[offset=-8bin]");
  assert.equal(all.names[54], "flex_delta_diff_scaled_adc[offset=+0bin]");

  // The bundle manifests' frozen names equal the JS regenerated names for all 7 modes.
  const index = JSON.parse(fs.readFileSync(path.join(E, "models/bundles/bundle_index.json"), "utf8"));
  for (const mode of ["emg", "imu", "flex", "emg_imu", "emg_flex", "imu_flex", "emg_imu_flex"]) {
    const man = JSON.parse(
      fs.readFileSync(path.join(E, "models/bundles", `a08_causal_streaming_${mode}`, "manifest.json"), "utf8"),
    );
    assert.deepEqual(expectedFeatureNames(mode).names, man.feature_spec.names, mode);
    assert.deepEqual(expectedFeatureNames(mode).units, man.feature_spec.units, mode);
  }
});

test("missing modalities are rejected: buildBaseFeatures never zero-fills", () => {
  assert.throws(
    () => buildBaseFeatures({ emg: new Array(550).fill(1.0), flex: new Array(55).fill(1.0) }),
    (e) => e.code === "missing_modality",
  );
  assert.throws(
    () => buildBaseFeatures({ emg: new Array(550).fill(1.0), imu: new Array(550).fill(0).map(() => new Array(9).fill(0)) }),
    (e) => e.code === "missing_modality",
  );
});
