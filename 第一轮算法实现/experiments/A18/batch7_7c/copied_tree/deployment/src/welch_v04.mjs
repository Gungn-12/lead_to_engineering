// A17 7A · Node port of A07's welch_v04 spectrum (emg_features/spectrum.py).
// FROZEN definition: 500 Hz native, 256-point periodic Hann, 128-sample step,
// per-window demean, mean one-sided PSD, linear endpoint interpolation at
// [20,60,120,210] Hz, trapezoid integration, linear MDF crossing at half total.

export const WELCH_WINDOW = 256;
export const WELCH_STEP = 128;
export const WELCH_OVERLAP = 128;
export const WELCH_ENDPOINTS_HZ = [20.0, 60.0, 120.0, 210.0];
export const WELCH_BAND_NAMES = ["20_60", "60_120", "120_210"];
export const WELCH_POWER_FLOOR_UV2 = 1e-12;

export function hannPeriodic(n) {
  if (n < 2) throw new Error("Hann length must be >= 2");
  const w = new Float64Array(n);
  for (let i = 0; i < n; i += 1) w[i] = 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / n);
  return w;
}

/** In-place radix-2 complex FFT (length must be a power of two). */
export function fftRadix2(re, im) {
  const n = re.length;
  if (im.length !== n) throw new Error("fft real/imag length mismatch");
  let j = 0;
  for (let i = 1; i < n; i += 1) {
    let bit = n >> 1;
    while (j & bit) {
      j ^= bit;
      bit >>= 1;
    }
    j ^= bit;
    if (i < j) {
      const tr = re[i];
      re[i] = re[j];
      re[j] = tr;
      const ti = im[i];
      im[i] = im[j];
      im[j] = ti;
    }
  }
  for (let len = 2; len <= n; len <<= 1) {
    const half = len >> 1;
    for (let i = 0; i < n; i += len) {
      for (let k = 0; k < half; k += 1) {
        const angle = (-2 * Math.PI * k) / len;
        const wr = Math.cos(angle);
        const wi = Math.sin(angle);
        const ar = i + k;
        const br = ar + half;
        const vr = re[br] * wr - im[br] * wi;
        const vi = re[br] * wi + im[br] * wr;
        re[br] = re[ar] - vr;
        im[br] = im[ar] - vi;
        re[ar] += vr;
        im[ar] += vi;
      }
    }
  }
}

/** Real FFT returning the n/2+1 one-sided complex spectrum (mirrors np.fft.rfft). */
export function rfft(real) {
  const n = real.length;
  const re = Float64Array.from(real);
  const im = new Float64Array(n);
  fftRadix2(re, im);
  return { re: re.slice(0, n / 2 + 1), im: im.slice(0, n / 2 + 1) };
}

export function welchWindowCount(n) {
  return n < WELCH_WINDOW ? 0 : 1 + Math.floor((n - WELCH_WINDOW) / WELCH_STEP);
}

function round12(v) {
  return Math.round(v * 1e12) / 1e12;
}

/** np.interp for a sorted xp (linear, clamps at the ends). */
export function interp(xp, fp, x) {
  if (x <= xp[0]) return fp[0];
  if (x >= xp[xp.length - 1]) return fp[fp.length - 1];
  let lo = 0;
  let hi = xp.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (xp[mid] <= x) lo = mid;
    else hi = mid;
  }
  const t = (x - xp[lo]) / (xp[hi] - xp[lo]);
  return fp[lo] + t * (fp[hi] - fp[lo]);
}

function emptyWelch(n, reason) {
  const freqs = new Array(WELCH_WINDOW / 2 + 1);
  const val = 500.0 / WELCH_WINDOW;
  for (let k = 0; k < freqs.length; k += 1) freqs[k] = k * val;
  return {
    status: "unavailable",
    reason,
    n_samples: n,
    n_windows: 0,
    window_start_samples: [],
    freq_hz: freqs,
    psd_uv2_per_hz: new Array(freqs.length).fill(0),
    mdf_hz: null,
    mnf_hz: null,
    total_band_power_uv2: null,
    band_powers_uv2: { "20_60": null, "60_120": null, "120_210": null },
    band_ratios: { "20_60": null, "60_120": null, "120_210": null },
    integration_grid_hz: null,
    cumulative_band_power_uv2: null,
  };
}

/**
 * @param {ArrayLike<number>} samples raw EMG (uV), 500 Hz native, >= 256 samples
 * @returns welch_v04 spectrum metrics with snake_case field names
 */
export function welchV04(samples) {
  const n = samples.length;
  const count = welchWindowCount(n);
  if (count === 0) return emptyWelch(n, "window_too_short");
  const window = hannPeriodic(WELCH_WINDOW);
  let windowSumSq = 0;
  for (let i = 0; i < WELCH_WINDOW; i += 1) windowSumSq += window[i] * window[i];
  const scale = 1.0 / (500.0 * windowSumSq);
  const psdSum = new Float64Array(WELCH_WINDOW / 2 + 1);
  for (let w = 0; w < count; w += 1) {
    const s = w * WELCH_STEP;
    let mean = 0;
    for (let i = 0; i < WELCH_WINDOW; i += 1) mean += samples[s + i];
    mean /= WELCH_WINDOW;
    const re = new Float64Array(WELCH_WINDOW);
    const im = new Float64Array(WELCH_WINDOW);
    for (let i = 0; i < WELCH_WINDOW; i += 1) {
      re[i] = (samples[s + i] - mean) * window[i];
    }
    fftRadix2(re, im);
    for (let k = 0; k <= WELCH_WINDOW / 2; k += 1) {
      let p = (re[k] * re[k] + im[k] * im[k]) * scale;
      if (k > 0 && k < WELCH_WINDOW / 2) p *= 2.0;
      psdSum[k] += p;
    }
  }
  const nBins = WELCH_WINDOW / 2 + 1;
  const meanPsd = new Array(nBins);
  for (let k = 0; k < nBins; k += 1) meanPsd[k] = psdSum[k] / count;

  // freqs = np.fft.rfftfreq(256, 1.0/500.0)
  const freqs = new Array(nBins);
  const freqStep = 1.0 / (WELCH_WINDOW * (1.0 / 500.0));
  for (let k = 0; k < nBins; k += 1) freqs[k] = k * freqStep;

  // grid = unique(round(concat(freqs in [20,210], [20,60,120,210]), 12))
  const cand = [];
  for (let k = 0; k < nBins; k += 1) {
    if (freqs[k] >= 20 - 1e-12 && freqs[k] <= 210 + 1e-12) cand.push(round12(freqs[k]));
  }
  for (const e of WELCH_ENDPOINTS_HZ) cand.push(round12(e));
  cand.sort((a, b) => a - b);
  const grid = [];
  for (const v of cand) {
    if (grid.length === 0 || grid[grid.length - 1] !== v) grid.push(v);
  }
  const psdGrid = grid.map((g) => interp(freqs, meanPsd, g));
  const cumulative = new Array(grid.length).fill(0);
  for (let i = 0; i + 1 < grid.length; i += 1) {
    const seg = 0.5 * (psdGrid[i + 1] + psdGrid[i]) * (grid[i + 1] - grid[i]);
    cumulative[i + 1] = cumulative[i] + seg;
  }
  const total = cumulative[cumulative.length - 1];
  const base = {
    status: "available",
    reason: null,
    n_samples: n,
    n_windows: count,
    window_start_samples: Array.from({ length: count }, (_, i) => i * WELCH_STEP),
    freq_hz: freqs,
    psd_uv2_per_hz: meanPsd,
    integration_grid_hz: grid,
    cumulative_band_power_uv2: cumulative,
    total_band_power_uv2: total,
  };
  if (!Number.isFinite(total) || total <= 0) {
    return {
      ...base,
      status: "unavailable",
      reason: "zero_power",
      mdf_hz: null,
      mnf_hz: null,
      band_powers_uv2: { "20_60": null, "60_120": null, "120_210": null },
      band_ratios: { "20_60": null, "60_120": null, "120_210": null },
    };
  }
  if (total < WELCH_POWER_FLOOR_UV2) {
    return {
      ...base,
      status: "unavailable",
      reason: "low_power",
      mdf_hz: null,
      mnf_hz: null,
      band_powers_uv2: { "20_60": null, "60_120": null, "120_210": null },
      band_ratios: { "20_60": null, "60_120": null, "120_210": null },
    };
  }
  const bandPowers = {};
  const bandRatios = {};
  for (let i = 0; i < WELCH_BAND_NAMES.length; i += 1) {
    const a = WELCH_ENDPOINTS_HZ[i];
    const b = WELCH_ENDPOINTS_HZ[i + 1];
    let ia = 0;
    let ib = 0;
    for (let j = 0; j < grid.length; j += 1) {
      if (Math.abs(grid[j] - a) < Math.abs(grid[ia] - a)) ia = j;
      if (Math.abs(grid[j] - b) < Math.abs(grid[ib] - b)) ib = j;
    }
    const power = cumulative[ib] - cumulative[ia];
    bandPowers[WELCH_BAND_NAMES[i]] = power;
    bandRatios[WELCH_BAND_NAMES[i]] = power / total;
  }
  const half = total / 2;
  let crossing = 0;
  while (crossing < grid.length && cumulative[crossing] < half) crossing += 1;
  crossing = Math.max(1, Math.min(crossing, grid.length - 1));
  const prevCum = cumulative[crossing - 1];
  const nextCum = cumulative[crossing];
  const width = nextCum - prevCum;
  let mdf;
  if (width <= 0) mdf = grid[crossing - 1];
  else {
    const fraction = (half - prevCum) / width;
    mdf = grid[crossing - 1] + fraction * (grid[crossing] - grid[crossing - 1]);
  }
  let mnfNumer = 0;
  for (let i = 0; i + 1 < grid.length; i += 1) {
    mnfNumer += 0.5 * (grid[i] * psdGrid[i] + grid[i + 1] * psdGrid[i + 1]) * (grid[i + 1] - grid[i]);
  }
  const mnf = mnfNumer / total;
  return {
    ...base,
    status: "available",
    reason: null,
    mdf_hz: mdf,
    mnf_hz: mnf,
    band_powers_uv2: bandPowers,
    band_ratios: bandRatios,
  };
}
