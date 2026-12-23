'use strict';
/* 扩展特征在页面上的呈现：用最近一个有效窗的原始滤波信号算一遍特征库，
   并给出疲劳倾向分的参考对比（只用同负荷参考，没有参考就显示待采集）。 */
function extendedFeatureRows() {
  if (!session.raw?.emg?.length) return null;
  const w = session.windows.at(-1);
  if (!w) return null;
  const fs = session.config.emgFs;
  const seg = session.range('emg', w.t0, w.t1).filter(r => Number.isFinite(r.filtered) && r.segment === session.raw.emg.at(-1)?.segment);
  if (seg.length < 64) return null;
  const values = seg.map(r => r.filtered);
  const bank = SmartFeatureBank.bank(values, fs);
  // 疲劳趋势只与同负荷示范比较。
  const ref = session.config.fatigueEnabled === false ? null : session.baseline;
  const fatigue = SmartFeatureBank.fatigueScore({
    rms: w.rms, rmsRef: ref?.rms,
    mdf: w.mdf, mdfRef: ref?.mdf,
    mftr: bank.mftr, mftrRef: null
  });
  return { window: w, bank, fatigue, hasRef: Boolean(session.baseline) };
}

function renderExtendedFeatures() {
  const host = $('extendedFeatures');
  if (!host) return;
  const data = extendedFeatureRows();
  host.replaceChildren();
  if (!data) { host.append(textNode('p', '还没有可计算的连续肌电窗。')); return; }
  const { bank, fatigue, hasRef } = data;
  const rows = [
    ['RMS / MAV', format(bank.rms) + ' / ' + format(bank.mav) + ' μV', '幅度类，受电极与负荷影响'],
    ['iEMG / WL', format(bank.iemg, 0) + ' / ' + format(bank.wl, 0), '累积电活动与波形长度'],
    ['ZC / SSC', bank.zc + ' / ' + bank.ssc, '翻转与斜率变化次数'],
    ['峰值 / 波峰因数', format(bank.peak) + ' / ' + format(bank.crest, 2), '>4 常提示尖峰伪迹'],
    ['谱质心 / 带宽', format(bank.centroid) + ' / ' + format(bank.bandwidth) + ' Hz', '功率分布位置与分散度'],
    ['95% 边缘频率', format(bank.edge95) + ' Hz', '95% 功率所在的上界'],
    ['MFTR', format(bank.mftr, 3), '中值/均值频率比；疲劳时通常下降'],
    ['谱熵 / 样本熵', format(bank.entropy, 3) + ' / ' + format(bank.sampen, 3), '越接近 1 越"无序"；只在点数足够时计算']
  ];
  host.append(tableView(['特征', '本窗值', '怎么读'], rows));
  if (session.config.fatigueEnabled === false || session.source === 'bench') return;
  const box = document.createElement('div');
  box.className = 'feature-fatigue ' + (fatigue.score === null ? 'is-missing' : fatigue.score > 0.5 ? 'is-low' : 'is-mid');
  box.append(textNode('strong', fatigue.score === null ? '疲劳倾向分：待同负荷参考' : '疲劳倾向分：' + fatigue.score.toFixed(2)));
  box.append(textNode('p', fatigue.note + (hasRef ? '' : '（本场尚未建立同负荷参考，方向对比不成立）')));
  if (fatigue.parts.length) {
    box.append(tableView(['方向', '相对参考变化'], fatigue.parts.map(p => [{ rms: '肌电幅度', mdf: '中值频率', mftr: 'MFTR' }[p.key] || p.key, (p.z >= 0 ? '+' : '') + (p.z * 100).toFixed(1) + '%'])));
  }
  host.append(box);
}

const extendedBase = renderAnalysis;
renderAnalysis = function (q, a) {
  extendedBase(q, a);
  if ($('analysisResults') && !$('analysisResults').classList.contains('hidden')) renderExtendedFeatures();
};
window.SmartExtendedFeatures = { renderExtendedFeatures, extendedFeatureRows };
