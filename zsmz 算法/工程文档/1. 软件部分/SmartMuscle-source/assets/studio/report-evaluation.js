'use strict';

(function (root) {
  const nodeStudy = typeof module !== 'undefined' && module.exports ? require('./study.js') : null;
  const nodeMonitor = typeof module !== 'undefined' && module.exports ? require('./monitor.js') : null;

  function detectorRows(s) {
    if (s.source !== 'device' || s.benchEvidence) {
      return [['动作识别验证', '项目实测指标使用本项目设备采集的人体记录。本场来源只能用于查看处理流程。']];
    }
    const protocol = s.protocol || {};
    const dynamic = (nodeMonitor || root.SmartMonitor).mode(s) === 'dynamic';
    const referenceTypes = dynamic ? ['完整动作'] : ['肌电活动','等长保持','完整动作'];
    const manual = (s.events || []).filter(e => e.kind === 'manual');
    const complete = manual.filter(e => referenceTypes.includes(e.label));
    const reference = complete.length ? complete : manual.filter(e => e.label === '向心');
    const missing = [];
    if (s.schema !== 'smartmuscle.session.v1' || !s.id) missing.push('带场次 ID 的完整 JSON');
    if (!String(protocol.subject || '').trim()) missing.push('受试者代号');
    if (!reference.length) missing.push('至少一段独立的' + referenceTypes.join('或') + '标注');
    if (reference.some(e => !Number.isFinite(e.t0) || (complete.length && (!Number.isFinite(e.t1) || e.t1 <= e.t0)))) {
      missing.push('起止有效的人工标注');
    }
    if (protocol.eventTruthComplete !== true) missing.push('在片段回放中逐段核对并确认整场标注完整');
    if (missing.length) {
      return [['动作识别验证', '已有 '+reference.length+' 条候选人工事件记录。计算检出率还需要'+missing.join('、')+'。']];
    }

    const study = nodeStudy || root.SmartStudy;
    if (!study) return [['动作识别验证', '实验评估模块尚未载入。请重新打开完整工作台生成报告。']];
    const scores = study.run([s]).events;
    const row = scores.sessions[0];
    if (!row) return [['动作识别验证','实验评估未纳入此场次。请核对实采来源、匿名代号和整场独立标注。']];
    const percent = value => Number.isFinite(value) ? (value*100).toFixed(1)+'%' : '无分母';
    const tp = row.tp;
    const denominator = 2*tp + row.fp + row.fn;
    const maes = Number.isFinite(row.onset_mae_ms) ?
      '起点平均绝对误差 '+row.onset_mae_ms.toFixed(0)+' ms（配对 '+tp+' 次）。'+
      (Number.isFinite(row.end_mae_ms) ? '终点平均绝对误差 '+row.end_mae_ms.toFixed(0)+' ms（配对 '+tp+' 次）。' :
        '本场人工参考仅用于比较起点；终点误差需要完整区间标注。') :
      '本场匹配 0 次，起止误差缺少可配对事件。';
    return [
      ['事件检出 · '+row.detector,'人工记录 '+row.true_events+' 次，算法检出 '+row.predicted+' 次。按起点 '+scores.matching_tolerance_ms+' ms 容差一对一配对，匹配 '+tp+' 次、额外检出 '+row.fp+' 次、漏检 '+row.fn+' 次。'],
      ['单场识别指标','精确率 Precision '+percent(scores.precision)+'（'+tp+'/'+row.predicted+'），召回率 Recall '+percent(scores.recall)+'（'+tp+'/'+row.true_events+'），F1 '+percent(scores.f1)+'（'+(2*tp)+'/'+denominator+'）。'],
      ['配对动作时间误差',maes]
    ];
  }

  function summarize(s) {
    const side = s.protocol?.side;
    const sideName = ({left:'左',right:'右','左':'左','右':'右'})[side];
    const sideInfo = sideName ? '本场标记为'+sideName+'侧。' : '本场没有明确的单侧标记。';
    return [...detectorRows(s),
      ['双侧节律',sideInfo+'在「历史记录」选择同人、同次训练、同任务的左、右两场记录，各侧至少 3 次完整动作后可比较平均单次周期。分侧记录支持近似比较；同步相位差还需双侧共同时间轴。'],
      ['重复测量一致性','「历史记录」可比较同条件前后两场。项目级 ICC(2,1) 请在「更多 → 实验评估」导入至少 3 人的成对场次，保持负荷、侧别、佩戴与设备配置一致，按不同场次代号比较 RMS 和 MDF。'],
      ['项目级分类与用力感预测','「实验评估」按受试者留一验证。至少 3 人提供同一批完整三模态样本后，可比较 7 种单、双、三模态组合及仅时长基线。分类须有独立标签且各训练折至少两类，报告宏平均 F1 和混淆矩阵；用力感回归须有本人 RPE 配对，报告 MAE、偏差与一致性界限。']
    ];
  }

  root.SmartReportEvaluation = {summarize,detectorRows};
  if (typeof module !== 'undefined' && module.exports) module.exports = root.SmartReportEvaluation;
})(typeof globalThis === 'undefined' ? window : globalThis);
