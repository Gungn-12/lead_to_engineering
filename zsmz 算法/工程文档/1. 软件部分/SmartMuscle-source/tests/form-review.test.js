'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const review = require('../assets/studio/form-review.js');
const quality = require('../assets/studio/quality.js');
const session = (events = [], overrides = {}) => ({id:'A', source:'device', protocol:{exercise:'俯卧撑',side:'右'}, events, ...overrides});
const pose = (overrides = {}) => ({
  kind:'video_rep', pose_rule:review.RULE_VERSION, session_id:'A', pose_source:'live_capture', side:'right', task:'俯卧撑',
  elbow_min_deg:95, torso_at_min_deg:175, ...overrides
});
const label = (t0,t1,target,tag='完整动作') => ({kind:'manual',label:tag,t0,t1,target});

test('push-up report uses both measured bottom angles and only matching synchronized repetitions',()=>{
  const s = session([pose(), pose({torso_at_min_deg:149}), pose({task:'肘屈伸'}), pose({pose_source:'file'}),
    pose({session_id:'B'}),pose({side:'left'}), pose({torso_at_min_deg:null}), {kind:'video_rep',form:{severity:'ok'}},
    pose({kind:'video_occlusion'})]);
  const r = review.summarize(s);
  assert.deepEqual([r.eligible,r.passed,r.excluded,r.rate],[2,1,6,50]);
  assert.match(r.detail,/躯干偏离直线 1 次/);
  assert.match(r.detail,/遮挡中断识别 1 段/);
  assert.equal(quality.score(s).items.find(i=>i.key==='camera').value,50);
});

test('curl measures amplitude retention against same-set demonstrations; demonstration repetitions do not count as passes',()=>{
  const metric = (v={})=>pose({task:'肘屈伸',rom_deg:82,reference_rom_deg:100,elbow_min_deg:50,...v});
  const s = session([metric({reference_rep:true}), metric(),metric({rom_deg:79}),metric({reference_rom_deg:null})],{protocol:{exercise:'坐姿肘屈伸',side:'右'}});
  const r=review.summarize(s);
  assert.equal(r.referenceCount,1);
  assert.deepEqual([r.passed,r.eligible,r.rate],[1,2,50]);
  assert.match(r.detail,/示范姿态尚待指导者确认/);
});

test('independent full-action labels yield one vote each; ambiguous overlapping intervals and non-action labels stay out',()=>{
  const s=session([label(0,100,'standard'),label(0,100,'standard'),label(100,200,'quality_drop'),label(200,310,'standard'),
    label(300,410,'quality_drop'),label(500,600,'standard','等长保持'),label(600,750,'higher_exertion')]);
  const r=review.summarize(s);
  assert.deepEqual([r.passed,r.eligible,r.excluded,r.rate],[1,2,2,50]);
  assert.equal(r.source,'人工逐次复核');
});

test('legacy uncertain vision, bench and static tasks never acquire a human form score; rhythm has its own denominator',()=>{
  const r = review.summarize(session([{kind:'video_rep',form:{severity:'ok'}}],{reps:[{duration_s:1},{duration_s:3},{duration_s:2}]}));
  assert.equal(r.rate,null);assert.match(r.rhythm.value,/2.0 秒/);
  assert.equal(review.summarize(session([pose()], {source:'bench'})).rate,null);
  assert.equal(review.summarize(session([pose()], {protocol:{exercise:'等长保持'}})).rate,null);
  assert.equal(quality.score(session([{kind:'video_rep'}])).items.some(i=>i.key==='camera'),false);
});
