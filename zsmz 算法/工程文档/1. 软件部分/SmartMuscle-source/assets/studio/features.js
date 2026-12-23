'use strict';
/* 扩展特征库（0.16）：在原有 RMS/MAV/ZC/SSC/MDF/MNF 之外，补一批可复算、
   有文献依据、但不需要训练的特征。实时只算便宜且因果的；贵的（熵、MFTR）
   放在离线/报告里按窗或按次计算。所有定义都写在 methods 里，报告可引用。 */
(function (root) {
  const mean = a => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : null);
  const finite = a => a.filter(Number.isFinite);
  const variance = a => { const m = mean(a); return a.length > 1 ? mean(a.map(x => (x - m) ** 2)) : null; };

  /* 与 engine.js powerSpectrum() 完全相同的迭代 FFT：512 点 Hann、50% 重叠、
     20–45% fs 频带。库函数在这里重复实现是为了保持纯函数与可测性。 */
  function spectrum(x, fs) {
    if (!x.length) return null;
    const n = Math.min(512, 2 ** Math.floor(Math.log2(x.length)));
    if (n < 64) return null;
    const hann = Array.from({ length: n }, (_, i) => (1 - Math.cos(2 * Math.PI * i / n)) / 2);
    const energy = hann.reduce((s, h) => s + h * h, 0);
    const p = new Float64Array(n / 2 + 1);
    let count = 0;
    for (let off = 0; off + n <= x.length; off += n / 2) {
      const m = mean(x.slice(off, off + n));
      const re = new Float64Array(n), im = new Float64Array(n);
      // 原位 FFT 必须先做位反转置换（与 engine.js powerSpectrum 一致）
      for (let i = 0, j = 0; i < n; i += 1) {
        re[j] = (x[off + i] - m) * hann[i];
        let bit = n >> 1;
        while (bit && (j & bit)) { j ^= bit; bit >>= 1; }
        j ^= bit;
      }
      for (let len = 2; len <= n; len *= 2) {
        const half = len / 2, th = -2 * Math.PI / len;
        for (let j = 0; j < half; j += 1) {
          const wr = Math.cos(th * j), wi = Math.sin(th * j);
          for (let i = j; i < n; i += len) {
            const k = i + half;
            const tr = wr * re[k] - wi * im[k], ti = wr * im[k] + wi * re[k];
            re[k] = re[i] - tr; im[k] = im[i] - ti;
            re[i] += tr; im[i] += ti;
          }
        }
      }
      for (let k = 1; k < n / 2; k += 1) p[k] += 2 * (re[k] ** 2 + im[k] ** 2) / (fs * energy);
      count += 1;
    }
    if (!count) return null;
    const lo = Math.max(1, Math.ceil(20 * n / fs)), hi = Math.floor(Math.min(450, 0.45 * fs) * n / fs);
    const freq = [], power = [];
    let total = 0;
    for (let k = lo; k <= hi; k += 1) { const f = k * fs / n; freq.push(f); power.push(p[k] / count); total += p[k] / count; }
    return total > 0 ? { freq, power, total, df: fs / n, lo, hi } : null;
  }

  function spectralFeatures(x, fs) {
    const sp = spectrum(x, fs);
    if (!sp) return {};
    const { freq, power, total } = sp;
    let num = 0, varNum = 0, cum = 0, median = null, edge95 = null, lowBand = 0, highBand = 0;
    for (let i = 0; i < freq.length; i += 1) {
      num += freq[i] * power[i]; varNum += (freq[i] ** 2) * power[i]; cum += power[i];
      if (median === null && cum >= total / 2) median = freq[i];
      if (edge95 === null && cum >= 0.95 * total) edge95 = freq[i];
      if (freq[i] <= 100) lowBand += power[i];
      if (freq[i] > 100) highBand += power[i];
    }
    const centroid = num / total, bandwidth = Math.sqrt(Math.max(0, varNum / total - centroid ** 2));
    // 谱熵：越接近 1 越“白”，疲劳时功率向低频集中通常下降
    let ent = 0;
    for (let i = 0; i < power.length; i += 1) { const q = power[i] / total; if (q > 0) ent -= q * Math.log(q); }
    const entropy = ent / Math.log(power.length);
    // MFTR：平均频率/中值频率之比，文献常用来跟踪肌纤维传导速度下降（越低越倾向疲劳）
    const mftr = median && centroid ? median / centroid : null;
    return { centroid, bandwidth, edge95, entropy, mftr, low_high_ratio: highBand > 0 ? lowBand / highBand : null };
  }

  function sampleEntropy(x, m = 2, r = null) {
    const n = x.length;
    if (n < 30) return null;
    r = r ?? 0.2 * Math.sqrt(variance(x) || 0);
    if (!(r > 0)) return null;
    const count = (m2) => {
      let c = 0;
      for (let i = 0; i + m2 <= n; i += 1) for (let j = i + 1; j + m2 <= n; j += 1) {
        let ok = true;
        for (let k = 0; k < m2; k += 1) if (Math.abs(x[i + k] - x[j + k]) > r) { ok = false; break; }
        if (ok) c += 1;
      }
      return c;
    };
    const A = count(m + 1), B = count(m);
    return A > 0 && B > 0 ? -Math.log(A / B) : null;
  }

  /* 一次算全：时间域 + 频率域 + 非线性。entropy 只在点数够时算，避免实时卡死。 */
  function bank(x, fs, options = {}) {
    const v = finite(x);
    if (v.length < 16) return {};
    const m = mean(v), rms = Math.sqrt(mean(v.map(a => a * a))), mav = mean(v.map(Math.abs));
    let zc = 0, ssc = 0, wl = 0;
    for (let i = 1; i < v.length; i += 1) {
      if (v[i] * v[i - 1] < 0 && Math.abs(v[i] - v[i - 1]) > 1) zc += 1;
      if (i + 1 < v.length && (v[i] - v[i - 1]) * (v[i] - v[i + 1]) > 0) ssc += 1;
      wl += Math.abs(v[i] - v[i - 1]);
    }
    const sd = Math.sqrt(variance(v));
    const out = {
      rms, mav, iemg: v.reduce((s, a) => s + Math.abs(a), 0), variance: variance(v), sd,
      zc, ssc, wl, wl_rate: wl / Math.max(1, v.length / fs),
      peak: Math.max(...v.map(Math.abs)), crest: sd > 0 ? Math.max(...v.map(Math.abs)) / rms : null,
      skew: sd > 0 ? mean(v.map(a => ((a - m) / sd) ** 3)) : null,
      kurt: sd > 0 ? mean(v.map(a => ((a - m) / sd) ** 4)) : null,
      ...spectralFeatures(v, fs)
    };
    if (options.entropy !== false && v.length >= 80) out.sampen = sampleEntropy(v.slice(0, Math.min(400, v.length)));
    return out;
  }

  /* 疲劳倾向分：把三个方向一致的指标压成一个 0–1 的“线索强度”，只用于排序复核。 */
  function fatigueScore({ rms, rmsRef, mdf, mdfRef, mftr, mftrRef }) {
    const part = [];
    if (Number.isFinite(rms) && Number.isFinite(rmsRef) && rmsRef > 0) part.push({ key: 'rms', z: rms / rmsRef - 1 });
    if (Number.isFinite(mdf) && Number.isFinite(mdfRef) && mdfRef > 0) part.push({ key: 'mdf', z: 1 - mdf / mdfRef });
    if (Number.isFinite(mftr) && Number.isFinite(mftrRef) && mftrRef > 0) part.push({ key: 'mftr', z: 1 - mftr / mftrRef });
    if (!part.length) return { score: null, parts: [], note: '缺少同负荷参考，无法计算倾向分' };
    const pos = part.map(p => Math.max(0, p.z));
    const score = Math.min(1, mean(pos) * 2);
    return { score, parts: part, note: '仅表示“相对参考往疲劳方向偏了多少”，不是疲劳概率或等级。' };
  }

  root.SmartFeatureBank = { bank, spectrum, spectralFeatures, sampleEntropy, fatigueScore };
  if (typeof module !== 'undefined') module.exports = root.SmartFeatureBank;
})(typeof globalThis !== 'undefined' ? globalThis : window);
