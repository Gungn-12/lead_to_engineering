'use strict';

(function (root) {
  const monitor = typeof module !== 'undefined' && module.exports ? require('./monitor.js') : root.SmartMonitor;
  const esc = text => String(text).replace(/[&<>"']/g, ch => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[ch]));
  const number = (value, digits=2) => String(Number(value.toFixed(digits)));
  const msPerWindow = 4000;

  function locate(s, first, last) {
    const events = (s.events || []).filter(e => Number.isFinite(e?.t0) && e.t0 >= first && e.t0 <= last);
    const ratings = events.filter(e => e.kind === 'rpe' && Number.isInteger(e.rpe) && e.rpe >= 6 && e.rpe <= 20);
    if (ratings.length) {
      const peak = ratings.reduce((a,b) => (b.rpe > a.rpe || (b.rpe === a.rpe && b.t0 < a.t0)) ? b : a);
      return {anchor:peak.t0, desired:peak.t0-msPerWindow, reason:'选取本场首次最高用力自评（'+peak.rpe+'/20）附近的采样，可与评分时刻对齐。', marker:'用力自评'};
    }
    const deviation = events.find(e => ['quality','fatigue_trend'].includes(e.kind) && Number.isFinite(e.t1) && e.t1 > e.t0 && e.t1 <= last);
    if (deviation) return {anchor:deviation.t0, desired:deviation.t0-1000, reason:'选取'+(deviation.kind==='quality'?'动作幅度或用时偏离参考':'肌电幅度与频率联合变化')+'提示的起点附近，可查看提示出现前后的波形。', marker:'规则提示起点'};
    return {anchor:first, desired:first, reason:'本场未记录可定位的用力评分或参考偏离事件，展示记录开始时的采样。', marker:'记录开始'};
  }

  // Raw channel arrays are stored in ascending board-clock order.
  function samplesBetween(rows, a, b) {
    let lo=0, hi=rows.length;
    while (lo<hi) {
      const mid=(lo+hi)>>>1;
      if (rows[mid].t_ms < a) lo=mid+1; else hi=mid;
    }
    const start=lo;
    while (lo<rows.length && rows[lo].t_ms<=b) lo++;
    return rows.slice(start,lo);
  }

  function trace(rows, channel, start, end, marker) {
    const xs = rows.filter(p=>Number.isFinite(p[channel.field]));
    if (!xs.length) return '';
    let low=Infinity, high=-Infinity;
    for (const p of xs) { low=Math.min(low,p[channel.field]); high=Math.max(high,p[channel.field]); }
    const x = t => 1+598*(t-start)/Math.max(1,end-start);
    const y = p => high>low ? 52-46*(p[channel.field]-low)/(high-low) : 29;
    const cmd = (letter,p) => letter+number(x(p.t_ms),2)+' '+number(y(p),2);
    const intervals = [];
    if (!(channel.fs>0)) {
      for (let i=1;i<rows.length;i++) {
        const dt=rows[i].t_ms-rows[i-1].t_ms;
        if(dt>0) intervals.push(dt);
      }
      intervals.sort((a,b)=>a-b);
    }
    const period = channel.fs>0 ? 1000/channel.fs : (intervals[Math.floor((intervals.length-1)/2)] || Infinity);
    const path=[];
    let bucket=-1, lineStart=true, previous=null, head=null, tail=null, min=null, max=null;
    // Bound the vector length while retaining both extremes in temporal order within each display bin.
    function flush() {
      if (!head) return;
      const points=[...new Set([head,min,max,tail])].sort((a,b)=>a.t_ms-b.t_ms);
      for (const p of points) {
        path.push(cmd(lineStart?'M':'L',p));
        if (lineStart) path.push('h0.01'); // Show a singleton segment as a round point.
        lineStart=false;
      }
      head=null;
    }
    for (const p of rows) {
      const gap=previous && (p.segment!==previous.segment ||
        (Number.isFinite(p.seq) && Number.isFinite(previous.seq) && p.seq!==previous.seq+1) ||
        p.t_ms-previous.t_ms>1.5*period || p.t_ms<=previous.t_ms);
      if (gap || !Number.isFinite(p[channel.field])) { flush(); lineStart=true; previous=null; }
      if (!Number.isFinite(p[channel.field])) continue;
      const bin=Math.floor(x(p.t_ms)/4);
      if (bin!==bucket) flush();
      if (!head) { head=p; min=p; max=p; }
      if (p[channel.field]<min[channel.field]) min=p;
      if (p[channel.field]>max[channel.field]) max=p;
      tail=p; previous=p; bucket=bin;
    }
    flush();
    const markerX=number(x(marker),2);
    const chart='<svg viewBox="0 0 600 57" preserveAspectRatio="none" role="img" aria-label="'+esc(channel.title)+'随时间变化" style="width:100%;height:58px;display:block;background:#f3f7f0">'+
      '<path d="M0 29H600" stroke="#d8e3d5" vector-effect="non-scaling-stroke"/>'+
      '<path d="M'+markerX+' 0V57" stroke="#596b5b" stroke-dasharray="3 3" vector-effect="non-scaling-stroke"/>'+
      '<path data-trace="'+channel.key+'" d="'+path.join('')+'" fill="none" stroke="'+channel.color+'" stroke-width="1.15" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg>';
    return '<div style="break-inside:avoid;margin:9px 0"><b>'+esc(channel.title)+'</b> <small>'+esc(number(low,3)+' 至 '+number(high,3)+' '+channel.unit)+' · '+xs.length+' 点</small>'+chart+'</div>';
  }

  function html(s={}) {
    if (s.source==='bench'||s.benchEvidence) return '';
    const data=s.raw||{}, config=s.config||{};
    const present=['emg','imu','flex'].filter(k=>data[k]?.length && Number.isFinite(data[k][0].t_ms) && Number.isFinite(data[k].at(-1).t_ms));
    const heading='<section class="report-section" id="trace-evidence"><h2>同一时刻的信号证据</h2>';
    if (!present.length) return heading+'<p>记录中没有带有效设备时间的原始肌电、IMU 或机械通道样本，无法绘制同步波形。请载入保留原始采样的完整记录。</p></section>';
    const first=Math.min(...present.map(k=>data[k][0].t_ms)),last=Math.max(...present.map(k=>data[k].at(-1).t_ms));
    const selection=locate(s,first,last);
    const start=Math.max(first,Math.min(selection.desired,last-msPerWindow)), end=Math.min(start+msPerWindow,last);
    const secs=t=>number((t-first)/1000,3)+' 秒';
    const fmg=config.mechanicalKind==='fmg';
    const calibrated=monitor.calibratedFlex(config);
    const channels=[
      {key:'emg',title:'电极处原始肌电',unit:'μV',field:'value',color:'#17744c',fs:config.emgFs},
      {key:'imu',title:'IMU 主轴角速度',unit:'°/s',field:'rate',color:'#27658a',fs:config.imuFs},
      {key:'flex',title:fmg?'FMG 压力传感器读数':calibrated?'标定局部形变':'机械输入原始读数',unit:calibrated?'mm':String(config.flexUnit||'原始单位'),field:calibrated?'mm':'value',color:'#9a6229',fs:config.flexFs}
    ];
    const plots=[], missing=[], unavailable=[];
    for (const channel of channels) {
      if (!present.includes(channel.key)) {
        missing.push(channel.title);
        continue;
      }
      const plot=trace(samplesBetween(data[channel.key],start,end),channel,start,end,selection.anchor);
      if (plot) plots.push(plot);
      else unavailable.push(channel.title);
    }
    const notes=[];
    if (missing.length) notes.push(missing.join('、')+'缺少带设备时间的原始记录。');
    if (unavailable.length) notes.push(unavailable.join('、')+'在所选时段内没有可绘制的有效值。');
    if (last===first) notes.push('本场原始读数仅覆盖一个采样时刻，时间变化需更多连续采样。');
    const ticks=[...new Set([start,(start+end)/2,end])].map(t=>'<span>'+secs(t)+'</span>').join('');
    return heading+'<p>'+esc(selection.reason)+' 时间均从本场首个采样点起算。</p>'+
      (plots.length ? plots.join('')+'<div style="display:flex;justify-content:space-between;font-size:12px">'+ticks+'</div><p class="caption">竖虚线标出'+esc(selection.marker)+'（第 '+secs(selection.anchor)+'）。各路共用横轴，各自显示本段最小值和最大值。图线按时间分箱保留极值，遇到断流或无效值分开绘制。</p>' : '')+
      (notes.length ? '<p class="caption">'+esc(notes.join(''))+'</p>' : '')+'</section>';
  }

  root.SmartReportTraces={html};
  if(typeof module!=='undefined' && module.exports)module.exports=root.SmartReportTraces;
})(typeof globalThis!=='undefined'?globalThis:window);
