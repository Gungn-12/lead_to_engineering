const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {gunzipSync} = require('node:zlib');

require('../assets/studio/filters.js');
const Muscle = require('../assets/studio/engine.js');
require('../assets/studio/report.js');
require('../assets/studio/analysis-text.js');
const report = globalThis.SmartReport;

const groups = ['protocol','stages','evolution','replay','quality','study'];
const tasks = {dynamic:'坐姿肘屈伸',isometric:'股四头肌等长收缩',grip:'低负荷握力',observation:'静息与恢复观察'};
const phases = {dynamic:'动态训练',isometric:'等长保持',grip:'握力训练',observation:'恢复观察'};
const channels = ['emg','imu','flex'];
const absent = /缺少|未记录|未接入|没有|待采集|尚无|待补/;

// Send samples through the same filters, timestamp checks and event detector as live acquisition.
function recording(mode, enabled=channels, options={}) {
  const {gap=false, duration=6200, calibrated=true, source='device'} = options;
  const s = new Muscle.Session({flexUnit:calibrated?'mm':'adc',motionEnabled:mode==='dynamic'},source);
  Object.assign(s.protocol,{exercise:tasks[mode],monitorMode:mode,subject:'QA',side:'右',visit:'A',load_kg:1});
  const start = 35000;
  for (let ms=0; ms<=duration; ms+=2) {
    const t_ms=start+ms;
    if (enabled.includes('emg') && !(gap && ms>=2000 && ms<2400)) {
      s.add('emg',{seq:ms/2,t_ms,value:250*Math.sin(2*Math.PI*83*ms/1000)});
    }
    if (enabled.includes('imu') && ms%10===0) {
      const gy=mode==='dynamic'?1.4*Math.sin(2*Math.PI*ms/1800):0;
      s.add('imu',{seq:ms/10,t_ms,ax:0,ay:0,az:9.81,gx:0,gy,gz:0});
    }
    if (enabled.includes('flex') && ms%20===0) {
      s.add('flex',{seq:ms/20,t_ms,value:calibrated?2+Math.cos(ms/300):1050+Math.round(30*Math.cos(ms/300))});
    }
  }
  if (duration>0) s.event('protocol_phase',start,start+duration,phases[mode],{phase:phases[mode]});
  return s;
}

function visibleGroups(html) {
  // The generated report places its optional technical appendix after the visible chapters.
  const body = html.split('<body>')[1].split('<details')[0];
  const links = [...body.matchAll(/<a\b[^>]*\bhref="#chapter-([^"]+)"[^>]*>([^<]+)<\/a>/g)];
  assert.deepEqual(links.map(m=>m[1]),groups,'every chapter has one visible table of contents entry in report order');
  const sections = [...body.matchAll(/\bid="chapter-([^"]+)"/g)];
  assert.deepEqual(sections.map(m=>m[1]),groups,'every visible link has one corresponding chapter');
  const texts=Object.fromEntries(sections.map((m,i)=>{
    const chunk=body.slice(m.index,sections[i+1]?.index??body.length);
    assert.match(chunk,/<h[23][^>]*>[^<]+<\/h[23]>/,'each chapter has a heading');
    assert.match(chunk,/<(?:p|table)\b/,'each chapter provides evidence or an explanation');
    return [m[1],chunk.replace(/<[^>]*>/g,' ')];
  }));
  assert.doesNotMatch(body,/\b(?:undefined|NaN|Infinity)\b|\[object Object\]/);
  return {body,texts};
}

function hasAll(text,items) {
  for (const item of items) assert.ok(text.includes(item),'visible report is missing '+item);
}

function trainingCoverage(snapshot) {
  const {body,texts}=visibleGroups(report.html(snapshot));
  hasAll(body,['训练用力程度','训练姿态符合度','肌肉激活程度']);
  hasAll(texts.protocol,['IMU','EMG','柔性','标定','同步','供电']);
  hasAll(texts.stages,['动作分割','节律','向心','离心','恢复','RMS','MAV','ZC','SSC','MDF','MNF']);
  hasAll(texts.evolution,['疲劳','RPE','形变']);
  hasAll(texts.replay,['同一时刻的信号证据','回看']);
  hasAll(texts.quality,['缺失','丢包','伪迹','休息','体位切换','转身','汗液','皮肤阻抗','传感器位移','迟滞']);
  hasAll(texts.study,['动作事件','左右','重复测量','ICC','EMG＋IMU','EMG＋柔性','IMU＋柔性','EMG＋IMU＋柔性','宏 F1','MAE']);
  return {body,texts};
}

for (const [mode,task] of Object.entries(tasks)) {
  test('complete training report for '+task,()=>{
    const s=recording(mode);
    s.event('rpe',39000,39000,'',{rpe:13});
    const {body,texts}=trainingCoverage(s.snapshot());
    assert.ok(texts.protocol.includes(task));
    assert.match(body,/13\s*\/\s*20/);
    assert.doesNotMatch(body,/台架链路验证报告/);
    if (mode!=='dynamic') assert.match(body,/此任务不评动态姿态/);
  });
}

for (const condition of [
  {title:'single sample and no reference, rating, or raw IMU',enabled:['emg'],options:{duration:0}},
  {title:'missing EMG, with only calibrated deformation',enabled:['flex']},
  {title:'only IMU',enabled:['imu']},
  {title:'EMG interruption and no deformation',enabled:['imu','emg'],options:{gap:true}},
  {title:'uncalibrated mechanical input',enabled:channels,options:{calibrated:false}}
]) {
  test('missing evidence stays visible: '+condition.title,()=>{
    const s=recording('dynamic',condition.enabled,condition.options);
    const {body,texts}=trainingCoverage(s.snapshot());
    const posture=body.match(/<h3>训练姿态符合度<\/h3><strong>([^<]*)<\/strong>/)?.[1];
    const effort=body.match(/<h3>训练用力程度<\/h3><strong>([^<]*)<\/strong>/)?.[1];
    assert.ok(posture && !posture.includes('%'),'missing posture evidence does not yield a percentage');
    assert.ok(effort && !/\d+\s*\/\s*20/.test(effort),'missing rating does not yield a score');
    assert.match(texts.evolution,absent);
    if (!condition.enabled.includes('flex')) assert.match(texts.stages,/缺少柔性通道/);
    if (!condition.enabled.includes('emg')) assert.match(texts.stages,/缺少有效测量|尚无可用于疲劳比较/);
    if (condition.options?.calibrated===false) assert.match(texts.stages,/未标定/);
    if (condition.options?.gap) {
      assert.equal(s.stats.emg.missing,200);
      assert.match(texts.quality,/200\s*点/);
    }
  });
}

test('archived v1 JSON without optional metadata reopens under the complete report layout',()=>{
  const session=recording('grip',['emg']);
  const archived=JSON.parse(JSON.stringify(session.snapshot()));
  for(const key of ['analysis_version','device_profile','windows','reps','restBaseline','activation_envelope']) delete archived[key];
  delete archived.protocol.monitorMode;
  const restored=Muscle.restoreSession(archived).snapshot();
  assert.equal(restored.analysis_version,'legacy');
  assert.equal(restored.id,archived.id);
  const {texts}=trainingCoverage(restored);
  assert.match(texts.protocol,/低负荷握力/);
  assert.match(texts.stages,/缺少柔性通道/);
});

test('published public example retains its evidence and provenance across the complete report',()=>{
  const data=JSON.parse(gunzipSync(readFileSync(join(__dirname,'../assets/studio/data/Sub3_DyEl25.json.gz'))));
  const s=new Muscle.Session({emgFs:1000,emgUnit:'mV',notch:'off',emgLimit:10000},'public');
  s.protocol={subject:data.subject,visit:data.task,exercise:tasks.dynamic,dataset:data.source};
  for(const message of data.messages) Muscle.packet(message,s);
  for(const [seconds,rpe] of data.rpe) s.event('rpe',seconds*1000,seconds*1000,'',{rpe});
  const {body,texts}=trainingCoverage(s.snapshot());
  hasAll(texts.protocol,['公开','25% MVC']);
  hasAll(texts.replay,['75 秒','原始肌电']);
  assert.match(body,/20\s*\/\s*20/);
  assert.match(texts.stages,/缺少柔性通道/);
});

function assertBenchCoverage(snapshot) {
  const {body,texts}=visibleGroups(report.html(snapshot));
  assert.match(body,/<h1>台架链路验证报告<\/h1>/);
  assert.match(body,/非人体/);
  assert.doesNotMatch(body,/<h1>本次训练反馈报告|<h2>训练者反馈|<h3>训练姿态符合度<\/h3><strong>[^<]*%/);
  assert.match(texts.stages,/肌电|EMG/);
  assert.match(texts.evolution,/用力感|RPE|疲劳/);
  assert.match(texts.replay,/曲线|信号|回放/);
  assert.match(texts.quality,/缺口|丢包|异常/);
  assert.match(texts.study,/跨人|多人|模态|重复测量/);
}

test('bench output keeps all project chapters and reports its evidence as non-human',()=>{
  const s=recording('observation',channels,{source:'bench',calibrated:false});
  s.benchEvidence={log:'bench-fixture.log',blocks:4};
  assertBenchCoverage(s.snapshot());
});

test('a restored capture explicitly recorded as a non-human experiment gets the bench report',()=>{
  const s=recording('observation',channels,{source:'device',calibrated:false});
  s.benchEvidence={humanExperiment:false,log:'archived-board-log',blocks:4};
  const restored=Muscle.restoreSession(JSON.parse(JSON.stringify(s.snapshot())));
  assertBenchCoverage(restored.snapshot());
});
