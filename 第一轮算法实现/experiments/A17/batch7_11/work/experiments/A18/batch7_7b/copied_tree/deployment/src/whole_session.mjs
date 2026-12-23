// A17 7A · Node port of A07's whole_session_features 14-d provider used by A10.
// The scope is a single effective repetition interval [start_ms, end_ms):
// raw EMG RMS + welch_v04 MDF/band features + FLEX percentile/quarter features.

import { FeatureInputError } from "./errors.mjs";
import { welchV04, WELCH_ENDPOINTS_HZ, WELCH_BAND_NAMES } from "./welch_v04.mjs";

export const WS_NAMES = [
  "emg_rms_uV",
  "emg_mdf_Hz",
  "flex_delta_p10_ADC",
  "flex_delta_p50_ADC",
  "flex_delta_p90_ADC",
  "flex_delta_p100_ADC",
  "emg_rel_mean_q1",
  "emg_rel_mean_q2",
  "emg_rel_mean_q3",
  "emg_rel_mean_q4",
  "flex_rel_mean_q1",
  "flex_rel_mean_q2",
  "flex_rel_mean_q3",
  "flex_rel_mean_q4",
];
export const WS_UNITS = ["uV", "Hz", "ADC", "ADC", "ADC", "ADC", "1", "1", "1", "1", "1", "1", "1", "1"];
export const WHOLE_SESSION_PROFILE = "EMG_FLEX_WS";
export const WHOLE_SESSION_FEATURE_ID = "a10_emg_flex_lr_14d_whole_session";
export const WHOLE_SESSION_FEATURE_VERSION = "2.0.0+welch-v04";
export const RELATIVE_DENOM_EPS = 1e-8;
export const FLEX_BASELINE_SAMPLES = 250;
export const EMG_BIN_SAMPLES = 10;
export const BIN_MS = 20.0;

export const WHOLE_SESSION_FEATURE_SPEC = {
  profile: WHOLE_SESSION_PROFILE,
  feature_id: WHOLE_SESSION_FEATURE_ID,
  feature_version: WHOLE_SESSION_FEATURE_VERSION,
  feature_scope: "whole_session",
  mdf_profile: "welch_v04",
  branch: "raw",
  sampling_rate_hz: 500.0,
  window_type: "hann_periodic",
  window_samples: 256,
  overlap_samples: 128,
  band_hz: [20.0, 210.0],
  algorithm_version: "welch_v04",
};

function field(obj, key) {
  if (obj == null) return undefined;
  return obj[key];
}

function readChannel(signals, key, stepMs) {
  if (signals == null) return { error: `${key}_signal_unavailable` };
  let value = field(signals, key);
  if (value == null) return { error: `${key}_signal_unavailable` };
  let tMs = null;
  if (typeof value === "object" && !Array.isArray(value) && !ArrayBuffer.isView(value)) {
    tMs = value.t_ms ?? null;
    let found = false;
    for (const k of ["values", "samples", "data"]) {
      if (value[k] !== undefined) {
        value = value[k];
        found = true;
        break;
      }
    }
    if (!found) throw new FeatureInputError("signal_mapping_missing_values", `${key} mapping has no values/samples/data`);
  }
  let arr;
  try {
    arr = Float64Array.from(value, (x) => Number(x));
  } catch {
    throw new FeatureInputError("signal_not_numeric", `${key} must be numeric`);
  }
  if (arr.length === 0) return { error: `empty_${key}_signal` };
  for (let i = 0; i < arr.length; i += 1) {
    if (!Number.isFinite(arr[i])) return { error: "signal_not_finite" };
  }
  if (tMs != null) {
    if (!Array.isArray(tMs) || tMs.length !== arr.length) {
      throw new FeatureInputError("non_native_time_grid", `${key} t_ms length mismatch`);
    }
    for (let i = 0; i < arr.length; i += 1) {
      if (Math.abs(Number(tMs[i]) - i * stepMs) > 1e-6) {
        throw new FeatureInputError("non_native_time_grid", `${key} t_ms must equal 0,${stepMs},...`);
      }
    }
  }
  return { values: arr };
}

export function medianSorted(sorted) {
  const n = sorted.length;
  if (n === 0) return null;
  if (n % 2 === 1) return sorted[(n - 1) >> 1];
  return (sorted[n / 2 - 1] + sorted[n / 2]) / 2;
}

export function median(values) {
  const sorted = Array.from(values, Number).sort((a, b) => a - b);
  return medianSorted(sorted);
}

/** numpy.percentile defaults (method='linear') for the given q values. */
export function percentileLinear(values, qs) {
  const sorted = Array.from(values, Number).sort((a, b) => a - b);
  const n = sorted.length;
  return qs.map((q) => {
    const idx = (q / 100) * (n - 1);
    const lo = Math.floor(idx);
    const hi = Math.ceil(idx);
    if (lo === hi) return sorted[lo];
    const frac = idx - lo;
    return sorted[lo] + frac * (sorted[hi] - sorted[lo]);
  });
}

/** np.array_split(values, 4) -> sizes 13,13,12,12 for length 50. */
export function arraySplit4(values) {
  const n = values.length;
  const size = Math.floor(n / 4);
  const rem = n % 4;
  const parts = [];
  let offset = 0;
  for (let g = 0; g < 4; g += 1) {
    const len = size + (g < rem ? 1 : 0);
    parts.push(values.subarray ? values.subarray(offset, offset + len) : values.slice(offset, offset + len));
    offset += len;
  }
  return parts;
}

export function meanAbs(values) {
  let s = 0;
  for (let i = 0; i < values.length; i += 1) s += Math.abs(values[i]);
  return s / values.length;
}

export function relativeProfile(values) {
  const denom = meanAbs(values);
  return arraySplit4(values).map((part) => {
    let s = 0;
    for (let i = 0; i < part.length; i += 1) s += part[i];
    return s / part.length / (denom + RELATIVE_DENOM_EPS);
  });
}

function unavailable(reason, base, diagnostics = {}) {
  return {
    ...base,
    status: "unavailable",
    reason,
    n_windows: null,
    window_start_ms: null,
    rms_uv: null,
    mav_uv: null,
    mdf_hz: null,
    band_ratios: { "20_60": null, "60_120": null, "120_210": null },
    names: WS_NAMES.slice(),
    units: WS_UNITS.slice(),
    values: null,
    feature_spec: { ...WHOLE_SESSION_FEATURE_SPEC },
    diagnostics,
  };
}

/**
 * @param {{emg: ArrayLike<number>|{values:ArrayLike<number>}, flex: ArrayLike<number>|{values:ArrayLike<number>}}} signals
 * @param {{start_ms:number,end_ms:number,rep_id?:string,set_id?:string,session_id?:string}} rep
 * @returns feature result mapping mirroring smartmuscle.emg_features.whole_session_features
 */
export function wholeSessionFeatures(signals, rep) {
  const startMs = Number(rep?.start_ms);
  const endMs = Number(rep?.end_ms);
  if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || startMs < 0 || !(startMs < endMs)) {
    throw new FeatureInputError(
      "invalid_rep_interval",
      `need finite 0 <= start_ms < end_ms, got [${startMs},${endMs})`,
    );
  }
  const base = {
    session_id: rep?.session_id ?? null,
    set_id: rep?.set_id ?? null,
    rep_id: rep?.rep_id ?? rep?.id ?? null,
    start_ms: startMs,
    end_ms: endMs,
  };

  const emgRead = readChannel(signals, "emg", 2.0);
  if (emgRead.error) return unavailable(emgRead.error, base, {});
  const flexRead = readChannel(signals, "flex", 20.0);
  if (flexRead.error) return unavailable(flexRead.error, base, {});
  const emg = emgRead.values;
  const flex = flexRead.values;
  const nEmg = emg.length;

  const i0 = Math.ceil(startMs / 2.0 - 1e-9);
  const i1 = Math.ceil(endMs / 2.0 - 1e-9);
  if (i0 < 0 || i1 <= i0 || i1 > nEmg) {
    return unavailable("emg_window_out_of_bounds", base, {
      emg_sample_range: [i0, i1],
      emg_samples: nEmg,
    });
  }
  const emgSlice = emg.slice(i0, i1);
  const nSamples = emgSlice.length;
  let rms = 0;
  let mav = 0;
  for (let i = 0; i < nSamples; i += 1) {
    rms += emgSlice[i] * emgSlice[i];
    mav += Math.abs(emgSlice[i]);
  }
  rms = Math.sqrt(rms / nSamples);
  mav = mav / nSamples;

  const spectrum = welchV04(emgSlice);
  const windowStartMs = spectrum.window_start_samples
    ? spectrum.window_start_samples.map((s) => i0 * 2.0 + s * 2.0)
    : [];
  const diagnostics = {
    emg_sample_range: [i0, i1],
    emg_window_start_ms: i0 * 2.0,
    emg_window_end_ms_exclusive: i1 * 2.0,
    emg_window_rule:
      "sample i is in [start,end) iff t_i=i*2ms is in the half-open interval; i0=ceil(start/2), i1=ceil(end/2)",
    mdf_scope: "whole_session (single effective prediction interval [start_ms,end_ms)); never an average of phase MDF",
    mdf_profile: "welch_v04",
    branch: "raw",
    welch_n_windows: spectrum.n_windows,
    welch_window_start_ms: windowStartMs,
    welch_status: spectrum.status,
    welch_reason: spectrum.reason,
  };
  if (spectrum.status !== "available") {
    const out = unavailable(spectrum.reason || "welch_unavailable", base, diagnostics);
    out.n_samples = nSamples;
    out.n_windows = spectrum.n_windows;
    out.rms_uv = rms;
    out.mav_uv = mav;
    return out;
  }

  // FLEX baseline uses the first 250 raw ADC points of the whole native stream.
  if (flex.length < FLEX_BASELINE_SAMPLES) {
    diagnostics.n_flex_samples = flex.length;
    return unavailable("flex_baseline_too_short", base, diagnostics);
  }
  const lo = Math.ceil(startMs / BIN_MS - 1e-9);
  const hi = Math.floor(endMs / BIN_MS + 1e-9);
  const nBins = hi - lo;
  if (nBins < 1) return unavailable("empty_20ms_window", base, diagnostics);
  if (nBins < 4) {
    return unavailable("too_few_20ms_bins_for_quarters", base, {
      ...diagnostics,
      emg_bin_range: [lo, hi],
      n_20ms_bins: nBins,
    });
  }
  const emgComplete = Math.floor(nEmg / EMG_BIN_SAMPLES);
  if (hi > emgComplete) {
    return unavailable("emg_window_out_of_bounds", base, {
      ...diagnostics,
      emg_bin_range: [lo, hi],
      emg_complete_bins: emgComplete,
    });
  }
  if (hi > flex.length) {
    return unavailable("flex_window_out_of_bounds", base, {
      ...diagnostics,
      emg_bin_range: [lo, hi],
      flex_samples: flex.length,
    });
  }

  const emgBoxRms = new Float64Array(emgComplete);
  for (let b = 0; b < emgComplete; b += 1) {
    let s = 0;
    for (let i = 0; i < EMG_BIN_SAMPLES; i += 1) {
      const x = emg[b * EMG_BIN_SAMPLES + i];
      s += x * x;
    }
    emgBoxRms[b] = Math.sqrt(s / EMG_BIN_SAMPLES);
  }
  const u = emgBoxRms.slice(lo, hi);
  const flexBaseline = median(flex.subarray(0, FLEX_BASELINE_SAMPLES));
  const w = new Float64Array(nBins);
  for (let i = 0; i < nBins; i += 1) w[i] = flex[lo + i] - flexBaseline;
  const absU = meanAbs(u);
  const absW = meanAbs(w);
  diagnostics.emg_bin_range = [lo, hi];
  diagnostics.n_20ms_bins = nBins;
  diagnostics.emg_quarter_samples = arraySplit4(u).map((p) => p.length);
  diagnostics.flex_quarter_samples = arraySplit4(w).map((p) => p.length);
  diagnostics.emg_abs_mean_uV = absU;
  diagnostics.flex_abs_mean_delta_ADC = absW;
  diagnostics.flex_baseline_median_ADC = flexBaseline;
  diagnostics.relative_epsilon = RELATIVE_DENOM_EPS;
  diagnostics.window_start_20ms_ms = lo * BIN_MS;
  diagnostics.flex_baseline_window_samples = [0, FLEX_BASELINE_SAMPLES];
  if (absU < RELATIVE_DENOM_EPS) return unavailable("low_signal_amplitude", base, diagnostics);
  if (absW < RELATIVE_DENOM_EPS) return unavailable("low_signal_amplitude", base, diagnostics);

  const flexP = percentileLinear(w, [10, 50, 90, 100]);
  const emgQ = relativeProfile(u);
  const flexQ = relativeProfile(w);
  const values = [rms, spectrum.mdf_hz, ...flexP, ...emgQ, ...flexQ];
  if (values.length !== WS_NAMES.length) {
    throw new FeatureInputError("internal_dimension_mismatch", "whole-session feature dimension is not 14");
  }
  return {
    ...base,
    status: "available",
    reason: null,
    n_samples: nSamples,
    n_windows: spectrum.n_windows,
    window_start_ms: windowStartMs,
    rms_uv: rms,
    mav_uv: mav,
    mdf_hz: spectrum.mdf_hz,
    band_ratios: { ...spectrum.band_ratios },
    band_powers_uv2: { ...spectrum.band_powers_uv2 },
    total_band_power_uv2: spectrum.total_band_power_uv2,
    names: WS_NAMES.slice(),
    units: WS_UNITS.slice(),
    values,
    feature_spec: { ...WHOLE_SESSION_FEATURE_SPEC },
    diagnostics,
    welch: {
      n_windows: spectrum.n_windows,
      window_start_ms: windowStartMs,
      mdf_hz: spectrum.mdf_hz,
      mnf_hz: spectrum.mnf_hz,
      band_edges_hz: WELCH_ENDPOINTS_HZ.slice(),
      band_names: WELCH_BAND_NAMES.slice(),
    },
  };
}
