'use strict';
/* 本场质量评分、提醒分级与时间特征。
   参考了 24/7 AI Personal Trainer 的做法（指标卡 + 分级提醒 + 前后半程归因），
   但这里全部基于本项目自己的三路信号与规则，不引入外部模型。 */
(function (root) {
  const insights = typeof module !== 'undefined' ? require('./insights.js') : root.SmartInsights;
  const formReview = typeof module !== 'undefined' ? require('./form-review.js') : root.SmartFormReview;
  const SEVERITY = {
    gap: { level: 'severe', label: '采样中断', why: '这一段没有连续数据，期间的结论不成立' },
    quality: { level: 'warn', label: '动作参考偏离', why: '幅度或用时偏离本人前三次参考' },
    fatigue_trend: { level: 'warn', label: '肌电联合变化', why: '连续窗 RMS 升高且 MDF 下降，需人工复核' },
    incomplete: { level: 'warn', label: '未计入的周期', why: '幅度或时长不足，未算完整重复' },
    non_target: { level: 'info', label: '非目标片段', why: '长时保持或非本次任务的运动' },
    activation: { level: 'info', label: '肌电活动区间', why: '相对静息阈值的活动起止' },
    manual: { level: 'info', label: '人工标注', why: '由使用者手工标记的片段' },
    video_rep: { level: 'info', label: '视觉完整动作', why: '摄像头姿态规则识别的完整动作' },
    video_form: { level: 'warn', label: '视觉动作规则偏离', why: '肘角、躯干、深度或节拍超出规则范围，需结合录像确认' },
    rpe: { level: 'info', label: '本人评分', why: '训练者本人填写，不是算法推断' }
  };
  const severityOf = kind => (SEVERITY[kind] || { level: 'info', label: kind, why: '' }).level;
  const mean = a => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : null);
  const finite = a => a.filter(Number.isFinite);
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  function readiness(s) {
    const q = s.quality || {}, streams = q.streams || [];
    const listOf = k => streams.find(x => x.stream === k) || {};
    // 快照里只有 stats/raw，没有 quality；这里做一次等价换算，避免误报“没有肌电数据”。
    const stats = s.stats || {};
    const rawEmg = s.raw?.emg || [];
    const derived = {
      emg: { stream: 'emg', n: stats.emg?.accepted || rawEmg.length, gaps: stats.emg?.gaps || 0, invalid: stats.emg?.invalid || 0, clipped: 0 },
      imu: { stream: 'imu', n: stats.imu?.accepted || 0 },
      flex: { stream: 'flex', n: stats.flex?.accepted || 0 }
    };
    if (!streams.length) {
      derived.emg.clipped = stats.emg?.clipped ?? rawEmg.reduce((n, r) => n + Number(Boolean(r.clipped)), 0);
    }
    const emg = streams.length ? listOf('emg') : derived.emg;
    const imu = streams.length ? listOf('imu') : derived.imu;
    const flex = streams.length ? listOf('flex') : derived.flex;
    const windows = s.windows || [];
    let coverage = q.covered_pct ?? null;
    if (coverage === null && rawEmg.length) {
      const span = rawEmg[rawEmg.length - 1].t_ms - rawEmg[0].t_ms;
      const covered = insights.union(windows.map(w => [w.t0, w.t1]));
      coverage = span > 0 ? Math.min(100, covered / span * 100) : null;
    }
    const emgPoints = emg.n || derived.emg.n || 0;
    const issues = [];
    const magMissing = stats.imu?.magMissing ?? (s.raw?.imu || []).reduce((n, r) => n + (['mx','my','mz'].every(k => Number.isFinite(r[k])) ? 0 : 1), 0);
    if (magMissing > 0) issues.push('IMU 有 ' + magMissing + ' 个六轴样本，九轴数据不完整');
    if (!emgPoints) issues.push('没有肌电数据');
    if (!s.baseline) issues.push('缺同负荷肌电参考');
    if (!s.restBaseline) issues.push('缺静息参考');
    if ((emg.gaps || 0) > 0) issues.push('肌电有 ' + emg.gaps + ' 次中断');
    if ((emg.clipped || 0) > 0) issues.push('肌电有 ' + emg.clipped + ' 个削顶样本');
    if ((emg.invalid || 0) > 0) issues.push('肌电有 ' + emg.invalid + ' 个无效样本');
    if (coverage !== null && coverage < 60) issues.push('有效窗覆盖不足 60%');
    return { ok: issues.length === 0, issues, emg, imu, flex, coverage };
  }

  /* 三个分项分，全部是可解释的简单指标；不合成“总分”，避免把不同量纲混成一个数。 */
  function score(s) {
    const reps = s.reps || [], events = s.events || [], windows = s.windows || [], r = readiness(s), out = { items: [], readiness: r, composite: null };
    const durations = finite(reps.map(x => x.duration_s));
    if (durations.length >= 3) {
      const m = mean(durations), sd = Math.sqrt(mean(durations.map(x => (x - m) ** 2)));
      const cv = m > 0 ? sd / m : null;
      const value = cv === null ? null : Math.round(clamp(100 - cv * 200, 0, 100));
      out.items.push({ key: 'rhythm', name: '节律一致性', value, unit: '%', raw: cv === null ? '—' : (cv * 100).toFixed(1) + '% CV', note: cv === null ? '完整重复不足以计算' : '周期变异越小越稳定；本值=100−2×CV%，只是本场描述，没有验证过的好坏分界。', ok: value !== null });
    } else out.items.push({ key: 'rhythm', name: '节律一致性', value: null, raw: '需要 ≥3 次完整重复', note: '等长/握力任务没有动态重复，本项不适用。', ok: false });

    const roms = finite(reps.map(x => x.rom_deg));
    if (roms.length >= 3) {
      const ref = roms.slice(0, 3).reduce((a, b) => a + b, 0) / 3;
      const hold = roms.filter(v => v >= 0.8 * ref).length / roms.length;
      const value = Math.round(hold * 100);
      out.items.push({ key: 'rom', name: '幅度保持率', value, raw: value + '%', note: '幅度达到前三次参考 80% 的重复占比；只说明“和后段比起来有没有变浅”，不判动作对错。', ok: true });
    } else out.items.push({ key: 'rom', name: '幅度保持率', value: null, raw: '需要 ≥3 次完整重复', note: '没有足够重复时不估算。', ok: false });

    const flags = events.filter(e => ['quality', 'fatigue_trend', 'gap'].includes(e.kind)).length;
    const base = { quality: 18, fatigue_trend: 12, gap: 30 };
    let penalty = 0;
    for (const e of events) penalty += base[e.kind] || 0;
    const value = Math.round(clamp(100 - penalty, 0, 100));
    out.items.push({ key: 'signal', name: '信号与提示扣分', value, raw: flags + ' 条需关注事件', note: '中断 30 分/次、动作偏离 18 分/条、肌电联合变化 12 分/条；扣分只表示“需要看”，不是错误判定。', ok: true });

    const cam = formReview?.cameraResults(s);
    if (cam?.eligible && s.source !== 'bench' && !s.benchEvidence) {
      out.items.push({ key:'camera', name:'视觉动作参考符合率', value:Math.round(100 * cam.passed / cam.eligible), raw:cam.passed + ' / ' + cam.eligible + ' 次符合', note:cam.task === '俯卧撑' ? '同场侧面录像的最低点肘角与躯干角范围。' : '同场肘屈伸的角度行程达到前三次示范中位数的 80%。', ok:true });
    }
    out.composite = out.items.every(x => x.value !== null) ? Math.round(mean(out.items.map(x => x.value))) : null;
    out.verdict = !r.ok ? '条件不足：' + r.issues.slice(0, 2).join('、') : out.composite === null ? '有效肌电窗可复核，完整重复不足以计算综合分' : out.composite >= 80 ? '本场可用，仍建议复核标记片段' : out.composite >= 60 ? '本场可用但有多处需复核' : '本场问题较多，先处理采集质量再下结论';
    return out;
  }

  /* 提醒分级：把事件统一成可排序的一张表。 */
  function ticker(s) {
    const rows = (s.events || []).map((e, index) => ({
      index, kind: e.kind, label: (SEVERITY[e.kind] || {}).label || e.kind,
      level: severityOf(e.kind), t0: e.t0, t1: e.t1, detail: e.detail,
      reviewed: e.reviews?.at(-1)?.verdict || '', why: (SEVERITY[e.kind] || {}).why || ''
    })).filter(r => ['severe', 'warn', 'info'].includes(r.level) && r.kind !== 'rpe');
    const order = { severe: 0, warn: 1, info: 2 };
    rows.sort((a, b) => order[a.level] - order[b.level] || a.t0 - b.t0);
    const counts = { severe: 0, warn: 0, info: 0 };
    for (const r of rows) counts[r.level] += 1;
    return { rows, counts };
  }

  /* 时间特征：把有效窗按时间三等分，比较前后段；再统计各类事件落在哪一段。 */
  function temporal(s) {
    const w = s.windows || [], events = s.events || [];
    if (w.length < 9) return { ok: false, reason: '有效窗少于 9 个，暂不比较前后段。' };
    const start = w[0].t0, end = w.at(-1).t1, span = end - start;
    const bucket = t => (t - start) / Math.max(1, span) < 1 / 3 ? 0 : (t - start) / Math.max(1, span) < 2 / 3 ? 1 : 2;
    const groups = [[], [], []];
    for (const x of w) groups[bucket((x.t0 + x.t1) / 2)].push(x);
    const metric = key => {
      const a = finite(groups[0].map(x => x[key])), b = finite(groups[2].map(x => x[key]));
      if (a.length < 2 || b.length < 2) return null;
      const m0 = mean(a), m2 = mean(b);
      return { first: m0, last: m2, change_pct: Math.abs(m0) > 1e-9 ? (m2 - m0) / Math.abs(m0) * 100 : null };
    };
    const rms = metric('rms'), mdf = metric('mdf');
    const hits = [0, 0, 0];
    for (const e of events) if (['quality', 'fatigue_trend'].includes(e.kind)) hits[bucket((e.t0 + e.t1) / 2)] += 1;
    const totalHits = hits.reduce((a, b) => a + b, 0);
    let concentration = null;
    if (totalHits) {
      const name = ['前段', '中段', '后段'];
      const i = hits.indexOf(Math.max(...hits));
      const ratio = hits[i] / totalHits;
      if (ratio >= 0.6 && totalHits >= 3) concentration = { where: name[i], ratio: Number(ratio.toFixed(3)), hits };
    }
    const statements = [];
    if (rms?.change_pct != null) statements.push('肌电 RMS 后段比前段' + (rms.change_pct >= 0 ? '升高 ' : '降低 ') + Math.abs(rms.change_pct).toFixed(1) + '%');
    if (mdf?.change_pct != null) statements.push('中值频率后段比前段' + (mdf.change_pct >= 0 ? '升高 ' : '降低 ') + Math.abs(mdf.change_pct).toFixed(1) + '%');
    if (concentration) statements.push('需复核片段集中在' + concentration.where + '（' + Math.round(concentration.ratio * 100) + '%）');
    return { ok: true, n: w.length, buckets: groups.map(g => g.length), rms, mdf, hits, totalHits, concentration, statements };
  }

  root.SmartQuality = { SEVERITY, severityOf, score, ticker, temporal, readiness };
  if (typeof module !== 'undefined') module.exports = root.SmartQuality;
})(typeof globalThis !== 'undefined' ? globalThis : window);
