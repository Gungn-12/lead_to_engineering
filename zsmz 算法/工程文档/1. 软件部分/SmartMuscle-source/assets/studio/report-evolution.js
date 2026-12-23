'use strict';

(function (root) {
  const node = typeof module !== 'undefined' && module.exports;
  const monitor = node ? require('./monitor.js') : root.SmartMonitor;
  const segments = node ? require('./report-segments.js') : root.SmartReportSegments;
  const channels = ['emg', 'imu', 'flex'];
  const fmt = (value, digits = 1) => String(Number(value.toFixed(digits)));
  const escape = value => String(value).replace(/[&<>"']/g, ch => (
    {'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[ch]
  ));

  function firstTime(s) {
    const times = channels.map(k => s.raw?.[k]?.[0]?.t_ms).filter(Number.isFinite);
    return times.length ? Math.min(...times) : null;
  }

  function selectPeriod(s, phases) {
    const start = firstTime(s);
    if (!phases.rows.length) return {phases:[], note:phases.interpretation};
    const marked = (s.events || []).some(e => e.kind === 'protocol_phase' && phases.rows.some(r => r.label === (e.phase || e.detail)));
    if (!marked) return {phases:phases.rows, start, note:'将整场记录按时长分为三段，比较同一人的读数。'};
    // Comparing rest against exercise can mimic fatigue. Examine a single exercise bout.
    const training = phases.rows.filter(p => ['动态训练','等长保持','疲劳诱导','握力训练'].includes(p.label));
    const chosen = training.reduce((best,p) => !best || p.end_s-p.start_s > best.end_s-best.start_s ? p : best, null);
    if (!chosen) return {phases:[], note:'已有阶段标记，但未标出动态训练、等长保持、握力训练或疲劳诱导区间。请先标出连续训练段，再比较其内部变化。'};
    const from = start+chosen.start_s*1000, to = start+chosen.end_s*1000;
    const raw = Object.fromEntries(channels.map(k => [k, monitor.range(s,k,from,to)]));
    const events = (s.events || []).filter(e => e.kind !== 'protocol_phase' && e.t0 >= from &&
      (e.t0 < to || (e.t0 === to && chosen === phases.rows.at(-1))));
    const clipped = {...s, raw, events};
    const slice = segments.summarize(clipped);
    return {phases:slice.rows, start:firstTime(clipped),
      note:'取时长最长的「'+chosen.label+'」（距开始 '+fmt(chosen.start_s)+'–'+fmt(chosen.end_s)+' 秒），按段内采样时长分为三段。静息、其他训练组和恢复记录可在全场阶段表中查看。'};
  }

  function flexAvailability(s) {
    if (!s.raw?.flex?.length) return '未接入柔性通道';
    if (s.config?.mechanicalKind === 'fmg') return '本场为压力通道';
    if (!monitor.calibratedFlex(s.config)) return '缺少毫米标定';
    return '';
  }

  function displacement(s, from, to) {
    const points = monitor.range(s,'flex',from,to);
    const fs = s.config?.flexFs;
    if (!(fs > 0) || !Number.isFinite(fs) || !monitor.clean(points,fs,from,to)) return null;
    let min = Infinity, max = -Infinity;
    for (let i=0; i<points.length; i++) {
      const p = points[i];
      if (!Number.isFinite(p.mm)) return null;
      if (i && (p.t_ms <= points[i-1].t_ms || p.t_ms-points[i-1].t_ms > 1500/fs || p.segment !== points[i-1].segment)) return null;
      min = Math.min(min,p.mm);
      max = Math.max(max,p.mm);
    }
    return max-min;
  }

  function phaseReadings(s, phase, origin, dynamic, flexStatus) {
    const from = origin+phase.start_s*1000, to = origin+phase.end_s*1000;
    const reps = dynamic && s.raw?.imu?.length ? (s.reps || []).filter(r =>
      Number.isFinite(r.t0) && Number.isFinite(r.t1) && r.t0 >= from && r.t1 <= to && r.t1 > r.t0 &&
      Number.isFinite(r.duration_s) && r.duration_s > 0) : [];
    const count = reps.length;
    const mean = count ? reps.reduce((n,r) => n+r.duration_s,0)/count : null;
    const cv = count >= 3 ? 100*Math.sqrt(reps.reduce((n,r) => n+(r.duration_s-mean)**2,0)/count)/mean : null;
    const amplitude = flexStatus ? null : displacement(s,from,to);
    const lags = !flexStatus && s.raw?.emg?.length ? reps.map(r => r.flex?.lag_s).filter(Number.isFinite) : [];
    return {...phase, count, mean, cv, amplitude,
      lag:lags.length ? lags.reduce((a,b) => a+b,0)/lags.length : null, lagCount:lags.length};
  }

  function directionNotes(rows) {
    if (rows.length !== 3) return [];
    const [a,b,c] = rows, notes = [];
    if (rows.every(r => r.windows >= 3 && Number.isFinite(r.rms))) {
      const [x,y,z] = rows.map(r => Number(fmt(r.rms)));
      let pattern = '三段的肌电幅度中位数记录在表中。';
      if (x < y && y > z) pattern = '肌电幅度 RMS 先升后降。';
      else if (x > y && y < z) pattern = '肌电幅度 RMS 先降后升。';
      else if (x < y && y < z) pattern = '肌电幅度 RMS 逐段升高。';
      else if (x > y && y > z) pattern = '肌电幅度 RMS 逐段降低。';
      else if (x === y && y === z) pattern = '按表中精度，三段肌电幅度 RMS 持平。';
      notes.push(pattern);
    }
    if (a.mdfWindows >= 3 && c.mdfWindows >= 3 && Number.isFinite(a.mdf) && Number.isFinite(c.mdf)) {
      const delta = Number(fmt(c.mdf))-Number(fmt(a.mdf));
      notes.push(delta === 0 ? '首末两段的中值频率 MDF 在表中精度下持平。' :
        '末段中值频率 MDF 较首段'+(delta > 0 ? '升高 ' : '降低 ')+fmt(Math.abs(delta))+' Hz。');
    }
    if (a.cv !== null && c.cv !== null) {
      const delta = Number(fmt(c.cv))-Number(fmt(a.cv));
      notes.push(delta === 0 ? '首末两段的单次用时波动在表中精度下持平。' :
        '末段用时变异系数较首段'+(delta > 0 ? '增加 ' : '降低 ')+fmt(Math.abs(delta))+' 个百分点，动作节律'+(delta > 0 ? '更不均匀。' : '更均匀。'));
    }
    if (Number.isFinite(a.amplitude) && Number.isFinite(c.amplitude)) {
      notes.push('首末两段的局部形变峰谷差分别为 '+fmt(a.amplitude,2)+' 和 '+fmt(c.amplitude,2)+' mm。');
    }
    if (a.rpe.length && c.rpe.length) notes.push('首末两段最后一次本人用力评分分别为 '+a.rpe.at(-1)+' 分和 '+c.rpe.at(-1)+' 分。');
    return notes;
  }

  function recoveryNote(s, flexStatus) {
    if (flexStatus) return flexStatus+'，本场无法测量局部形变恢复时间。';
    const recovery = monitor.recovery(s);
    if (!recovery.rows.length) return recovery.reason;
    const first = recovery.rows[0], last = recovery.rows.at(-1);
    if (recovery.rows.length > 1 && Number.isFinite(first.return_s) && Number.isFinite(last.return_s)) {
      return '第一个和最后一个恢复段分别在 '+fmt(first.return_s,2)+' 秒、'+fmt(last.return_s,2)+' 秒回到各自的基线带。比较恢复速度还需核对两个恢复段之前的负荷和形变幅度。';
    }
    if (Number.isFinite(last.return_s)) return '最后一段恢复观察中，传感器在 '+fmt(last.return_s,2)+' 秒后回到基线带并保持了至少 1 秒。';
    return '最后一段恢复观察的记录结果为「'+last.reason+'」。';
  }

  function html(s, phases = segments.summarize(s)) {
    const period = selectPeriod(s,phases);
    const title = '<section class="detail-chapter" id="feature-evolution"><h2>疲劳进程与多模态特征演变</h2>';
    const flexStatus = flexAvailability(s);
    if (!period.phases.length) return title+'<p>'+escape(period.note)+'</p>'+
      '<p>分段比较肌电 RMS 与 MDF、动作节律变异、局部形变与峰值时差及本人 RPE，需要可定位的训练时段。'+
      escape(recoveryNote(s,flexStatus))+'</p></section>';
    const dynamic = monitor.mode(s) === 'dynamic' && s.config?.motionEnabled!==false;
    const rows = period.phases.map(p => phaseReadings(s,p,period.start,dynamic,flexStatus));
    const notes = directionNotes(rows);
    const time = (period.start-firstTime(s))/1000;
    const body = rows.map(r => {
      let tempo = dynamic ? '缺少段内完整动作' : s.config?.motionEnabled===false ? '本场未启用动作分割' : '本任务按保持或状态事件观察';
      if (Number.isFinite(r.mean)) tempo = fmt(r.mean,2)+' 秒/次，'+r.count+' 次；'+(r.cv === null ? '少于 3 次' : 'CV '+fmt(r.cv)+'%');
      let flex = flexStatus || '本段缺少连续的毫米读数';
      if (Number.isFinite(r.amplitude)) flex = '峰谷差 '+fmt(r.amplitude,2)+' mm';
      if (r.lag !== null) flex += '，平均峰值时差 '+fmt(r.lag,2)+' 秒（'+r.lagCount+' 次）';
      const rms = Number.isFinite(r.rms) ? fmt(r.rms)+' μV' : '—';
      const mdf = Number.isFinite(r.mdf) ? fmt(r.mdf)+' Hz' : '—';
      const cells = [r.label+' '+fmt(time+r.start_s)+'–'+fmt(time+r.end_s)+' 秒',rms+' / '+mdf,tempo,flex,r.rpe.length ? r.rpe.at(-1)+' 分' : '未记录'];
      return '<tr><th scope="row">'+escape(cells[0])+'</th>'+cells.slice(1).map(value=>'<td>'+escape(value)+'</td>').join('')+'</tr>';
    }).join('');
    const headers = ['记录时段','肌电 RMS / MDF','单次用时与节律变异','局部形变与峰值时差','末次 RPE'];
    const table = '<div class="detail-table"><table><thead><tr>'+headers.map(h=>'<th scope="col">'+h+'</th>').join('')+'</tr></thead><tbody>'+body+'</tbody></table></div>';
    return title+'<p>'+escape(period.note)+'</p>'+table+
      (notes.length ? '<p>'+escape(notes.join(''))+'</p>' : '<p>本场各段可用读数不足，尚不能描述训练中的持续变化。</p>')+
      '<p class="caption">肌电取段内完整窗的中位数。动作起止都落在段内才计入用时。CV 为单次用时的标准差除以平均用时，数值越大，节律越不均匀。形变峰谷差来自同一段连续的标定读数，正时差表示形变峰晚于肌电峰。</p>'+
      '<p>'+escape(recoveryNote(s,flexStatus))+' 解释疲劳进程时，还需对照负荷、动作速度和佩戴位置。</p></section>';
  }
  root.SmartReportEvolution = {html};
  if (node) module.exports = root.SmartReportEvolution;
})(typeof globalThis !== 'undefined' ? globalThis : window);
