const test=require('node:test');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const {gunzipSync}=require('node:zlib');
const vm=require('node:vm');
const api=require('../assets/studio/report-ai-evidence.js');

function sample(){
  const t0=12500;
  return {
    id:'secret-id',source:'device',protocol:{subject:'private-person',exercise:'任意自定义内容',monitorMode:'dynamic',notes:'任意备注'},
    raw:{emg:[{t_ms:t0},{t_ms:t0+10000}],imu:[{t_ms:t0},{t_ms:t0+10000}],flex:[]},
    config:{mechanicalKind:'strain'},
    events:[{kind:'rpe',t0:t0-10,rpe:6},{kind:'rpe',t0:t0+100,rpe:12},{kind:'rpe',t0:t0+7900,rpe:15}],
    reps:[{t0:t0+500,t1:t0+1500,duration_s:1}],
    windows:[{t0:t0+100,t1:t0+2100,rms:25,mdf:52}],
    device_profile:{deviceId:'private-device'}
  };
}
const recordFacts=e=>Object.fromEntries(e.facts.map(f=>[f.id,f.value]));
const narrative=(text,refs)=>({paragraphs:[{text,refs}]});

test('forwards only closed clinical-free summary fields and deduplicated per-session facts',()=>{
  const s=sample(), e=api.build(s), facts=recordFacts(e);
  assert(api.validateEvidence(e));assert.equal(facts.source,'device');
  assert.equal(facts.rpe_first,12);assert.equal(facts.rpe_last,15);assert.equal(facts.duration_s,10);
  assert.equal(facts.reps,1);assert.equal(facts.mdf_mean_hz,52);
  assert.equal(facts.posture,'missing');assert.equal(facts.shape,'missing');
  assert.doesNotMatch(JSON.stringify(e),/secret|private|备注|自定义内容|12500/);
  assert(e.facts.every(f=>api.describeFact(f).length>0));
  const missing=api.build({source:'bench',raw:{},events:[{kind:'rpe',t0:0,rpe:20}],protocol:{monitorMode:'dynamic'}});
  assert(api.validateEvidence(missing));assert.equal(recordFacts(missing).rpe,'na');
  assert(!missing.facts.some(f=>f.id==='rpe_last'));
});

test('reads brace references as complete, consistent observations and refuses invented values or unsupported claims',()=>{
  const e=api.build(sample());
  const n=narrative('{{rpe_last}}。结合{{reps}}，可回看组末动作，核对当时的发力感受。',['rpe_last','reps']);
  assert(api.validateNarrative(n,e));assert.match(api.expand(n.paragraphs[0].text,e),/末次本人用力评分为 15\/20/);
  assert(api.validateNarrative(narrative('{{posture}}。可在回放中核对动作。',['posture']),e));
  assert(api.validateNarrative(narrative('{{reps}}。可回看组末角度行程是否降低。',['reps']),e));
  for(const invalid of [
    narrative('共识别 100 次。{{reps}}',['reps']),narrative('{{foo}}。',['foo']),
    narrative('{{reps}}。',[]),narrative('{{reps}}。',['reps','rpe_last']),
    narrative('{{reps}}，肌肉已经疲劳。',['reps']),narrative('{{reps}}，训练者姿态规范。',['reps']),
    narrative('{{reps}}，建议加练。',['reps']),narrative('完成了三十四次。{{reps}}',['reps']),
    narrative('{{reps}}<img onerror=run()>',['reps']),narrative('{{constructor}}',['constructor'])
  ]) assert.equal(api.validateNarrative(invalid,e),false,JSON.stringify(invalid));
});

test('rejects new keys and contradictory inputs without trusting posted evidence schema',()=>{
  const e=api.build(sample()), duplicate=e.facts[0];
  for(const tampered of [
    {...e,notes:'untrusted'}, {...e,facts:[...e.facts,duplicate]},
    {...e,facts:e.facts.map(f=>f.id==='source'?{id:'source',value:'public; free text'}:f)},
    {...e,facts:e.facts.map(f=>f.id==='rpe'?{...f,value:'missing'}:f)},
    {...e,facts:[...e.facts,{id:'mean_shape_mm',value:3.3}]},
    {...e,facts:[...e.facts,{id:'__proto__',value:'x'}]},
    {...e,facts:e.facts.map(f=>f.id==='rpe_last'?{...f,value:21}:f)},
    {...e,facts:e.facts.map(f=>f.id==='duration_s'?{...f,value:Infinity}:f)}
  ]) assert.equal(api.validateEvidence(tampered),false);
});

test('uses only eligible independent posture labels and reads direct flex units only for calibrated displacement',()=>{
  const s=sample(), t=s.raw.emg[0].t_ms;
  s.events.push({kind:'manual',label:'完整动作',target:'quality_drop',t0:t+500,t1:t+1500});
  s.raw.flex=[{t_ms:t,mm:2},{t_ms:t+10000,mm:4}];s.config.flexUnit='mm';
  s.reps[0].flex={amplitude_mm:2};
  let f=recordFacts(api.build(s));
  assert.equal(f.posture,'manual');assert.deepEqual([f.posture_checked,f.posture_passed],[1,0]);assert.equal(f.mean_shape_mm,2);
  s.config.mechanicalKind='fmg';f=recordFacts(api.build(s)); assert.equal(f.mean_shape_mm,undefined);assert.equal(f.shape,'pressure');
  s.protocol.monitorMode='isometric';f=recordFacts(api.build(s));assert.equal(f.reps,undefined);assert.equal(f.posture,'na');
});

test('reproduces report numbers on public SWIFTIES and can validate on a server without loading the engine',()=>{
  require('../assets/studio/filters.js');
  const Muscle=require('../assets/studio/engine.js');
  const data=JSON.parse(gunzipSync(readFileSync(join(__dirname,'../assets/studio/data/Sub3_DyEl25.json.gz'))));
  const s=new Muscle.Session({emgFs:1000,emgUnit:'mV',notch:'off',emgLimit:10000},'public');
  s.protocol={subject:data.subject,visit:data.task,exercise:'坐姿肘屈伸',dataset:data.source};
  for(const message of data.messages)Muscle.packet(message,s);
  for(const [seconds,rpe] of data.rpe)s.event('rpe',seconds*1000,seconds*1000,'',{rpe});
  const e=api.build(s.snapshot()),f=recordFacts(e);assert.equal(f.reps,34);assert.equal(f.rpe_last,20);assert.equal(f.rpe_first,6);
  assert.equal(f.rpe_delta,14);assert.equal(f.peak_rpe_s,75);assert.equal(f.first_deviation_s,23.24);
  assert.equal(f.period_cv_delta_pp,-0.5);assert.match(api.describeFact({id:'period_cv_delta_pp',value:-0.5}),/降低 0.5 个百分点/);
  assert.equal(Math.round(f.rms_delta_uv*10)/10,7.8);assert.equal(Math.round(f.mdf_delta_hz*10)/10,-2);
  const context=vm.createContext({module:{exports:{}},require(){throw Error('session engine loaded on server');}});
  vm.runInContext(readFileSync(join(__dirname,'../assets/studio/report-ai-evidence.js'),'utf8'),context);
  assert(context.module.exports.validateEvidence(e));
});
