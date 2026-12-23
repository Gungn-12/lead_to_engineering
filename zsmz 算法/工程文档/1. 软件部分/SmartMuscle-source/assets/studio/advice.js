'use strict';
/* 本场建议：从本场记录、质量分与个人档案生成 3 条可执行建议。
   不同任务类型给不同建议；没有数据时明确说"先采一场"，不编。 */
function buildAdvice(snap) {
  const p = snap.protocol || {}, c = snap.config || {};
  const reps = snap.reps || [], wins = snap.windows || [], ev = snap.events || [];
  const mode = (p.monitorMode || (/等长|保持/.test(p.exercise || '') ? 'isometric' : /握力/.test(p.exercise || '') ? 'grip' : /静息|恢复/.test(p.exercise || '') ? 'observation' : 'dynamic'));
  const q = SmartQuality.score(snap), t = SmartQuality.temporal(snap);
  const out = [];
  if (!snap.raw?.emg?.length) {
    out.push({ tone: 'warn', title: '先建立一次可用的肌电记录', body: '还没有连续肌电，先确认设备连接与静息参考；这一步不做完，后面的疲劳与激活都只是空值。' });
    return out;
  }
  if (!snap.restBaseline) out.push({ tone: 'warn', title: '补一次静息参考', body: '静息参考是"活动/不活动"与"相对激活"的基准。让受试者放松 30 秒，在监测页点"建立静息参考"。' });
  if (!snap.baseline && mode !== 'grip') out.push({ tone: 'warn', title: '补一次同负荷参考', body: '同负荷参考决定疲劳相关线索是否成立。用正式负荷做 2 个不重叠的 2 秒窗，点"建立参考"。' });
  if (mode === 'dynamic') {
    if (reps.length < 3) out.push({ tone: 'info', title: '完整重复还不够', body: '当前只有 ' + reps.length + ' 次完整重复；至少 3 次才能看节律变异与幅度保持率。' });
    else {
      const cv = reps.map(r => r.duration_cv).filter(Number.isFinite).at(-1);
      if (cv !== null && cv > 0.15) out.push({ tone: 'warn', title: '节律波动偏大', body: '最近周期变异约 ' + (cv * 100).toFixed(0) + '%，先核对是否同一节奏、是否中途停顿；不是自动判错。' });
      else out.push({ tone: 'ok', title: '节律稳定', body: '最近周期变异约 ' + (cv === null || cv === undefined ? '—' : (cv * 100).toFixed(0) + '%') + '，本场节奏可复现，适合做同条件复测。' });
    }
  } else if (mode === 'isometric') {
    const act = ev.filter(e => e.kind === 'activation');
    out.push({ tone: act.length ? 'ok' : 'info', title: '等长保持看活动区间', body: act.length ? '已记录 ' + act.length + ' 段相对静息活动；保持时长由阶段标记决定，不强行数重复。' : '本场没有记录到活动区间，先确认静息参考与保持阶段的起止标记。' });
  } else if (mode === 'grip') {
    out.push({ tone: 'info', title: '握力不输出数值', body: '没有独立力传感器时不报握力数值，只看肌电与机械响应的相对变化。' });
  } else {
    out.push({ tone: 'info', title: '恢复观察需要阶段标记', body: '先标记"静息准备"与"恢复观察"阶段，才能计算返回基线带时间；不跨缺口。' });
  }
  if (q.readiness.issues.length) out.push({ tone: 'warn', title: '先处理采集质量', body: q.readiness.issues.slice(0, 3).join('；') + '。质量不解决，后面的分数都不可比。' });
  else if (t.ok && t.statements.length) out.push({ tone: 'info', title: '本场时间趋势', body: t.statements.join('；') + '。这是事后描述，不是训练中的实时预测。' });
  const rpe = ev.filter(e => e.kind === 'rpe').at(-1);
  if (!rpe) out.push({ tone: 'info', title: '补一条本人 RPE', body: '组末让训练者本人填 Borg 6–20；没有 RPE 就无法判断主观用力与信号变化是否一致。' });
  else if (rpe.rpe >= 17) out.push({ tone: 'warn', title: '本人用力感偏高', body: '末次 RPE ' + rpe.rpe + '，按既定终止条件与指导者复核，不以"系统没报警"作为继续训练的依据。' });
  // 只留 3 条，按严重→提示→正常排序
  const order = { warn: 0, info: 1, ok: 2 };
  return out.sort((a, b) => order[a.tone] - order[b.tone]).slice(0, 3);
}

function renderAdvice() {
  const host = $('adviceList');
  if (!host) return;
  host.replaceChildren();
  const snap = session.snapshot();
  for (const a of buildAdvice(snap)) {
    const row = document.createElement('article');
    row.className = 'advice-row tone-' + a.tone;
    row.append(textNode('strong', a.title), textNode('p', a.body));
    host.append(row);
  }
}

if (typeof renderAnalysis === 'function') {
  const adviceBase = renderAnalysis;
  renderAnalysis = function (q, a) { adviceBase(q, a); renderAdvice(); };
}
window.SmartAdvice = { buildAdvice, renderAdvice };
if (typeof globalThis !== 'undefined' && globalThis !== window) globalThis.SmartAdvice = window.SmartAdvice;
