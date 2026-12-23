'use strict';

(function(root) {
  const monitor=root.SmartMonitor || (typeof require==='function' && require('./monitor.js'));
  const insights=root.SmartInsights || (typeof require==='function' && require('./insights.js'));

  function correlationRow(name, pairs, unavailable) {
    const count=pairs.length;
    if (unavailable || count<3) {
      const reason=unavailable || (count ? '至少需要 3 次评分各自配到这项指标。' : '有效评分前的对应时段缺少此项测量。');
      return [name,count,'—',reason];
    }
    const mx=pairs.reduce((total,p)=>total+p[0],0)/count;
    const my=pairs.reduce((total,p)=>total+p[1],0)/count;
    let xx=0, yy=0, xy=0;
    for (const [x,y] of pairs) {
      xx+=(x-mx)**2; yy+=(y-my)**2; xy+=(x-mx)*(y-my);
    }
    if (pairs.every(p=>p[0]===pairs[0][0]) || !xx) return [name,count,'—','这些配对评分相同，相关系数无定义。'];
    if (pairs.every(p=>p[1]===pairs[0][1]) || !yy) return [name,count,'—','这些配对中的指标值相同，相关系数无定义。'];
    const r=Math.max(-1,Math.min(1,xy/(Math.sqrt(xx)*Math.sqrt(yy))));
    if (!Number.isFinite(r)) return [name,count,'—','指标超出可计算的数值范围。'];
    const direction=Math.abs(r)<0.3 ? '系数接近零，这批记录的线性关联较弱。' :
      r>0 ? '较高评分倾向配到较大的指标值。' : '较高评分倾向配到较小的指标值。';
    return [name,count,(Math.abs(r)<0.005 ? 0 : r).toFixed(2),direction];
  }

  function deformation(s, start, end, previous) {
    const fs=s.config.flexFs;
    if (!(fs>0) || !Number.isFinite(fs) || end<=start) return null;
    // A datapoint exactly at the earlier rating belongs to that earlier rating.
    const points=monitor.range(s,'flex',start,end).filter(p=>p.t_ms>previous);
    if (!monitor.clean(points,fs,start,end)) return null;
    let min=Infinity,max=-Infinity;
    for (let i=0;i<points.length;i++) {
      const p=points[i];
      if (!Number.isFinite(p.mm) || (i>0 && (p.t_ms<=points[i-1].t_ms || p.t_ms-points[i-1].t_ms>1500/fs))) return null;
      min=Math.min(min,p.mm);max=Math.max(max,p.mm);
    }
    return max-min;
  }

  function summarize(s={}) {
    const raw=s.raw||{};
    const streams=['emg','imu','flex'].map(k=>raw[k]).filter(a=>a?.length && Number.isFinite(a[0].t_ms) && Number.isFinite(a.at(-1).t_ms));
    if (s.source==='bench' || s.benchEvidence || !streams.length)
      return {headline:'本场缺少可供配对的人体记录。',evidence:'配对需要同场采样和本人填写的 Borg 6–20 评分。',rows:[]};
    const start=Math.min(...streams.map(a=>a[0].t_ms)),end=Math.max(...streams.map(a=>a.at(-1).t_ms));
    const unique=new Map();
    for (const e of s.events||[]) {
      if (e.kind==='rpe' && Number.isInteger(e.rpe) && e.rpe>=6 && e.rpe<=20 && Number.isFinite(e.t0) && e.t0>=start && e.t0<=end)
        unique.set(e.t0,e);
    }
    const events=[...unique.values()].sort((a,b)=>a.t0-b.t0);
    const validWindows=(s.windows||[]).filter(w=>Number.isFinite(w.t0) && Number.isFinite(w.t1) &&
      w.t0>=start && w.t1<=end && w.t1>w.t0).map(w=>({
        t0:w.t0,t1:w.t1,rms:Number.isFinite(w.rms)&&w.rms>=0?w.rms:null,mdf:Number.isFinite(w.mdf)&&w.mdf>=0?w.mdf:null
      }));
    const emg=insights.rpeAssociation({windows:validWindows,events}).rows;
    const pairs={rms:[],mdf:[],duration:[],flex:[]};
    for (const point of emg) {
      for (const key of ['rms','mdf']) if (Number.isFinite(point[key])) pairs[key].push([point.rpe,point[key]]);
    }
    const dynamic=monitor.mode(s)==='dynamic';
    const c=s.config||{};
    const calibrated=monitor.calibratedFlex(c);
    let previous=-Infinity;
    for (const e of events) {
      const from=Math.max(start,e.t0-5000,previous);
      if (dynamic && raw.imu?.length) {
        const reps=(s.reps||[]).filter(r=>Number.isFinite(r.t0) && Number.isFinite(r.t1) && r.t0>=from &&
          r.t1<=e.t0 && r.t1>r.t0 && Number.isFinite(r.duration_s) && r.duration_s>0);
        if (reps.length) pairs.duration.push([e.rpe,reps.reduce((t,r)=>t+r.duration_s,0)/reps.length]);
      }
      if (calibrated && raw.flex?.length) {
        const amplitude=deformation(s,from,e.t0,previous);
        if (Number.isFinite(amplitude)) pairs.flex.push([e.rpe,amplitude]);
      }
      previous=e.t0;
    }
    const rows=[
      correlationRow('肌电幅度 RMS（μV）',pairs.rms,!raw.emg?.length && !pairs.rms.length?'缺少可用肌电记录。':''),
      correlationRow('肌电中值频率 MDF（Hz）',pairs.mdf,!raw.emg?.length && !pairs.mdf.length?'缺少可用肌电记录。':''),
      correlationRow('完整动作时长（秒/次）',pairs.duration,!dynamic?'本场任务不评动态重复。':!raw.imu?.length?'缺少惯性运动通道。':''),
      correlationRow('标定形变峰峰值（mm）',pairs.flex,c.mechanicalKind==='fmg'?'本场记录的是压力通道。':!raw.flex?.length?'缺少机械输入通道。':!calibrated?'需先建立毫米标定。':'')
    ];
    const calculated=rows.filter(row=>row[2]!=='—').length;
    const headline=events.length ? '记录内有 '+events.length+' 个有效评分时刻，'+(calculated ? calculated+' 项指标可计算与评分的相关系数。' : '当前可配对的数据不足以计算相关系数。') : '本场没有时轴范围内的有效本人评分。';
    return {headline,rows,evidence:'每次评分匹配此前最多 5 秒，起点最早到前一次评分。同一时刻取最后一次有效评分。肌电取完整窗均值，动作取完整重复的平均时长，形变取连续毫米读数的最大值与最小值之差。每项每次评分最多贡献一个配对。表中 r 为本场 Pearson 线性相关系数，可能受动作阶段、负荷和训练时间共同影响。'};
  }

  root.SmartReportAssociations={summarize};
  if (typeof module!=='undefined' && module.exports) module.exports=root.SmartReportAssociations;
})(typeof globalThis==='undefined' ? window : globalThis);
