const test = require('node:test');
const assert = require('node:assert/strict');
const {summarize,html} = require('../assets/studio/report-context.js');

const label = (label,t0,t1) => ({kind:'manual',label,t0,t1});
function session(){
  return {source:'device',raw:{emg:[{t_ms:10000},{t_ms:14000,clipped:true},{t_ms:22000}],imu:[],flex:[]},
    stats:{emg:{missing:3,invalid:1}},protocol:{boardCapture:{blocks:5,errors:2}},
    events:[
      {kind:'gap',detail:'emg 采样中断',t0:13000,t1:14000},
      label('电极运动伪迹',14000,16500),label('电极运动伪迹',12000,15000),
      label('体位切换',18000,18100),label('传感器位移',19500,19700),label('转身',26000,27000),
      label('等长保持',11000,16500),
      {kind:'protocol_phase',phase:'组间休息',t0:19000,t1:21000},label('休息',20000,22000),
      {kind:'non_target',t0:11000,t1:12000}
    ],
    windows:[{t0:11000,t1:13100,rms:999},{t0:12100,t1:14200,rms:30},{t0:14000,t1:16000,rms:50},{t0:16000,t1:18000,rms:888}],
    reps:[{t0:12100,t1:14400},{t0:15000,t1:17000}]
  };
}
function byName(rows,name){return rows.find(r=>r[0]===name);}
test('measures each marked category on board-relative time without duplicate windows or clipped-boundary reps',()=>{
  const result=summarize(session());
  const artifact=byName(result.rows,'运动伪迹');
  assert.match(artifact[1],/2 条人工标注；合并后 1 段，共 4.5 秒。时段为 2–6.5 秒/);
  assert.match(artifact[2],/2 个完整窗，肌电 RMS 均值 40 μV/);
  assert.match(artifact[2],/1 次完整动作/);
  assert.match(artifact[2],/肌电削顶 1 点，首个在 4 秒/);
  const rest=byName(result.rows,'休息或静止');
  assert.match(rest[1],/1 条人工标注、1 个训练阶段；合并后 1 段，共 3 秒/);
  assert.match(byName(result.rows,'转身')[1],/未标记/);
  assert.match(byName(result.limits,'姿态变化')[1],/1 段体位切换/);
  assert.match(byName(result.limits,'传感器位移')[1],/1 段位移/);
  assert.match(result.attention,/首段在 1–2 秒/);
});
test('distinguishes missing channels, gap timestamps, sample sequence holes, and board errors',()=>{
  const {rows}=summarize(session());
  assert.match(rows[0][1],/缺少IMU、机械通道/);
  assert.match(rows[0][1],/无效输入被拒收：肌电 1 点/);
  assert.match(rows[0][2],/首条在肌电通道，3–4 秒/);
  assert.match(rows[1][1],/肌电 3 点/);
  assert.match(rows[1][2],/成功处理 5 包，异常 2 包/);
  const publicSession=session();publicSession.source='public';delete publicSession.protocol.boardCapture;
  assert.match(summarize(publicSession).rows[1][2],/公开数据回放.*原设备/);
});
test('shows every required category and interpretation limit, without basing confirmation on absence of annotations',()=>{
  const result=summarize({});
  assert.deepEqual(result.limits.map(r=>r[0]),['汗液','皮肤阻抗','姿态变化','传感器位移','柔性传感器迟滞']);
  assert.deepEqual(result.rows.map(r=>r[0]),['数据缺失与采样中断','丢包与序号缺失','运动伪迹','休息或静止','体位切换','转身','传感器位移']);
  assert.match(result.rows[1][1],/没有可核查/);
  const s=session();s.events.push(label('<script>bad</script>',13000,13100));
  const rendered=html(s,{section:(title,body)=>'<h2>'+title+'</h2>'+body,table:(_,rows)=>rows.flat().join(' ')});
  assert.match(rendered,/缺失、丢包与非目标片段/);
  assert.match(rendered,/多模态解释边界/);
  assert.doesNotMatch(rendered,/<script>|undefined|NaN/);
});

test('reports resting reference intervals and measured low angular speed without relabeling an isometric hold as rest',()=>{
  const s=session();
  s.config={exitDps:5,imuFs:10};
  s.events=[
    {kind:'protocol_phase',phase:'等长保持',t0:10000,t1:22000},
    {kind:'rest_reference',t0:11000,t1:13000},label('休息',12000,13500)
  ];
  s.raw.imu=Array.from({length:40},(_,i)=>({
    t_ms:10000+i*100,seq:i,segment:i<15?0:1,gx:i===26?0.2:0,gy:0,gz:0
  }));
  const rest=byName(summarize(s).rows,'休息或静止');
  assert.match(rest[1],/1 条人工标注、1 个静息参考采集区间；合并后 1 段，共 2.5 秒/);
  assert.match(rest[2],/连续至少 1 秒筛查，可定位 3 段低角速度片段，共 3.6 秒，首段 0–1.4 秒/);
  assert.match(rest[2],/等长发力/);
  s.events=s.events.slice(0,1);
  assert.match(byName(summarize(s).rows,'休息或静止')[1],/未标记/);
  assert.match(byName(summarize(s).rows,'运动伪迹')[1],/未标记/);
});

test('preserves a stored interruption total when its time annotation is absent',()=>{
  const s=session();
  s.stats.emg.gaps=2;
  s.events=[];
  assert.match(summarize(s).rows[0][2],/肌电 2 次。事件表中没有可定位的中断/);
});
