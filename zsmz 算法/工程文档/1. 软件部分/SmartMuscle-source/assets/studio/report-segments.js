'use strict';

(function(root) {
  const monitor = root.SmartMonitor || (typeof require === 'function' && require('./monitor.js'));

  function sessionRange(raw) {
    const spans = ['emg','imu','flex'].map(k => raw?.[k]).filter(points =>
      points?.length && Number.isFinite(points[0].t_ms) && Number.isFinite(points.at(-1).t_ms));
    if (!spans.length) return null;
    return {start:Math.min(...spans.map(a => a[0].t_ms)), end:Math.max(...spans.map(a => a.at(-1).t_ms))};
  }

  function boundaries(events, start, end) {
    const marks = events.filter(e => e.kind === 'protocol_phase' && Number.isFinite(e.t0) &&
      typeof (e.phase || e.detail) === 'string' && (e.phase || e.detail).trim())
      .sort((a,b) => a.t0-b.t0);
    const ranges = [];
    let cursor = start;
    for (let i=0; i<marks.length; i++) {
      const mark = marks[i], next = marks[i+1]?.t0 ?? end;
      const from = Math.max(start, mark.t0);
      // A newly opened phase stores its start in both fields until the next marker or stop.
      const explicitEnd = Number.isFinite(mark.t1) && mark.t1 > mark.t0 ? mark.t1 : end;
      const until = Math.min(end, explicitEnd, next);
      if (until <= from) continue;
      if (from > cursor) ranges.push({label:'未标记时段', start:cursor, end:from});
      ranges.push({label:(mark.phase || mark.detail).trim(), start:from, end:until});
      cursor = until;
    }
    if (ranges.length) {
      if (cursor < end) ranges.push({label:'未标记时段', start:cursor, end});
      return {ranges, marked:true};
    }
    const span = end-start;
    return {marked:false, ranges:['前段','中段','后段'].map((label,i) => ({
      label, start:start+span*i/3, end:i===2 ? end : start+span*(i+1)/3
    }))};
  }

  function median(values) {
    if (!values.length) return null;
    values.sort((a,b) => a-b);
    const mid = Math.floor(values.length/2);
    return values.length%2 ? values[mid] : (values[mid-1]+values[mid])/2;
  }

  function atTime(rows, t) {
    if (!Number.isFinite(t) || t < rows[0].start || t > rows.at(-1).end) return null;
    let lo=0, hi=rows.length-1;
    while (lo<hi) {
      const mid=Math.floor((lo+hi+1)/2);
      if (rows[mid].start<=t) lo=mid;
      else hi=mid-1;
    }
    return rows[lo];
  }

  function summarize(s = {}) {
    const range = sessionRange(s.raw);
    if (s.source==='bench' || s.benchEvidence)
      return {basis:'台架记录',rows:[],interpretation:'训练分段需要同场人体采样。'};
    if (!range || range.end<=range.start)
      return {basis:'待采集',rows:[],interpretation:'至少需要两个不同的采样时刻才能划分训练时段。'};

    const {start,end} = range;
    const events = s.events || [];
    const dynamic = monitor.mode(s)==='dynamic' && s.config?.motionEnabled!==false;
    const {ranges,marked} = boundaries(events,start,end);
    const buckets = ranges.map(r => ({...r, rms:[], mdf:[], rpe:[], reps:null}));
    let crossing = 0, included = 0;
    for (const w of s.windows || []) {
      if (!Number.isFinite(w.rms) || w.rms<0 || !Number.isFinite(w.t1) ||
          !(w.t1>w.t0) || w.t1>end) continue;
      const bucket = atTime(buckets, w.t0);
      if (!bucket) continue;
      if (w.t1>bucket.end) { crossing++; continue; }
      bucket.rms.push(w.rms);
      if (Number.isFinite(w.mdf) && w.mdf>=0) bucket.mdf.push(w.mdf);
      included++;
    }
    if (dynamic) {
      // Raw samples are chronological. Only scan to the first IMU point of each range.
      const imu = s.raw?.imu || [];
      let index=0;
      for (const row of buckets) {
        while (index<imu.length && imu[index].t_ms<row.start) index++;
        const t=imu[index]?.t_ms;
        if (t<row.end || (row.end===end && t===end)) row.reps=0;
      }
      for (const rep of s.reps || []) {
        if (!Number.isFinite(rep.t0) || !(rep.t1>rep.t0) || rep.t0<start) continue;
        const row=atTime(buckets,rep.t1);
        if (row && row.reps!==null) row.reps++;
      }
    }
    for (const e of events.filter(e=>e.kind==='rpe' && Number.isInteger(e.rpe) &&
        e.rpe>=6 && e.rpe<=20).sort((a,b)=>a.t0-b.t0))
      atTime(buckets,e.t0)?.rpe.push(e.rpe);
    const rows=buckets.map(b => ({
      label:b.label,start_s:(b.start-start)/1000,end_s:(b.end-start)/1000,
      windows:b.rms.length,mdfWindows:b.mdf.length,rms:median(b.rms),mdf:median(b.mdf),reps:b.reps,rpe:b.rpe
    }));
    const basis = marked ? '按本场实际阶段标记划分。' :
      '本场无可用阶段标记，按记录时长等分为前、中、后三段。';
    let interpretation = included ? included+' 个有效肌电窗完整落入各段。' :
      '各段均缺少完整肌电窗，无法比较分段肌电水平。';
    if (crossing) interpretation += '另有 '+crossing+' 个窗跨越分界，仅计入全场统计。';
    if (rows.filter(r=>r.rms!==null).length>1) {
      const max = rows.reduce((highest,r)=>Math.max(highest,r.rms??-Infinity),-Infinity);
      const peaks=rows.filter(r=>r.rms===max);
      if (peaks.length===1) {
        const peak=peaks[0];
        interpretation += peak.label+'的肌电 RMS 中位数最高，为 '+Number(max.toFixed(1))+' μV';
        interpretation += peak.rpe.length ? '，该段末次本人评分为 '+peak.rpe.at(-1)+' 分。' : '。';
      }
    }
    return {basis,rows,interpretation};
  }

  root.SmartReportSegments = {summarize};
  if (typeof module!=='undefined' && module.exports) module.exports = root.SmartReportSegments;
})(typeof globalThis==='undefined' ? window : globalThis);
