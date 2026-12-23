const test = require('node:test');
const assert = require('node:assert/strict');
const evaluation = require('../assets/studio/report-evaluation.js');

function record() {
  return {schema:'smartmuscle.session.v1',id:'test',source:'device',
    protocol:{subject:'P1',exercise:'坐姿肘屈伸',side:'右',eventTruthComplete:true},
    events:[{kind:'manual',label:'完整动作',t0:100,t1:1400},{kind:'manual',label:'完整动作',t0:5000,t1:6000}],
    reps:[{t0:200,t1:1450},{t0:2800,t1:4000}],raw:{emg:[],imu:[],flex:[]},windows:[],config:{}};
}

test('single-session report uses study event matching and reports all denominators', () => {
  const rows = evaluation.summarize(record()).flat().join(' ');
  assert.match(rows,/人工记录 2 次，算法检出 2 次/);
  assert.match(rows,/匹配 1 次、额外检出 1 次、漏检 1 次/);
  assert.match(rows,/Precision 50.0%（1\/2）.*Recall 50.0%（1\/2）.*F1 50.0%（2\/4）/);
  assert.match(rows,/起点平均绝对误差 100 ms（配对 1 次）.*终点平均绝对误差 50 ms/);
});

test('absence of predictions and incomplete, partial or non-device annotations retain their meaning', () => {
  const s=record(); s.reps=[];
  let result = evaluation.summarize(s).flat().join(' ');
  assert.match(result,/Precision 无分母（0\/0）.*Recall 0.0%（0\/2）/);
  assert.match(result,/匹配 0 次，起止误差缺少可配对事件/);
  s.protocol.eventTruthComplete=false;
  assert.match(evaluation.summarize(s)[0][1],/整场标注完整/);
  s.protocol.eventTruthComplete=true;
  s.reps=[{t0:200,t1:1450}];
  s.events=[{kind:'manual',label:'向心',t0:100,t1:500}];
  assert.match(evaluation.summarize(s).flat().join(' '),/终点误差需要完整区间标注/);
  for (const source of ['bench','public','import']) {
    result=evaluation.summarize({...s,source}).flat().join(' ');
    assert.doesNotMatch(result,/Precision [\d.]+%/);
  }
});
