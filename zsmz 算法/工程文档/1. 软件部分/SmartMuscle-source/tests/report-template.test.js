const test=require('node:test');
const assert=require('node:assert/strict');
const template=require('../assets/studio/report-detail.js');
const report=require('../assets/studio/report.js');
require('../assets/studio/filters.js');
const Muscle=require('../assets/studio/engine.js');

test('checks the delivered document, so an old renderer or an omitted or duplicated report topic cannot be exported',()=>{
  const record=new Muscle.Session({},'device');
  record.add('emg',{seq:0,t_ms:10000,value:3});
  const html=report.html(record.snapshot());
  assert.doesNotThrow(()=>template.verifyDocument(html,false));
  assert.throws(()=>template.verifyDocument('<html><body>旧模板</body></html>',false),/完整报告模板/);
  assert.throws(()=>template.verifyDocument(html,true),/报告类型/);
  assert.throws(()=>template.verifyDocument(html.replace('<h3>训练姿态符合度</h3>',''),false),/训练姿态符合度/);
  assert.throws(()=>template.verifyDocument(html.replace('data-report-topic="rpe"',''),false),/疲劳进程与用力感/);
  assert.throws(()=>template.verifyDocument(html.replace('data-report-topic="motion"','data-report-topic="muscle"'),false),/动作与肌电/);
  const bench=report.html({...record.snapshot(),source:'bench'});
  assert.doesNotThrow(()=>template.verifyDocument(bench,true));
});
