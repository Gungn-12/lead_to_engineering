const test = require('node:test');
const assert = require('node:assert/strict');
const report = require('../assets/studio/report-cohort.js');
const publicStudies = require('../assets/studio/research-results.json');
const publicRpe = require('../assets/studio/evidence.json');
const publicReplay = require('../assets/studio/public-verification.json');

const helpers = {
  escape: String,
  section: (title, body) => title+'\n'+body,
  table: (headers, rows) => [headers,...rows].map(r=>r.join(' | ')).join('\n')
};
const session = {id:'fixture01',source:'device',protocol:{subject:'TEST_A'}};

test('each public comparison and individual range matches its source aggregation', () => {
  const html=report.html({source:'public'},helpers);
  const myoki=publicStudies.studies.find(study=>study.name.includes('MyoKi'));
  for(const [input,score] of myoki.rows)assert.ok(html.split('\n').some(row=>row.includes(' | — | — | '+input+' | '+score)));
  for(const model of ['EMG','IMU','fusion','protocol_time','context_fusion']){
    const folds=publicRpe.loso.filter(row=>row.model===model);
    const mae=folds.reduce((a,row)=>a+row.mae,0)/folds.length;
    assert.equal(new Set(folds.map(f=>f.subject)).size,30);
    assert.equal(folds.reduce((a,f)=>a+f.n,0),1189);
    assert.ok(html.includes(mae.toFixed(3)));
    if(model==='fusion')assert.ok(html.includes([Math.min(...folds.map(f=>f.mae)),Math.max(...folds.map(f=>f.mae))].map(x=>x.toFixed(3)).join('–')));
  }
  const dynamic=publicReplay.filter(r=>r.file.endsWith('_DyEl25.json.gz'));
  assert.equal(dynamic.length,4);
  for(const [key,places] of [['reps',0],['seconds',1]]){
    const values=dynamic.map(f=>f[key]);
    assert.ok(html.includes([Math.min(...values),Math.max(...values)].map(x=>x.toFixed(places)).join('–')));
  }
  assert.match(html,/局部形变传感器.*FMG 压力/);
});

test('a local study is attached only to a device session that it evaluated', () => {
  const study={schema:'smartmuscle.study.v1',quality:[{id:session.id, subject:'TEST_A'}],subjects:['TEST_A','TEST_B','TEST_C'],sessions:6,
    target:'exertion',eligible_classification_rows:14,eligible_rpe_rows:8,
    classification:{models:[{name:'EMG',macro_f1:.5},{name:'IMU',macro_f1:.7},{name:'柔性',macro_f1:.4},{name:'三模态',macro_f1:.6}]},
    rpe:{models:[{name:'EMG',mae:1.219},{name:'三模态',mae:0,bias:0,loa:[0,0]}]},
    repeated:[{feature:'rms',visits:['A','B'],units:3,subjects:3,icc_2_1:.825,bias:2.471}],
    events:{matching_tolerance_ms:500,f1:0,sessions:[{tp:0,fp:3,fn:2}]}};
  const html=report.html(session,helpers,study);
  assert.match(html,/本机用力程度宏 F1/);
  assert.match(html,/EMG \| 0.500 \| 1.219/);
  assert.match(html,/EMG＋IMU＋柔性 \| 0.600 \| 0.000/);
  assert.match(html,/最佳单模态（IMU）的宏 F1 低 0.100/);
  assert.match(html,/A → B \| 3 \| 3 \| 0.825 \| 2.47/);
  assert.match(html,/正确检出 0 次、额外检出 3 次、漏检 2 次/);
  for(const other of [{...session,id:'other'},{...session,source:'public'},{...session,benchEvidence:true},{...session,protocol:{subject:'TEST_B'}}]){
    const result=report.html(other,helpers,study);
    assert.doesNotMatch(result,/1.219|0.825|本机实验评估纳入/);
    assert.match(result,/当前缺少可估计群体一致性/);
  }
});
