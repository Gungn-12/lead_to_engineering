'use strict';

(function (root) {
  const CURL = '肘屈伸';
  const PUSH = '俯卧撑';
  const RULE_VERSION = 'side-view-v1';
  const mean = xs => xs.reduce((sum, value) => sum + value, 0) / xs.length;
  const positive = n => Number.isFinite(n) && n > 0;
  const finiteAngle = n => Number.isFinite(n) && n >= 0 && n <= 180;

  function checkPose(task, metrics) {
    const hits = [];
    if (task === CURL && positive(metrics.reference_rom_deg) && positive(metrics.rom_deg)) {
      if (metrics.rom_deg < 0.8 * metrics.reference_rom_deg) {
        hits.push({code:'short_rom', label:'肘部幅度缩小', detail:'本次角度行程低于前三次示范中位数的 80%', level:'warn'});
      }
    } else if (task === PUSH && finiteAngle(metrics.elbow_min_deg) && finiteAngle(metrics.torso_at_min_deg)) {
      if (metrics.elbow_min_deg < 75 || metrics.elbow_min_deg > 130) {
        hits.push({code:'elbow', label:'最低点肘角超出参考', detail:'最低点肘角 ' + Math.round(metrics.elbow_min_deg) + '°，参考 75–130°', level:'warn'});
      }
      if (metrics.torso_at_min_deg < 165) {
        hits.push({code:'torso', label:'最低点躯干偏离直线', detail:'肩、髋、踝夹角 ' + Math.round(metrics.torso_at_min_deg) + '°，参考至少 165°', level:'warn'});
      }
    } else return null;
    return {hits, severity:hits.length ? 'warn' : 'ok'};
  }

  function dynamicTask(s) {
    const p = s.protocol || {};
    return s.source !== 'bench' && !s.benchEvidence &&
      !['isometric','observation','grip'].includes(p.monitorMode) && !/等长|静息|握力|恢复观察/.test(p.exercise || '');
  }

  function rhythmSummary(s, dynamic) {
    if (!dynamic) return {value:'此任务不评动态节律', detail:'节律比较需要连续的动态重复。'};
    const times = (s.reps || []).map(rep => rep.duration_s).filter(positive);
    if (times.length < 3) return {value:'节律数据不足', detail:'IMU 已识别 ' + times.length + ' 次完整动作，至少 3 次才能描述节拍波动。'};
    const average = mean(times);
    const cv = 100 * Math.sqrt(mean(times.map(t => (t - average) ** 2))) / average;
    const firstThree = (s.reps || []).slice(0,3).map(r => r.rom_deg);
    const later = (s.reps || []).slice(3).map(r => r.rom_deg).filter(positive);
    let amplitude = '';
    if (firstThree.length === 3 && firstThree.every(positive) && later.length) {
      const reference = firstThree.sort((a,b)=>a-b)[1];
      const kept = later.filter(value => value >= .8 * reference).length;
      amplitude = ' 后续 ' + later.length + ' 次中有 ' + kept + ' 次的臂带角度行程达到前三次中位数的 80%。';
    }
    return {value:'平均 ' + average.toFixed(1) + ' 秒/次', detail:'IMU 识别 ' + times.length + ' 次完整动作，时长变异系数 ' + cv.toFixed(1) + '%。数值越小，节奏越一致。' + amplitude};
  }

  function manualResults(events) {
    const labels = events.filter(e => e.kind === 'manual' && (e.label || e.detail) === '完整动作' &&
      ['standard','quality_drop'].includes(e.target) && Number.isFinite(e.t0) && Number.isFinite(e.t1) && e.t1 > e.t0)
      .sort((a,b) => a.t0 - b.t0 || a.t1 - b.t1);
    // An overlapping group cannot establish how many distinct repetitions were assessed.
    const valid = [];
    let excluded = 0;
    for (let i = 0; i < labels.length;) {
      const first = labels[i++];
      let end = first.t1;
      const group = [first];
      while (i < labels.length && labels[i].t0 < end) {
        end = Math.max(end, labels[i].t1);
        group.push(labels[i++]);
      }
      if (group.every(e => e.t0 === first.t0 && e.t1 === first.t1 && e.target === first.target)) valid.push(first);
      else excluded += group.length;
    }
    return {eligible:valid.length, passed:valid.filter(e => e.target === 'standard').length, excluded};
  }

  function cameraResults(s) {
    const events = s.events || [];
    const protocol = s.protocol || {};
    const task = protocol.exercise === PUSH ? PUSH : /肘屈伸/.test(protocol.exercise || '') ? CURL : '';
    const side = ({右:'right', 左:'left', right:'right', left:'left'})[protocol.side];
    const canUseCamera = dynamicTask(s) && s.source !== 'public';
    const matches = e => canUseCamera && e.session_id && e.session_id === s.id && e.pose_source === 'live_capture' &&
      e.task === task && side && e.side === side && e.pose_rule === RULE_VERSION;
    const records = events.filter(e => e.kind === 'video_rep');
    const eligible = [], issues = {};
    let referenceCount = 0;
    for (const e of records) {
      if (!matches(e)) continue;
      if (task === CURL && e.reference_rep) { referenceCount++; continue; }
      const form = checkPose(task, e);
      if (!form) continue;
      eligible.push(form);
      for (const hit of form.hits) issues[hit.label] = (issues[hit.label] || 0) + 1;
    }
    return {
      task, eligible:eligible.length, passed:eligible.filter(f => !f.hits.length).length, referenceCount, issues,
      excluded:records.length - eligible.length - referenceCount,
      occlusions:events.filter(e => e.kind === 'video_occlusion' && matches(e)).length
    };
  }

  function summarize(s) {
    const p = s.protocol || {};
    const bench = s.source === 'bench' || Boolean(s.benchEvidence);
    const dynamic = dynamicTask(s);
    const report = {title:'动作姿态', value:'尚无可评动作', detail:'', next:'', source:'', eligible:0, passed:0, rate:null, excluded:0, rhythm:rhythmSummary(s, dynamic)};
    if (bench) return {...report, value:'台架未记录人体动作', detail:'本次记录可验证运动通道。', next:'完成一次佩戴采集并同步开启侧面摄像。'};
    if (!dynamic) return {...report, value:'此任务不评动态姿态', detail:'本场记录的是' + (p.exercise || '静态任务') + '，动态重复的姿态规则不适用。'};
    const annotations = manualResults(s.events || []);
    const cam = cameraResults(s);
    const percent = (passed, total) => Math.round(100 * passed / total);
    if (annotations.eligible) {
      const rate = percent(annotations.passed, annotations.eligible);
      return {...report, ...annotations, rate, source:'人工逐次复核', value:'人工标为规范 ' + rate + '%',
        detail:'在 ' + annotations.eligible + ' 次独立标注的完整动作中，' + annotations.passed + ' 次标为规范、' + (annotations.eligible - annotations.passed) + ' 次标为质量下降。' +
          (annotations.excluded ? '另有 ' + annotations.excluded + ' 条重叠或冲突标签待复核。' : '') +
          (cam.eligible ? '摄像规则独立评估了 ' + cam.eligible + ' 次，其中 ' + cam.passed + ' 次符合参考。' : ''),
        next:annotations.passed < annotations.eligible ? '打开片段回放，定位标为「动作质量下降」的区间。' : '可继续复核其余完整动作，扩大人工标注覆盖。'};
    }
    if (cam.eligible) {
      const rate = percent(cam.passed, cam.eligible);
      const issues = Object.entries(cam.issues).map(([label,n]) => label + ' ' + n + ' 次').join('、');
      const reference = cam.task === PUSH ? '最低点侧面肘角 75–130°，同时肩、髋、踝夹角至少 165°。' :
        '角度行程达到同组前三次示范中位数的 80%。' + (p.referenceConfirmed === '已由指导者确认本次示范' ? '已记录指导者示范确认。' : '示范姿态尚待指导者确认。');
      return {...report, ...cam, rate, source:'同步侧面摄像', value:(cam.task === PUSH ? '姿态规则符合 ' : '肘部幅度达参考 ') + rate + '%',
        detail:cam.passed + ' / ' + cam.eligible + ' 次完整动作符合参考。' + reference + (issues ? issues + '。' : '') +
          (cam.occlusions ? '遮挡中断识别 ' + cam.occlusions + ' 段。' : '') + (cam.excluded ? '另有 ' + cam.excluded + ' 条视觉动作记录缺少匹配证据。' : ''),
        next:issues ? '在侧面录像中先复核' + Object.entries(cam.issues).sort((a,b) => b[1]-a[1])[0][0] + '的动作。' : '可用同机位录像逐次人工复核，检查摄像规则与实际动作是否一致。'};
    }
    const reason = annotations.excluded ? '人工标签有重叠或冲突，需先复核相应区间。' : cam.referenceCount ?
      '已记录 ' + cam.referenceCount + ' 次肘屈伸示范，后续完整动作才进入比较。' : cam.occlusions ?
      '摄像关键点出现遮挡，没有可比较的完整动作。' : cam.excluded ?
      '已有视觉动作记录，缺少与本场匹配的任务、侧别或有效测量。' : '本场缺少同步侧面姿态记录和逐次动作复核标签。';
    return {...report, excluded:cam.excluded + annotations.excluded, detail:reason,
      next:'可在采集中选择相同任务与侧别开启摄像；已有同场录像时，在片段回放标记「完整动作」并选择动作质量标签。'};
  }

  root.SmartFormReview = {RULE_VERSION, checkPose, cameraResults, summarize};
  if (typeof module !== 'undefined' && module.exports) module.exports = root.SmartFormReview;
})(typeof globalThis === 'undefined' ? window : globalThis);
