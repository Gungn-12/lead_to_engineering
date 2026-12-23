'use strict';

(function (root) {
  const segments = typeof module !== 'undefined' && module.exports ? require('./report-segments.js') : root.SmartReportSegments;
  const monitor = typeof module !== 'undefined' && module.exports ? require('./monitor.js') : root.SmartMonitor;
  const streams = ['emg', 'imu', 'flex'];
  const channels = {emg:'肌电', imu:'IMU', flex:'机械'};
  const fmt = value => String(Number(value.toFixed(3)));
  const seconds = ms => fmt(ms/1000);
  const timeRange = (a,b,start) => seconds(a-start)+'–'+seconds(b-start)+' 秒';

  function merge(ranges) {
    const merged = [];
    for (const interval of ranges.sort((a,b)=>a[0]-b[0])) {
      const last = merged.at(-1);
      if (last && interval[0]<=last[1]) last[1]=Math.max(last[1],interval[1]);
      else merged.push([...interval]);
    }
    return merged;
  }

  // Each observation contributes once even if a rest phase overlaps a manual rest label.
  function inside(ranges, from, to) {
    let lo=0, hi=ranges.length;
    while (lo<hi) {
      const mid=Math.floor((lo+hi)/2);
      if (ranges[mid][0]<=from) lo=mid+1; else hi=mid;
    }
    return lo>0 && to<=ranges[lo-1][1];
  }

  function marked(s, labels, start, end, phases) {
    if (end<=start) return {count:0,source:'未采得有效时段。',reading:'缺少可定位的区间。'};
    const events=(s.events||[]).filter(e=>Number.isFinite(e.t0) && Number.isFinite(e.t1) &&
      e.t1>e.t0 && e.t0<end && e.t1>start);
    const marks=events.filter(e=>e.kind==='manual' && labels.includes(e.label||e.detail));
    const references=labels.includes('休息') ? events.filter(e=>e.kind==='rest_reference') : [];
    const bounds=[...marks,...references].map(e=>[Math.max(start,e.t0),Math.min(end,e.t1)]);
    const stageRows=(phases?.rows||[]).filter(p=>labels.includes(p.label));
    for (const row of stageRows) bounds.push([start+row.start_s*1000,start+row.end_s*1000]);
    const ranges=merge(bounds);
    if (!ranges.length) return {count:0,source:'本场未标记此类区间。',reading:'缺少已标记区间供比较。'};
    const duration=ranges.reduce((sum,[a,b])=>sum+b-a,0);
    const origin=[marks.length && marks.length+' 条人工标注',stageRows.length && stageRows.length+' 个训练阶段',references.length && references.length+' 个静息参考采集区间'].filter(Boolean).join('、');
    const sample=ranges.slice(0,2).map(([a,b])=>timeRange(a,b,start)).join('、');
    const source=origin+'；合并后 '+ranges.length+' 段，共 '+seconds(duration)+' 秒。'+(ranges.length>2?'最早两段为 ':'时段为 ')+sample+'。';
    const rms=(s.windows||[]).filter(w=>Number.isFinite(w.rms) && w.rms>=0 && w.t1>w.t0 && inside(ranges,w.t0,w.t1));
    const readings=rms.length
      ? rms.length+' 个完整窗，肌电 RMS 均值 '+fmt(rms.reduce((sum,w)=>sum+w.rms,0)/rms.length)+' μV。'
      : '该类区间没有完整的有效肌电窗。';
    const motion=(s.reps||[]).filter(r=>Number.isFinite(r.t0) && r.t1>r.t0 && inside(ranges,r.t0,r.t1)).length;
    return {count:ranges.length,source,reading:readings+(motion?' 区间内算法还划出了 '+motion+' 次完整动作，需复核动作归类。':'')};
  }

  function lowAngularSpeed(s, start) {
    const rows=s.raw?.imu||[], fs=s.config?.imuFs, limit=s.config?.exitDps;
    if (!rows.length || !Number.isFinite(fs) || fs<=0 || !Number.isFinite(limit) || limit<=0) return '';
    const threshold=limit*Math.PI/180, maxStep=1.3*1000/fs;
    let run=null, last=null, first=null, count=0, total=0, valid=0;
    function finish() {
      if (run!==null && last.t_ms-run>=1000) {
        count++;
        total+=last.t_ms-run;
        first??=[run,last.t_ms];
      }
      run=null;
    }
    for (const sample of rows) {
      const measured=[sample.t_ms,sample.gx,sample.gy,sample.gz].every(Number.isFinite);
      if (last && (last.segment!==sample.segment || sample.t_ms<=last.t_ms || sample.t_ms-last.t_ms>maxStep ||
          (Number.isSafeInteger(sample.seq) && Number.isSafeInteger(last.seq) && sample.seq!==last.seq+1))) finish();
      if (measured) valid++;
      if (measured && Math.hypot(sample.gx,sample.gy,sample.gz)<=threshold) run??=sample.t_ms;
      else finish();
      last=sample;
    }
    finish();
    if (valid<2) return '';
    const rule='按三轴合成角速度 ≤ '+fmt(limit)+' °/秒且连续至少 1 秒筛查';
    return rule+'，可定位 '+count+' 段低角速度片段'+(count?'，共 '+seconds(total)+' 秒，首段 '+timeRange(...first,start):'')+'。低角速度也可出现在等长发力时。';
  }

  function sampling(s, start, end) {
    const active=streams.filter(k=>s.raw?.[k]?.length);
    const missing=streams.filter(k=>!active.includes(k)).map(k=>channels[k]);
    const rejected=streams.filter(k=>Number.isSafeInteger(s.stats?.[k]?.invalid) && s.stats[k].invalid>0)
      .map(k=>channels[k]+' '+s.stats[k].invalid+' 点');
    const gaps=(s.events||[]).filter(e=>e.kind==='gap' && Number.isFinite(e.t0) && e.t1>e.t0 && e.t0>=start && e.t1<=end)
      .sort((a,b)=>a.t0-b.t0);
    const signal=missing.length?'本场缺少'+missing.join('、')+'通道。':'三路均有样本。';
    const excluded=rejected.length?'另有无效输入被拒收：'+rejected.join('、')+'。':'';
    const counted=active.filter(k=>Number.isSafeInteger(s.stats?.[k]?.gaps) && s.stats[k].gaps>0);
    const gapTotals=counted.length ? '采集中断计数为'+counted.map(k=>channels[k]+' '+s.stats[k].gaps+' 次').join('，')+'。' : '';
    const gap=gaps[0];
    const channel=gap && streams.find(k=>String(gap.detail||'').startsWith(k+' '));
    const location=gap ? '记录到 '+gaps.length+' 条中断，首条'+(channel?'在'+channels[channel]+'通道':'')+'，'+timeRange(gap.t0,gap.t1,start)+'。' :
      active.length?'事件表中没有可定位的中断。':'没有可核查的采样时间范围。';
    const known=active.filter(k=>Number.isSafeInteger(s.stats?.[k]?.missing) && s.stats[k].missing>=0);
    const counts=known.length ? '序号缺失样本数：'+known.map(k=>channels[k]+' '+s.stats[k].missing+' 点').join('，')+'。' : '本场没有可核查的通道缺号计数。';
    const board=s.protocol?.boardCapture;
    const link=board && Number.isSafeInteger(board.blocks) && board.blocks>=0 && Number.isSafeInteger(board.errors) && board.errors>=0 ?
      '本场 SMB1 成功处理 '+board.blocks+' 包，异常 '+board.errors+' 包。' :
      s.source==='public'?'本场为公开数据回放，缺少原设备的发送与接收包日志。':'缺少同场板端与接收端的包级对照记录。';
    return [
      ['数据缺失与采样中断',signal+excluded,gapTotals+location,'缺口两端分开解读。记录时段内缺少某路输入时，该路指标保留为空。'],
      ['丢包与序号缺失',counts,link,'每个包可能包含多路、多个样本。判定链路丢包率需要比对同一时段的发送与接收包序号。']
    ];
  }

  function summarize(s={}, phases) {
    const data=streams.map(k=>s.raw?.[k]).filter(a=>a?.length && Number.isFinite(a[0].t_ms) && Number.isFinite(a.at(-1).t_ms));
    const start=data.length ? Math.min(...data.map(a=>a[0].t_ms)) : 0;
    const end=data.length ? Math.max(...data.map(a=>a.at(-1).t_ms)) : 0;
    const phaseSummary=phases || segments.summarize(s);
    const categories=[
      ['运动伪迹',['电极运动伪迹','运动伪迹'],'查看运动瞬间有无肌电幅度突变。人工伪迹标注提示这些窗口需单独复核。'],
      ['休息或静止',['休息','静止','静息','静息准备','组间休息'],'静息读数可作同配置背景参考。等长发力也可能很少移动，归类需要任务标记。'],
      ['体位切换',['体位切换'],'切换姿势会改变惯性轴方向和肌电采样位置。对照切换前后同一动作。'],
      ['转身',['转身'],'全身转动也会产生角速度峰。对照原始 IMU 或视频，核查是否被计为目标动作。'],
      ['传感器位移',['传感器位移'],'电极和臂带相对皮肤的位置可能改变。分开查看位移前后基线和动态幅度。']
    ];
    const rows=sampling(s,start,end);
    const counts={};
    for (const [name,labels,note] of categories) {
      const observation=marked(s,labels,start,end,phaseSummary);
      counts[name]=observation.count;
      const lowSpeed=name==='休息或静止' ? lowAngularSpeed(s,start) : '';
      rows.push([name,observation.source,observation.reading+(lowSpeed?' '+lowSpeed:''),note]);
    }
    let clipCount=0, firstClip=null;
    for (const sample of s.raw?.emg||[]) {
      if (sample.clipped===true && Number.isFinite(sample.t_ms)) {
        clipCount++;
        firstClip??=sample.t_ms;
      }
    }
    if (clipCount) rows[2][2]+=' 全场另检测到肌电削顶 '+clipCount+' 点，首个在 '+seconds(firstClip-start)+' 秒。削顶只表明输入达到量程限值。';
    const unassigned=(s.events||[]).filter(e=>e.kind==='non_target' && Number.isFinite(e.t0) && e.t1>e.t0 && e.t0>=start && e.t1<=end).sort((a,b)=>a.t0-b.t0);
    const attention=unassigned.length?'算法另提示 '+unassigned.length+' 段可能的非目标运动，首段在 '+timeRange(unassigned[0].t0,unassigned[0].t1,start)+'。具体类别需要结合当时任务或录像确认。':'';
    const lagCount=monitor.calibratedFlex(s.config) && s.raw?.emg?.length ? (s.reps||[]).filter(r=>Number.isFinite(r.flex?.lag_s)).length : 0;
    const flex=s.raw?.flex?.length && s.config?.mechanicalKind!=='fmg';
    const limits=[
      ['汗液','本场未测量出汗量。','出汗可能改变贴片接触或引起滑动。幅度突然变化时可对照同场佩戴记录。'],
      ['皮肤阻抗','本场无皮肤与电极接触阻抗读数。','接触状态会影响信号幅度和噪声。跨场比较需核对电极位置、皮肤准备和静息基线。'],
      ['姿态变化',counts['体位切换']?'本场有 '+counts['体位切换']+' 段体位切换标记。':'本场没有体位切换区间标记。','IMU 记录佩戴节段的运动。判断全身动作是否符合示范，还需核对机位可见的关节或独立标注。'],
      ['传感器位移',counts['传感器位移']?'本场有 '+counts['传感器位移']+' 段位移标记。':'本场没有传感器位移区间标记。','位置变化会改变肌电采样区域、惯性主轴和柔性传感器的初始张力。重贴后应重新记录基线。'],
      ['柔性传感器迟滞',!flex?'本场缺少柔性形变通道。':lagCount?lagCount+' 次动作有形变与肌电的峰值时差。':'缺少可配对的逐次形变与肌电峰值时差。','材料加载与卸载时的响应可能不同。解释形变滞后或恢复变慢时，需对照同一传感器的往返标定。']
    ];
    return {rows,attention,limits};
  }

  function html(s, {section,table}, phases) {
    const result=summarize(s,phases);
    return section('缺失、丢包与非目标片段',
      '<p>时间从本场首个采样点算起。每类标记分别合并重叠区间，再汇总完整落在区间内的肌电窗和动作。同一时刻可以有多类标记。</p>'+
      table(['检查项','本场记录','可核对的观测','对训练解读的影响'],result.rows)+
      (result.attention?'<p>'+result.attention+'</p>':''))+
      section('多模态解释边界',table(['影响因素','本场证据','怎样核对'],result.limits));
  }

  root.SmartReportContext={summarize,html};
  if (typeof module!=='undefined' && module.exports) module.exports=root.SmartReportContext;
})(typeof globalThis!=='undefined'?globalThis:window);
