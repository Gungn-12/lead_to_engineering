'use strict';
/* 自动分析结论：把本场的质量分、时间趋势、疲劳线索、RPE 与缺项，
   写成一段可逐句回查的结论。这里是规则合成，不是大模型生成，报告里会标明。 */
(function (root) {
  const esc = v => String(v ?? '—').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (v, n = 1) => (Number.isFinite(v) ? v.toFixed(n) : '待采集');

  function compose(s) {
    const q = root.SmartQuality ? root.SmartQuality.score(s) : null;
    const t = root.SmartQuality ? root.SmartQuality.temporal(s) : null;
    const ev = s.events || [];
    const reps = s.reps || [];
    const wins = s.windows || [];
    const rpe = ev.filter(e => e.kind === 'rpe').at(-1);
    const fatigue = ev.filter(e => e.kind === 'fatigue_trend');
    const gaps = ['emg', 'imu', 'flex'].map(k => (s.stats?.[k]?.gaps || 0));
    const covered = q?.readiness?.coverage;
    const paras = [];

    // 1) 一句话结论
    const head = !s.raw?.emg?.length ? '本场没有肌电数据，无法给出肌肉状态结论。'
      : !wins.length ? '尚未形成连续的有效肌电分析窗。请检查采样率、缺口与削顶，再解释本场记录。'
      : s.config?.fatigueEnabled === false ? '本场任务关闭了疲劳提示。下列指标描述已采集的信号与本人评分。'
      : !s.baseline ? '本场有肌电记录，但缺少同负荷参考，疲劳相关结论暂不成立。'
        : fatigue.length ? '本场出现 ' + fatigue.length + ' 段肌电幅度升高且频率下降的连续变化，需要人工复核。'
          : '本场未触发肌电联合变化规则，不能据此排除疲劳。';
    paras.push({ h: '结论', p: head });

    // 2) 证据：覆盖、通道、节律、质量
    const facts = [];
    facts.push('有效分析窗 ' + wins.length + ' 个' + (covered === null || covered === undefined ? '' : '，覆盖 ' + fmt(covered) + '% 时长'));
    if (reps.length) {
      const cv = reps.map(r => r.duration_cv).filter(Number.isFinite).at(-1);
      facts.push('完整重复 ' + reps.length + ' 次' + (cv === null || cv === undefined ? '' : '，周期变异约 ' + fmt(cv * 100, 0) + '%'));
    }
    if (fatigue.length) {
      const first = fatigue[0];
      facts.push('首次联合变化在设备 ' + fmt(first.t0 / 1000) + ' 秒，共 ' + fatigue.length + ' 段');
    }
    if (gaps.some(Boolean)) facts.push('采样缺口 ' + gaps.reduce((a, b) => a + b, 0) + ' 次，受影响片段不应参与解释');
    paras.push({ h: '证据', p: facts.join('；') + '。' });

    // 3) 时间趋势
    if (t?.ok && t.statements.length) {
      paras.push({ h: '时间趋势', p: t.statements.join('；') + '。这是事后描述，不是训练中的实时预测。' + (t.concentration ? '提醒集中在' + t.concentration.where + '，需要回到原始曲线确认是否为同一原因。' : '') });
    }

    // 4) 主观用力
    if (rpe) {
      paras.push({ h: '本人感受', p: '末次 Borg RPE ' + rpe.rpe + '（设备 ' + fmt(rpe.t0 / 1000) + ' 秒）。' + (rpe.rpe >= 17 ? '用力感偏高，应按既定终止条件与指导者复核，不以“系统未报警”作为继续训练依据。' : '与信号变化是否一致，需要结合同条件历史比较，单场不能下结论。') });
    } else {
      paras.push({ h: '本人感受', p: '本场没有本人 RPE，无法判断主观用力与信号变化是否一致。' });
    }

    // 5) 缺项与边界
    const missing = [];
    if (s.config?.fatigueEnabled !== false && !s.baseline) missing.push('同负荷参考');
    if (!s.restBaseline) missing.push('静息参考');
    if (!s.raw?.imu?.length) missing.push('IMU 通道');
    if (!s.raw?.flex?.length) missing.push('柔性通道');
    paras.push({ h: '缺项与边界', p: (missing.length ? '仍缺：' + missing.join('、') + '。' : '本场通道与参考齐全。') + '肌电、形变与节律只能描述本场相对变化，不能换算成绝对肌力、肌纤维横截面积或深部肌肉活动；汗液、皮肤阻抗、姿态与传感器位移都会影响解释。' });

    const tone = q?.composite == null ? 'muted' : q.composite >= 80 ? 'good' : q.composite >= 60 ? 'mid' : 'low';
    return { paras, score: q?.composite ?? null, tone, verdict: q?.verdict || '' };
  }

  function html(s) {
    const a = compose(s);
    return '<section class="section auto-analysis"><h2>自动分析结论</h2>'
      + '<p class="muted">本节由本场指标与规则自动合成，可逐句回查；不是大模型生成，也不替代指导者判断。</p>'
      + '<div class="auto-score tone-' + a.tone + '"><span>本场质量</span><strong>' + (a.score === null ? '待采集' : a.score) + '</strong><span>' + esc(a.verdict) + '</span></div>'
      + a.paras.map(x => '<div class="story"><h3>' + esc(x.h) + '</h3><p>' + esc(x.p) + '</p></div>').join('')
      + '</section>';
  }

  const base = root.SmartReport;
  if (base && typeof base.html === 'function') {
    const original = base.html;
    root.SmartReport = {
      ...base,
      html: function (s, related) {
        const out = original(s, related);
        if (s.source === 'bench' || s.benchEvidence) return out;
        const block = html(s);
        const anchor = '<section class="section" id="evidence">';
        return out.includes(anchor) ? out.replace(anchor, block + anchor) : out.replace('</body>', block + '</body>');
      }
    };
  }
  root.SmartAnalysisText = { compose, html };
  if (typeof module !== 'undefined') module.exports = root.SmartAnalysisText;
})(typeof globalThis !== 'undefined' ? globalThis : window);
