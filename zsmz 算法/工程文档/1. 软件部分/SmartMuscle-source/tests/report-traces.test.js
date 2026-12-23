'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {gunzipSync} = require('node:zlib');
const {join} = require('node:path');
const {html}=require('../assets/studio/report-traces.js');

test('extracts the four seconds preceding the first highest valid score on the same relative axis',()=>{
  const emg=Array.from({length:101},(_,i)=>({t_ms:12000+i*100,seq:i,value:i}));
  const imu=emg.filter((_,i)=>i%2===0).map(({t_ms,value},i)=>({t_ms,seq:i,rate:value-20}));
  const s={source:'device',config:{emgFs:10,imuFs:5,flexUnit:'mm'},raw:{emg,imu,flex:[{t_ms:17000,value:0,mm:1.5}]},
    events:[{kind:'rpe',rpe:20,t0:999999},{kind:'rpe',rpe:18,t0:20000},{kind:'rpe',rpe:18,t0:19000}]};
  const out=html(s);
  assert.match(out,/3 秒<\/span>/);
  assert.match(out,/7 秒<\/span>/);
  assert.match(out,/30 至 70 μV · 41 点/);
  assert.match(out,/10 至 50 °\/s · 21 点/);
  assert.match(out,/1.5 至 1.5 mm · 1 点/);
  assert.match(out,/第 7 秒/);
  assert.equal((out.match(/data-trace=/g)||[]).length,3);
});

test('breaks the plotted path at sequence gaps, invalid samples and time or segment discontinuities',()=>{
  const rows=[
    {t_ms:0,value:4,seq:0,segment:0},{t_ms:10,value:8,seq:1,segment:0},
    {t_ms:20,value:2,seq:3,segment:0},{t_ms:30,value:null,seq:4,segment:0},
    {t_ms:40,value:5,seq:5,segment:0},{t_ms:80,value:8,seq:6,segment:0},
    {t_ms:90,value:8,seq:7,segment:1}
  ];
  const out=html({source:'device',config:{emgFs:100},raw:{emg:rows}});
  const path=out.match(/data-trace="emg" d="([^"]+)"/)[1];
  assert.equal((path.match(/M/g)||[]).length,5);
  assert.match(out,/2 至 8 μV · 6 点/);
  assert.doesNotMatch(out,/NaN|Infinity/);
});

test('emits escaped units, identifies missing channels, and retains extrema when dense traces are condensed',()=>{
  const flex=Array.from({length:4000},(_,i)=>({t_ms:i,seq:i,value:i===1951?5911:-1}));
  const out=html({source:'import',config:{flexUnit:'<em>X</em>',flexFs:1000},raw:{flex},
    events:[{kind:'quality',t0:1000,t1:1500}]});
  assert.match(out,/规则提示起点/);
  assert.match(out,/-1 至 5911 &lt;em&gt;X&lt;\/em&gt; · 4000 点/);
  assert.doesNotMatch(out,/<em>X<\/em>|data-trace="emg"|data-trace="imu"/);
  assert.match(out,/电极处原始肌电、IMU 主轴角速度缺少带设备时间的原始记录/);
  const path=out.match(/data-trace="flex" d="([^"]+)"/)[1];
  assert.ok(path.length<10000);assert.match(path,/L[\d.]+ 6(?:L|$)/);
  assert.match(html({raw:{}}),/同一时刻的信号证据.*没有带有效设备时间的原始/);assert.equal(html({source:'bench',raw:{flex}}),'');
});

test('bundled public example provides real EMG and IMU evidence for the 75-second score',()=>{
  require('../assets/studio/filters.js');
  const Muscle=require('../assets/studio/engine.js');
  const d=JSON.parse(gunzipSync(readFileSync(join(__dirname,'../assets/studio/data/Sub3_DyEl25.json.gz'))));
  const s=new Muscle.Session({emgFs:1000,emgUnit:'mV',notch:'off',emgLimit:10000},'public');
  s.protocol={subject:d.subject,exercise:'坐姿肘屈伸'};
  for(const m of d.messages)Muscle.packet(m,s);
  for(const [t,rpe] of d.rpe)s.event('rpe',t*1000,t*1000,'',{rpe});
  const out=html(s.snapshot());
  assert.match(out,/71 秒<\/span>/);assert.match(out,/75 秒<\/span>/);
  assert.match(out,/20\/20/);assert.match(out,/data-trace="emg"/);assert.match(out,/data-trace="imu"/);
  assert.doesNotMatch(out,/data-trace="flex"|NaN|Infinity/);
});

test('describes a single instant, channels outside the review interval, and zero-slope calibration',()=>{
  const s={source:'device',config:{flexUnit:'adc',flexSlope:0},
    raw:{emg:[{t_ms:0,value:5}],imu:[],flex:[{t_ms:0,value:222,mm:0}]}};
  const short=html(s);
  assert.match(short,/222 至 222 adc/); assert.match(short,/一个采样时刻/);
  assert.doesNotMatch(short,/标定局部形变/);
  s.raw.imu=[{t_ms:8000,rate:1},{t_ms:9000,rate:2}];
  const interval=html(s);
  assert.match(interval,/IMU 主轴角速度在所选时段内没有可绘制的有效值/);
  assert.doesNotMatch(interval,/一个采样时刻/);
});
