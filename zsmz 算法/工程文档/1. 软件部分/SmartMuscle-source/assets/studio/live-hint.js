'use strict';
/* 训练中顶部当前提示：一句话告诉使用者"现在该看什么/该做什么"，
   不新增大块面板，避免实时页变乱。 */
function liveHintText() {
  const w = session.currentWindow(recording);
  if (session.source === 'bench') {
    const n = session.benchEvidence?.blocks || 0;
    return {tone:'muted', text:'台架回放已解码 ' + n + ' 个 SMB1 包。' + (w ? '最近分析窗结束于板端 ' + (w.t1 / 1000).toFixed(2) + ' s。' : '正在等待连续的 2 秒肌电分析窗。') + '本次回放用于检查采集链路。'};
  }
  if (session.cursor === null) return {tone:'muted', text:recording ? '正在等待首个有效采样点，请核对设备页的板端输入。' : '连接设备并开始记录，或选择实板回放查看实时分析。'};
  if (recording && Date.now() - (session.last.emg?.arrival_wall || 0) >= 2500)
    return {tone:'warn', text:'肌电通道已停更。请核对连接，恢复连续采样后将更新分析。'};
  if (!w) return {tone:'warn', text:session.raw.emg.at(-1)?.clipped ? '当前肌电输入达到满量程。请核对放大增益与电极，再取得连续 2 秒的有效数据。' : '等待连续的有效肌电窗，请核对采样率、通道缺口与削顶记录。'};
  if (session.restPending || session.recordReference) {
    const rest = session.restPending;
    const count = rest ? session.restWindows.length : session.reference.length;
    return {tone:'muted', text:(rest ? '静息参考采集中，请保持放松' : '同负荷参考采集中，请保持当前负荷') + '。已取得 ' + count + ' / 2 个不重叠有效窗。'};
  }
  if (recording && !session.restBaseline) return {tone:'muted', text:'已有有效肌电窗。放松后点击“建立静息参考”，用于比较本场电活动幅度。'};
  if (recording && !session.baseline && session.config.fatigueEnabled !== false)
    return {tone:'muted', text:'静息参考已就绪。在同负荷示范开始时点击“建立参考”，即可比较 RMS 和 MDF 的变化。'};
  if (session.baseline?.rms > 0 && session.baseline?.mdf > 0 && Number.isFinite(w.mdf) && session.config.fatigueEnabled !== false) {
    const change = (v, ref) => {const pct=(v/ref-1)*100; return (pct>=0?'+':'') + pct.toFixed(1) + '%';};
    const fat = session.fatigueEvent;
    const active = fat && fat.t1 === w.t1;
    return {tone: active ? 'warn' : 'muted', text:'与本场同负荷参考相比，RMS ' + change(w.rms, session.baseline.rms) + '，MDF ' + change(w.mdf, session.baseline.mdf) + '。' + (active ? '已满足连续 3 窗联合变化条件，请复核这一时段的节律与本人评分。' : '当前窗口结束于设备 ' + (w.t1 / 1000).toFixed(2) + ' s。')};
  }
  if (session.restBaseline?.rms > 0) return {tone:'muted', text:'当前窗平均电活动幅度（RMS）为静息参考的 ' + (w.rms / session.restBaseline.rms).toFixed(2) + ' 倍。'};
  return {tone:'muted', text:'当前有效窗覆盖设备 ' + (w.t0/1000).toFixed(2) + '–' + (w.t1/1000).toFixed(2) + ' s，可在波形上核对同一时段。'};
}

function renderLiveHint() {
  const host = $('liveHint');
  if (!host) return;
  const h = liveHintText();
  host.className = 'live-hint tone-' + h.tone;
  host.textContent = h.text;
}

const hintBase = render;
render = function () { hintBase(); renderLiveHint(); };
renderLiveHint();
window.SmartLiveHint = { liveHintText, renderLiveHint };
if (typeof globalThis !== 'undefined' && globalThis !== window) globalThis.SmartLiveHint = window.SmartLiveHint;
