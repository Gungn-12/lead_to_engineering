const test = require('node:test');
const assert = require('node:assert/strict');
require('../assets/studio/filters.js');
const Muscle = require('../assets/studio/engine.js');
const Report = require('../assets/studio/report.js');
require('../assets/studio/analysis-text.js');
test('bench reports describe ADC and transport evidence without inventing training conclusions', () => {
  const s = new Muscle.Session({}, 'bench');
  for (let i=0;i<20;i++) s.add('emg', {seq:i,t_ms:100000+i*2,value:Math.sin(i)*3});
  s.benchEvidence = { blocks: 4, nonNineAxisBlocks: 0, log: '<unsafe>', logSha256:'log-hash', firmwareAllSha256:'firmware-hash' };
  const html = globalThis.SmartReport.html(s.snapshot());
  assert.match(html, /台架链路验证报告/);
  assert.match(html, /CH4 原始 ADC/);
  assert.match(html, /log-hash/);
  assert.match(html, /firmware-hash/);
  assert.match(html, /&lt;unsafe&gt;/);
  assert.doesNotMatch(html, /本场已形成训练记录|保留同条件重复记录|先确认参考与佩戴|自动分析结论/);
});

test('bench report separates sequence completeness, time overlap and the union of analysis windows', () => {
  const s = new Muscle.Session({}, 'bench');
  const snap = s.snapshot();
  snap.raw = {emg:[{t_ms:100000,value:2},{t_ms:104000,value:4}],
    imu:[{t_ms:101000,rate:2},{t_ms:105000,rate:3}],
    flex:[{t_ms:102000,value:123},{t_ms:106000,value:456}]};
  snap.stats.emg.missing = 1;
  snap.stats.emg.gaps = 1;
  snap.windows = [{t0:100000,t1:102000},{t0:101000,t1:103000}];
  const html = Report.html(snap);
  assert.match(html, /重叠 2\.000 秒/);
  assert.match(html, /窗覆盖 3\.00 秒，占肌电记录时间跨度的 75\.0%/);
  assert.match(html, /66\.67%/);
  assert.match(html, /优先检查 CH1/);
  assert.match(html, /未保存 SMB1 包计数/);
  snap.raw.flex = [];
  assert.match(Report.html(snap), /缺少CH4 原始 ADC，无法计算三路交集/);
});
