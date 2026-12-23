const test=require('node:test');
const assert=require('node:assert/strict');
const insights=require('../assets/studio/insights.js');
const pairs=require('../assets/studio/report-pairs.js');
const markup={section:(h,b)=>h+'\n'+b,table:(head,rows)=>[head,...rows].map(row=>row.join('|')).join('\n'),escape:String};

function record(id, side, visit, duration){
  return {id,source:'device',device_profile:{deviceId:'armband'},schema:'smartmuscle.session.v1',
    protocol:{subject:'TEST_A',setupId:'setup-A',exercise:'肘屈伸',side,load_kg:2,visit,targetMuscle:'肱二头肌'},
    reps:Array.from({length:3},()=>({duration_s:duration,concentric_s:duration/3,eccentric_s:duration*2/3,rom_deg:60})),
    raw:{emg:[],imu:[],flex:[]},windows:[{rms:1000,mdf:333}],events:[]};
}

test('left/right means and measurement counts survive archival ordering; older indices omit ambiguous EMG',()=>{
  const left=record('L','左','A',2),right=record('R','right','A',3);
  left.reps[0].emg={rms:50};right.reps.forEach(r=>r.emg={rms:60});
  const a=insights.snapshot(right),b=insights.snapshot(left),result=insights.bilateral(a,b);
  assert.equal(result.ok,true);
  assert.deepEqual(result.rows[0],{key:'dur',name:'单次周期',unit:'秒',left_value:2,right_value:3,left_n:3,right_n:3,index:80});
  assert.equal(result.rows.find(r=>r.key==='rms').index,null);
  assert.deepEqual(insights.bilateral(right,left).rows,result.rows);
  const page=pairs.html(left,markup,{a,b});
  assert.match(page,/单次周期（秒）\|2\|3\|3 \/ 3\|80%/);
  assert.match(page,/共同时钟/);
  delete a.rep_features;delete b.rep_features;
  const legacy=insights.bilateral(a,b);
  assert.equal(legacy.ok,true);
  assert.equal(legacy.rows[0].index,80);
  assert.equal(legacy.rows.find(r=>r.key==='mdf').index,null);
  assert.match(pairs.html(left,markup,{a,b}),/未留存 \/ 未留存/);
});

test('requires linked session, same person, declared opposite sides and matched task/load/visit',()=>{
  const left=record('L','左','A',2),right=record('R','right','A',3);
  const a=insights.snapshot(left),b=insights.snapshot(right);
  for(const property of [{side:'双侧另建通道'},{load_kg:0},{exercise:'握力'},{subject:'TEST_B'},{visit:''},{targetMuscle:'其他'}]){
    assert.equal(insights.bilateral(a,{...b,protocol:{...b.protocol,...property}}).ok,false);
  }
  for(const s of [{...left,id:'different'},{...left,source:'public'},{...left,protocol:{...left.protocol,subject:'OTHER'}},{...left,protocol:{...left.protocol,load_kg:4}}])
    assert.match(pairs.html(s,markup,{a,b}),/尚未关联/);
});

test('paired repeat reports compare the selected columns, mark the current visit and separate per-rep and window EMG',()=>{
  const first=record('first','左','A',1.5),second=record('second','左','B',2);
  second.reps.forEach(rep=>rep.emg={rms:88,mdf:57});
  const a=insights.snapshot(first),b=insights.snapshot(second),page=pairs.html(first,markup,{a,b});
  assert.match(page,/A（本场）\|B\|/);
  assert.match(page,/平均动作周期（秒）\|1.5\|2\|0.5/);
  assert.doesNotMatch(page,/肌电 RMS（μV）\|/);
  first.reps.forEach(rep=>rep.emg={rms:83,mdf:56});
  const next=insights.snapshot(first);
  assert.match(pairs.html(first,markup,{a:next,b}),/肌电 RMS（μV）\|83\|88\|5/);
  assert.match(pairs.html(first,markup,{a:{...next,metrics:{...next.metrics,emg_basis:undefined}},b}),/平均动作周期/);
  assert.doesNotMatch(pairs.html(first,markup,{a:{...next,metrics:{...next.metrics,emg_basis:undefined}},b}),/肌电 RMS（μV）\|/);
});
