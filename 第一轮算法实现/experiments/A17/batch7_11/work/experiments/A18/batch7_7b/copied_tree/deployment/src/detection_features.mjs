// A17 7A · Node port of A08 causal_streaming base features + trailing-5-bin
// window assembly (smartmuscle/detection/features.py, A08-B3-R1).
// Only already-closed bins are used: offsets -8,-6,-4,-2,0; no future bins.

import { FeatureInputError } from "./errors.mjs";
import { medianSorted } from "./whole_session.mjs";

export const CAUSAL_OFFSETS = [-8, -6, -4, -2, 0];
export const REST_BINS = 50;
export const REST_FLEX_RAW_POINTS = 250;
export const SAMPLES_PER_BIN = { emg: 50, imu: 10, flex: 5 };
export const BASE_DIMS = { emg: 2, imu: 7, flex: 2 };
export const MODE_COMPONENTS = {
  emg: ["emg"],
  imu: ["imu"],
  flex: ["flex"],
  emg_imu: ["emg", "imu"],
  emg_flex: ["emg", "flex"],
  imu_flex: ["imu", "flex"],
  emg_imu_flex: ["emg", "imu", "flex"],
};
export const MODES = ["emg", "imu", "flex", "emg_imu", "emg_flex", "imu_flex", "emg_imu_flex"];

export const BASE_FEATURES = {
  emg: [
    ["emg_log1p_rms_uv", "log1p(uV)"],
    ["emg_log_ratio_to_rest", "1"],
  ],
  imu: [
    ["imu_log1p_gyro_norm_deg_s", "log1p(deg/s)"],
    ["imu_gx_mean_rad_s", "rad/s"],
    ["imu_gy_mean_rad_s", "rad/s"],
    ["imu_gz_mean_rad_s", "rad/s"],
    ["imu_ax_rest_centered_m_s2", "m/s^2"],
    ["imu_ay_rest_centered_m_s2", "m/s^2"],
    ["imu_az_rest_centered_m_s2", "m/s^2"],
  ],
  flex: [
    ["flex_delta_scaled_adc", "ADC/100000"],
    ["flex_delta_diff_scaled_adc", "ADC/100000"],
  ],
};

/** The exact A08 feature-name order for a mode (matches the frozen model card). */
export function expectedFeatureNames(mode) {
  const components = MODE_COMPONENTS[mode];
  if (!components) throw new FeatureInputError("unknown_mode", `unknown mode ${mode}`);
  const names = [];
  const units = [];
  for (const modality of components) {
    for (const off of CAUSAL_OFFSETS) {
      const tag = `[offset=${off >= 0 ? "+" : ""}${off}bin]`;
      for (const [baseName, unit] of BASE_FEATURES[modality]) {
        names.push(baseName + tag);
        units.push(unit);
      }
    }
  }
  return { names, units };
}

function finiteArray(value, name) {
  let arr;
  try {
    arr = Float64Array.from(value, (x) => Number(x));
  } catch {
    throw new FeatureInputError("invalid_shape", `${name} is not numeric`);
  }
  for (let i = 0; i < arr.length; i += 1) {
    if (!Number.isFinite(arr[i])) {
      throw new FeatureInputError("non_finite", `${name} contains NaN/Inf`);
    }
  }
  return arr;
}

function imuRawAt(rawImu, nBins) {
  // returns a flat Float64Array of length nBins*10*9 (or 6, normalised to 9 with zeros? no)
  if (!Array.isArray(rawImu) && !ArrayBuffer.isView(rawImu)) {
    throw new FeatureInputError("invalid_imu_shape", "imu must be an array");
  }
  const out = new Float64Array(nBins * 10 * 9);
  const first = rawImu[0];
  if (Array.isArray(first) && Array.isArray(first[0])) {
    // (nBins, 10, axes)
    if (rawImu.length !== nBins) throw new FeatureInputError("bin_count_mismatch", "imu bins != emg bins");
    for (let b = 0; b < nBins; b += 1) {
      const bin = rawImu[b];
      if (bin.length !== 10) throw new FeatureInputError("invalid_imu_shape", `imu bin ${b} has ${bin.length} samples`);
      for (let j = 0; j < 10; j += 1) {
        const row = bin[j];
        if (row.length !== 9 && row.length !== 6) {
          throw new FeatureInputError("invalid_imu_shape", `imu point needs 6 or 9 axes`);
        }
        for (let a = 0; a < 6; a += 1) out[(b * 10 + j) * 9 + a] = Number(row[a]);
      }
    }
  } else {
    // (nBins*10, 6|9)
    if (rawImu.length !== nBins * 10) {
      throw new FeatureInputError("invalid_imu_shape", `imu points ${rawImu.length} != ${nBins * 10}`);
    }
    for (let p = 0; p < nBins * 10; p += 1) {
      const row = rawImu[p];
      if (!row || (row.length !== 9 && row.length !== 6)) {
        throw new FeatureInputError("invalid_imu_shape", `imu point ${p} needs 6 or 9 axes`);
      }
      for (let a = 0; a < 6; a += 1) out[p * 9 + a] = Number(row[a]);
    }
  }
  for (let i = 0; i < out.length; i += 1) {
    if (!Number.isFinite(out[i])) throw new FeatureInputError("non_finite", "IMU contains NaN/Inf");
  }
  return out;
}

/**
 * Build base features (11 columns total: emg 2, imu 7, flex 2) + rest reference.
 * @param {{emg:ArrayLike<number>, imu:Array, flex:ArrayLike<number>}} raw
 */
export function buildBaseFeatures(raw) {
  if (!raw) throw new FeatureInputError("missing_modalities", "raw input missing");
  if (raw.emg == null) throw new FeatureInputError("missing_modality", "streams lack emg");
  if (raw.imu == null) throw new FeatureInputError("missing_modality", "streams lack imu");
  if (raw.flex == null) throw new FeatureInputError("missing_modality", "streams lack flex");
  const emg = finiteArray(raw.emg, "emg");
  const flex = finiteArray(raw.flex, "flex");
  if (emg.length % SAMPLES_PER_BIN.emg !== 0) {
    throw new FeatureInputError("incomplete_grid", "EMG length not divisible by 50");
  }
  const nBins = emg.length / SAMPLES_PER_BIN.emg;
  if (flex.length % SAMPLES_PER_BIN.flex !== 0) {
    throw new FeatureInputError("incomplete_grid", "FLEX length not divisible by 5");
  }
  if (flex.length / SAMPLES_PER_BIN.flex !== nBins) {
    throw new FeatureInputError("bin_count_mismatch", "FLEX bins != EMG bins");
  }
  if (nBins < REST_BINS) {
    throw new FeatureInputError("rest_window_incomplete", `need >= ${REST_BINS} bins, got ${nBins}`);
  }
  const imu = imuRawAt(raw.imu, nBins);

  // ---- EMG: per-bin RMS, log1p(rms), log((1+rms)/(1+rest_median)) ----
  const emgRms = new Float64Array(nBins);
  for (let b = 0; b < nBins; b += 1) {
    let s = 0;
    for (let i = 0; i < 50; i += 1) {
      const x = emg[b * 50 + i];
      s += x * x;
    }
    emgRms[b] = Math.sqrt(s / 50);
  }
  const emgSorted = Array.from(emgRms.subarray(0, REST_BINS)).sort((a, b) => a - b);
  const emgRest = medianSorted(emgSorted);
  const emgBase = new Float64Array(nBins * 2);
  for (let b = 0; b < nBins; b += 1) {
    emgBase[b * 2] = Math.log1p(emgRms[b]);
    emgBase[b * 2 + 1] = Math.log((1.0 + emgRms[b]) / (1.0 + emgRest));
  }

  // ---- IMU: pre-rest 7 columns, then subtract per-axis rest accel medians ----
  const imuBase = new Float64Array(nBins * 7);
  const accMean = new Float64Array(nBins * 3);
  for (let b = 0; b < nBins; b += 1) {
    let normSum = 0;
    let gx = 0;
    let gy = 0;
    let gz = 0;
    let ax = 0;
    let ay = 0;
    let az = 0;
    for (let j = 0; j < 10; j += 1) {
      const p = (b * 10 + j) * 9;
      const a0 = imu[p];
      const a1 = imu[p + 1];
      const a2 = imu[p + 2];
      const g0 = imu[p + 3];
      const g1 = imu[p + 4];
      const g2 = imu[p + 5];
      normSum += Math.sqrt(g0 * g0 + g1 * g1 + g2 * g2);
      gx += g0;
      gy += g1;
      gz += g2;
      ax += a0;
      ay += a1;
      az += a2;
    }
    const gyroDeg = (normSum / 10) * (180.0 / Math.PI);
    const gxm = gx / 10;
    const gym = gy / 10;
    const gzm = gz / 10;
    const axm = ax / 10;
    const aym = ay / 10;
    const azm = az / 10;
    accMean[b * 3] = axm;
    accMean[b * 3 + 1] = aym;
    accMean[b * 3 + 2] = azm;
    imuBase[b * 7] = Math.log1p(gyroDeg);
    imuBase[b * 7 + 1] = gxm;
    imuBase[b * 7 + 2] = gym;
    imuBase[b * 7 + 3] = gzm;
    imuBase[b * 7 + 4] = axm;
    imuBase[b * 7 + 5] = aym;
    imuBase[b * 7 + 6] = azm;
  }
  const restAcc = [];
  for (let axis = 0; axis < 3; axis += 1) {
    const vals = [];
    for (let b = 0; b < REST_BINS; b += 1) vals.push(accMean[b * 3 + axis]);
    vals.sort((a, b) => a - b);
    restAcc.push(medianSorted(vals));
  }
  for (let b = 0; b < nBins; b += 1) {
    imuBase[b * 7 + 4] -= restAcc[0];
    imuBase[b * 7 + 5] -= restAcc[1];
    imuBase[b * 7 + 6] -= restAcc[2];
  }

  // ---- FLEX: bin means, rest = median of first 250 raw points, delta/100000 ----
  const flexBase = new Float64Array(nBins * 2);
  const flexMeans = new Float64Array(nBins);
  for (let b = 0; b < nBins; b += 1) {
    let s = 0;
    for (let i = 0; i < 5; i += 1) s += flex[b * 5 + i];
    flexMeans[b] = s / 5;
  }
  const flexRestSorted = Array.from(flex.subarray(0, REST_FLEX_RAW_POINTS)).sort((a, b) => a - b);
  const flexRest = medianSorted(flexRestSorted);
  let prev = null;
  for (let b = 0; b < nBins; b += 1) {
    const scaled = (flexMeans[b] - flexRest) / 100000.0;
    flexBase[b * 2] = scaled;
    flexBase[b * 2 + 1] = prev === null ? 0.0 : scaled - prev;
    prev = scaled;
  }

  return {
    n_bins: nBins,
    base: { emg: emgBase, imu: imuBase, flex: flexBase },
    rest_reference: {
      emg_rms_median_uv: emgRest,
      imu_accel_median_m_s2: restAcc,
      flex_median_adc: flexRest,
      emg_bins: REST_BINS,
      imu_bins: REST_BINS,
      flex_raw_points: REST_FLEX_RAW_POINTS,
    },
  };
}

/**
 * Assemble the causal trailing-5-bin windows in the frozen order and cast to
 * float32... for the WHOLE row after all modalities/offsets are concatenated.
 * @returns {Float32Array[]} one row per bin (Float32Array = already cast)
 */
export function buildCausalWindowFeatures(base, mode) {
  const components = MODE_COMPONENTS[mode];
  if (!components) throw new FeatureInputError("unknown_mode", `unknown mode ${mode}`);
  const n = base.emg.length / 2;
  if (!Number.isInteger(n) || n <= 0) {
    throw new FeatureInputError("empty_features", "no bins to build features");
  }
  // expected dimension and order
  let dim = 0;
  for (const m of components) dim += BASE_DIMS[m] * CAUSAL_OFFSETS.length;
  const rows = [];
  for (let i = 0; i < n; i += 1) rows.push(new Float32Array(dim));
  let col = 0;
  for (const modality of components) {
    const arr = base[modality];
    const d = BASE_DIMS[modality];
    if (arr.length !== n * d) {
      throw new FeatureInputError("invalid_base_shape", `${modality} base shape is not (n,${d})`);
    }
    for (const off of CAUSAL_OFFSETS) {
      for (let i = 0; i < n; i += 1) {
        const src = Math.max(i + off, 0) * d;
        const row = rows[i];
        for (let k = 0; k < d; k += 1) row[col + k] = arr[src + k];
      }
      col += d;
    }
  }
  return rows;
}
