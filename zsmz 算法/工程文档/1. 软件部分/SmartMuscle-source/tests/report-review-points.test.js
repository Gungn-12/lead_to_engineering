'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {summarize} = require('../assets/studio/report-review-points.js');

const sample = () => ({
  source:'device', id:'example', protocol:{exercise:'坐姿肘屈伸', side:'右'},
  config:{}, raw:{emg:[{t_ms:10000},{t_ms:22000}],imu:[],flex:[]},
  reps:[], events:[]
});

test('prioritizes observed problems and bounds timestamps by the recorded interval', () => {
  const s = sample();
  s.events = [
    {kind:'rpe',t0:23000,rpe:20}, {kind:'rpe',t0:14000,rpe:14}, {kind:'rpe',t0:18000,rpe:18},
    {kind:'rpe',t0:18100,rpe:26}, {kind:'rpe',t0:18300,rpe:18},
    {kind:'gap',t0:15000,t1:15005,detail:'emg 采样中断'}, {kind:'gap',t0:16000,t1:16101,detail:'imu 采样中断'},
    {kind:'manual',label:'完整动作',target:'quality_drop',t0:11000,t1:12970},
    {kind:'manual',label:'电极运动伪迹',t0:13500,t1:14500}, {kind:'quality',t0:16000,t1:17000}
  ];
  s.reps=[{t0:16000,t1:17000,rom_deg:32,duration_s:1}];
  const {points,next}=summarize(s);
  assert.equal(points.length,5);
  assert.equal(points.find(p=>p.title==='采样连续性').time,'6–6.101 秒');
  assert.equal(points.find(p=>p.title==='人工动作复核标记').time,'1–2.97 秒');
  assert.equal(points.find(p=>p.title==='最高用力自评').time,'8 秒');
  const boardTimes = title => {
    const point = points.find(p => p.title === title);
    return [point.t0,point.t1];
  };
  assert.deepEqual(boardTimes('人工动作复核标记'),[11000,12970]);
  assert.deepEqual(boardTimes('最高用力自评'),[18000,18000]);
  assert.match(points.find(p=>p.title==='最高用力自评').detail,/上一次为 14\/20（第 4 秒）/);
  assert.match(points.find(p=>p.title==='动作幅度或用时偏离').detail,/32°/);
  assert.match(next.join(' '),/收包/);
});

test('excludes unverified camera records and keeps non-target and fatigue evidence distinct', () => {
  const s = sample();
  s.baseline={rms:9,mdf:70};
  s.events=[
    {kind:'video_rep',session_id:'other',t0:10900,t1:12200,rom_deg:15,reference_rom_deg:100},
    {kind:'non_target',t0:11200,t1:18100}, {kind:'fatigue_trend',t0:16100,t1:19000}
  ];
  assert.deepEqual(summarize(s).points.map(p=>p.title),['肌电联合变化提示','未计入完整重复']);
  s.config.fatigueEnabled=false;
  s.protocol.monitorMode='isometric';
  assert.deepEqual(summarize(s).points,[]);
});

test('uses recorded minimum-angle evidence for a synchronized, matching push-up repetition', () => {
  const s=sample();s.protocol.exercise='俯卧撑';
  const rep={kind:'video_rep',t0:11000,t1:12500,session_id:s.id,pose_source:'live_capture',task:'俯卧撑',side:'right',pose_rule:'side-view-v1',elbow_min_deg:90,torso_at_min_deg:140};
  s.events=[rep];
  const p=summarize(s).points.find(e=>e.title==='摄像参考偏离');
  assert.equal(p.time,'1–2.5 秒');
  assert.match(p.detail,/躯干/);
  rep.side='left';
  assert.deepEqual(summarize(s).points,[]);
});

test('bench, empty and sparse recordings do not acquire invented training events', () => {
  const s=sample();s.source='bench';s.events=[{kind:'rpe',t0:11000,rpe:20}];
  assert.deepEqual(summarize(s).points,[]);
  s.raw.emg[0].clipped=true;
  const report=summarize(s);
  assert.deepEqual(report.points.map(p=>p.title),['首个肌电削顶点']);
  assert.doesNotMatch(report.next.join(' '),/姿态|疲劳|评分/);
  s.source='device';s.benchEvidence={};
  assert.deepEqual(summarize(s).points,report.points);
  assert.deepEqual(summarize({}).points,[]);
});
