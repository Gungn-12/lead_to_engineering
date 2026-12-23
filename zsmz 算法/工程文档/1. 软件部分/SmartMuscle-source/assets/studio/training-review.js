'use strict';

(function (root) {
  const monitor = root.SmartMonitor || (typeof require === 'function' && require('./monitor.js'));
  const titles = {effort:'这次练得有多吃力？', activation:'佩戴处的肌肉有多活跃？', change:'后段的肌电表现有何变化？'};
  const fmt = (value, places = 1) => Number(value.toFixed(places)).toString();
  const card = (key, value, interpretation, evidence, available = true) =>
    ({title:titles[key], value, interpretation, evidence, available});

  function median(values) {
    const sorted = values.slice().sort((a, b) => a - b);
    const middle = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
  }

  function sessionRange(s) {
    const channels = ['emg', 'imu', 'flex'].map(key => s.raw?.[key]).filter(data => data?.length);
    if (!channels.length) return null;
    return {start:Math.min(...channels.map(data => data[0].t_ms)),
      end:Math.max(...channels.map(data => data.at(-1).t_ms))};
  }

  function effortReview(events, range, windows, source) {
    const ratings = events.filter(e => e.kind === 'rpe' && Number.isInteger(e.rpe) &&
      e.rpe >= 6 && e.rpe <= 20 && Number.isFinite(e.t0) && e.t0 >= range.start && e.t0 <= range.end).sort((a,b) => a.t0-b.t0);
    const last = ratings.at(-1);
    if (!last) return card('effort', '缺少本人评分', '可在组末记录一次 6–20 分的用力感，再与肌电趋势一起复核。', '本场采样时间内有效 RPE 记录 0 条。', false);
    const first = ratings[0];
    const diff = last.rpe - first.rpe;
    const change = diff ? (diff > 0 ? '高了 ' : '低了 ') + Math.abs(diff) + ' 分' : '相同';
    const subject = source === 'public' ? '示例训练者' : '训练者';
    const when = fmt((last.t0 - range.start) / 1000) + ' 秒';
    const windowsBefore = windows.filter(w => w.t0 >= Math.max(last.t0 - 5000, ratings.at(-2)?.t0 ?? -Infinity) && w.t1 <= last.t0);
    const alignment = windowsBefore.length ? '评分前 5 秒内有 ' + windowsBefore.length + ' 个对应肌电窗。' : '评分前 5 秒内缺少对应肌电窗。';
    const label = last.rpe === 20 ? '量表最高分' : last.rpe === 6 ? '量表最低分' : '末次自评';
    return card('effort', last.rpe + ' / 20 · ' + label,
      subject + '在第 ' + when + '记录了这次感受。' + (ratings.length > 1 ? '与首次的 ' + first.rpe + ' 分相比，末次' + change + '。' : '这次评分反映该时刻的感受。'),
      'Borg 6–20 量表，共 ' + ratings.length + ' 次自评。' + alignment);
  }

  function choosePhase(s, range) {
    const phases = monitor.phases(s);
    const training = phases.filter(p => ['动态训练','等长保持'].includes(p.phase || p.detail)).at(-1);
    if (training) return {start:training.t0, end:training.t1, name:'最近一段' + (training.phase || training.detail)};
    if (phases.length) return null;
    return {...range, name:s.source === 'public' ? '公开任务全程' : '本场全程（未分组）'};
  }

  function activationReview(s, phase, windows) {
    const missing = phase ? '该时段缺少有效肌电窗。' : '尚未标记动态训练或等长保持。';
    if (!windows.length) return card('activation', '待采集训练段', missing, '连续有效肌电满 2 秒后可以计算活动水平。', false);
    const level = median(windows.map(w => w.rms));
    const evidence = phase.name + '内 ' + windows.length + ' 个有效窗，肌电幅度（RMS）中位数 ' + fmt(level) + ' μV。';
    for (const [reference, name, eventKind] of [[s.baseline,'同负荷示范','reference'], [s.restBaseline,'静息','rest_reference']]) {
      const ref = reference?.rms;
      if (!(Number.isFinite(ref) && ref > 0)) continue;
      const event = (s.events || []).filter(e => e.kind === eventKind).at(-1);
      // Compare only complete windows after the baseline has been established.
      const after = event ? windows.filter(w => w.t0 >= event.t1) : windows;
      if (!after.length) continue;
      const activity = median(after.map(w => w.rms));
      return card('activation', name + '的 ' + fmt(activity / ref, 2) + ' 倍',
        '这是佩戴电极处的相对电活动，肌力和增肌幅度需另行测量。',
        phase.name + '内 ' + after.length + ' 个有效窗的 RMS 中位数为 ' + fmt(activity) + ' μV，' + name + '参考为 ' + fmt(ref) + ' μV。');
    }
    return card('activation', fmt(level) + ' μV · 肌电幅度',
      '可用这次读数观察本场变化。建立静息或同负荷示范参考后，还可以比较相对用力。', evidence);
  }

  function separatedWindows(rows) {
    const result = [];
    for (const row of rows) {
      if (!result.length || row.t0 >= result.at(-1).t1) result.push(row);
    }
    return result;
  }

  function changeReview(phase, windows) {
    const missing = value => card('change', '暂不能比较', value,
      '比较同一时段的前 1/3 和后 1/3，各取至少两个互不重叠的有效肌电窗。', false);
    if (!phase || !windows.length) return missing('还没有可比较的训练记录。');
    const third = (phase.end - phase.start) / 3;
    const early = separatedWindows(windows.filter(w => w.t1 <= phase.start + third));
    const late = separatedWindows(windows.filter(w => w.t0 >= phase.end - third));
    if (early.length < 2 || late.length < 2) return missing(phase.name + '的前段或后段有效采样不足。');
    const before = median(early.map(w => w.rms)), after = median(late.map(w => w.rms));
    if (!(before > 0)) return missing('前段肌电幅度为零，无法计算相对变化。');
    const change = (after/before-1)*100;
    const trend = Math.abs(change) < .5 ? '前后相近（差 < 0.5%）' :
      '后段' + (change > 0 ? '升高 ' : '降低 ') + fmt(Math.abs(change), 0) + '%';
    return card('change', trend, '电极处肌电活动从 ' + fmt(before) + ' 变为 ' + fmt(after) + ' μV。解释这次变化时，需要同时核对负荷、动作节奏与用力感。',
      phase.name + '前 1/3 取 ' + early.length + ' 个窗，后 1/3 取 ' + late.length + ' 个窗。按各段 RMS 中位数比较。');
  }

  function summarize(s = {}) {
    const range = sessionRange(s);
    if (s.source === 'bench' || !range) {
      const message = s.source === 'bench' ? '台架采集没有人体训练记录。' : '还没有采集到本场信号。';
      return Object.fromEntries(Object.keys(titles).map(k => [k, card(k, '待人体训练记录', message, '完成一次佩戴采集后可查看。', false)]));
    }
    const windows = (s.windows || []).filter(w => Number.isFinite(w.t0) && Number.isFinite(w.t1) &&
      w.t1 > w.t0 && w.t0 >= range.start && w.t1 <= range.end && Number.isFinite(w.rms) && w.rms >= 0);
    const phase = choosePhase(s, range);
    const within = phase ? windows.filter(w => w.t0 >= phase.start && w.t1 <= phase.end) : [];
    return {effort:effortReview(s.events || [], range, windows, s.source),
      activation:activationReview(s, phase, within), change:changeReview(phase, within)};
  }

  root.SmartTrainingReview = {summarize};
  if (typeof module !== 'undefined') module.exports = root.SmartTrainingReview;
})(typeof globalThis !== 'undefined' ? globalThis : window);
