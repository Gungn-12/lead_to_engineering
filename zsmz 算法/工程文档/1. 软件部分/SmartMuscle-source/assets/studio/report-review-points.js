'use strict';

(function (root) {
  const forms = typeof module !== 'undefined' && module.exports ? require('./form-review.js') : root.SmartFormReview;
  const label = e => e.label || e.detail;
  const decimal = (n, digits = 1) => String(Number(n.toFixed(digits)));
  const duration = e => (e.t1 ?? e.t0) - e.t0;
  const channels = {emg:'肌电', imu:'惯性', flex:'机械输入'};

  function summarize(s = {}) {
    const streams = Object.keys(channels).map(k => s.raw?.[k]).filter(rows => rows?.length);
    if (!streams.length) return {points:[], next:['先采集一段连续信号，再按实际动作阶段留下时间标记。']};
    const start = Math.min(...streams.map(rows => rows[0].t_ms));
    const end = Math.max(...streams.map(rows => rows.at(-1).t_ms));
    const seconds = t => decimal((t - start)/1000, 3);
    const events = (s.events || []).filter(e => Number.isFinite(e?.t0) && e.t0 >= start &&
      (e.t1 == null || Number.isFinite(e.t1)) && duration(e) >= 0 && (e.t1 ?? e.t0) <= end)
      .sort((a,b) => a.t0 - b.t0);
    const points = [];
    const add = (e,title,detail) => points.push({t0:e.t0,t1:e.t1 ?? e.t0,time:e.t1 > e.t0 ? seconds(e.t0)+'–'+seconds(e.t1)+' 秒' : seconds(e.t0)+' 秒', title, detail});
    const next = [];
    const gaps = events.filter(e => e.kind === 'gap');
    if (gaps.length) {
      const longest = gaps.reduce((a,b) => duration(b) > duration(a) ? b : a);
      const key = Object.keys(channels).find(k => String(longest.detail || '').startsWith(k+' '));
      add(longest,'采样连续性', '本场有 '+gaps.length+' 条中断标记。所列为起止间隔最长的一条，'+(channels[key] || '对应通道')+
        '的前后样本相隔 '+decimal(duration(longest),0)+' 毫秒。回看两端的波形和序号，核对该处是否漏收样本。');
      next.push('下次先在设备页观察连续收包和序号，再开始正式记录，并留意同一通道是否再次出现中断。');
    }
    const artifact = events.find(e => e.kind === 'manual' && ['电极运动伪迹','传感器位移'].includes(label(e)));
    const clipped = (s.raw?.emg || []).find(r => r.clipped === true && Number.isFinite(r.t_ms) && r.t_ms >= start && r.t_ms <= end);
    if (artifact || clipped) {
      if (artifact) add(artifact, '人工标出的信号干扰', '此处被标为「'+label(artifact)+'」。对齐肌电和惯性波形，查看突变是否与贴片或臂带移动同时发生。');
      else add({t0:clipped.t_ms}, '首个肌电削顶点', '输入在此达到本场配置的幅值限值。回看原始曲线和相邻动作，核对增益、接触情况和该段有效窗。');
      next.push('重新采集前检查贴片和臂带固定情况，并用同一配置记录短暂静息段，观察是否仍有削顶或突变。');
    }
    if (s.source === 'bench' || s.benchEvidence) {
      if (!next.length) next.push('可在相同采样配置下延长台架记录，比较三路点数与缺号数。');
      return {points, next};
    }

    const ranked = [];
    function candidate(event,title,detail) { if (event) ranked.push({event,title,detail}); }
    const dynamic = !['observation','isometric','grip'].includes(s.protocol?.monitorMode) && !/等长|静息|握力|恢复/.test(s.protocol?.exercise || '');
    const manual = events.find(e => e.kind === 'manual' && label(e) === '完整动作' && e.target === 'quality_drop' && duration(e) > 0);
    if (manual && dynamic) {
      candidate(manual,'人工动作复核标记','这次完整动作被标记为「动作质量下降」。逐帧查看向心和离心阶段，对照本场示范，并核对是否有重叠标签。');
    } else if (dynamic) {
      for (const e of events.filter(e => e.kind === 'video_rep')) {
        const cam = forms.cameraResults({...s,events:[e]});
        if (cam.eligible && cam.passed < cam.eligible) {
          candidate(e,'摄像参考偏离','同步侧面摄像记录到'+Object.keys(cam.issues).join('、')+'。核对该次动作的侧面画面、机位与关节关键点。');
          break;
        }
      }
    }
    const fatigue = events.find(e => e.kind === 'fatigue_trend');
    if (s.config?.fatigueEnabled !== false && s.baseline && fatigue) {
      candidate(fatigue,'肌电联合变化提示','系统记录到肌电幅度升高和中值频率下降。先在同一阶段核对负荷与动作节奏，再对照附近的用力评分，共同解释这段变化。');
    }
    const ratings = events.filter(e => e.kind === 'rpe' && Number.isInteger(e.rpe) && e.rpe >= 6 && e.rpe <= 20);
    if (ratings.length) {
      const peak = ratings.reduce((a,b) => b.rpe > a.rpe ? b : a);
      const preceding = ratings[ratings.indexOf(peak)-1];
      candidate(peak,'最高用力自评', '本场首次记录到最高自评 '+peak.rpe+'/20'+(preceding ? '，上一次为 '+preceding.rpe+'/20（第 '+seconds(preceding.t0)+' 秒）':'')+
        '。回看评分前的肌电和动作阶段，核对当时是在发力、保持还是休息。');
    }
    const motion = dynamic && events.find(e => e.kind === 'quality');
    if (motion) {
      const r = (s.reps || []).find(r => r.t0 === motion.t0 && r.t1 === motion.t1);
      const measured = r && Number.isFinite(r.rom_deg) && Number.isFinite(r.duration_s) ?
        '本次臂带角度行程 '+decimal(r.rom_deg)+'°，用时 '+decimal(r.duration_s,2)+' 秒。' : '';
      candidate(motion, '动作幅度或用时偏离', measured+'IMU 规则标记了与前三次参考不同的动作。回放这一周期与开头示范，核对是行程缩短、用时延长，还是臂带滑动。');
    }
    const omitted = dynamic && events.find(e => ['non_target','incomplete'].includes(e.kind));
    if (omitted) candidate(omitted,'未计入完整重复', omitted.kind === 'non_target' ?
      '分段器记录到长时间保持或非目标运动。对照任务阶段，确认当时是否处于保持、换姿势或组间休息。' :
      '这段运动的幅度或时长未达到分段阈值。对照完整动作的起止位置，复核是否需要补记人工标签。');
    for (const item of ranked.slice(0, Math.max(0,5-points.length))) add(item.event,item.title,item.detail);

    if (!ratings.length) next.push('在任务开始和组末各录一次本人用力评分，保留实际评分时刻，便于比较主观感受与肌电。');
    if (!s.baseline?.rms && s.raw?.emg?.length && s.config?.fatigueEnabled !== false) next.push('下次保持佩戴位置和负荷一致，在正式训练前记录同负荷示范，建立可比的个人肌电参考。');
    if (dynamic && !forms.summarize({...s, events}).eligible) next.push('为动作姿态留一段同场侧面录像，或逐次标记完整动作及复核结果，使报告能统计符合次数。');
    if (!next.length) next.push('下次沿用本场任务、佩戴侧与负荷，在相同阶段评分；随后可在历史记录中复核两场的节律和肌电变化。');
    return {points, next:next.slice(0,3)};
  }
  root.SmartReportReviewPoints = {summarize};
  if (typeof module !== 'undefined' && module.exports) module.exports = root.SmartReportReviewPoints;
})(typeof globalThis !== 'undefined' ? globalThis : window);
