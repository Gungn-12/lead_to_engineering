const test = require('node:test');
const assert = require('node:assert/strict');
const report = require('../assets/studio/report-detail.js');
const protocol = require('../assets/studio/report-protocol.js');
const helpers = {section: (_,s)=>s, table: (_,rows)=>JSON.stringify(rows), escape: String};
function sample() {
  return {source:'public',protocol:{dataset:'SWIFTIES v5 15172815',visit:'DyEl25',exercise:'坐姿肘屈伸'},
    raw:{emg:[{t_ms:10000,value:1},{t_ms:12000,value:2}],imu:[],flex:[]},events:[],reps:[],config:{},windows:[]};
}
test('all project topics, including missing modalities and independent validation, are visible chapters', () => {
  const html=report.html(sample());
  for(const heading of ['三模态采集原型','训练任务与采集协议','动作分割','疲劳进程与多模态特征演变','同一时刻的信号证据','缺失、丢包与非目标片段','多模态解释边界','单、双与三模态的效果比较','个体差异与重复测量']) {
    assert.ok(html.includes(heading),heading);
  }
  for (const id of ['protocol','stages','evolution','replay','quality','study']) {
    assert.ok(html.includes('href="#chapter-'+id+'"') && html.includes('id="chapter-'+id+'"'));
  }
  assert.doesNotMatch(html,/<details|undefined|NaN/);
});
test('distinguishes source protocol, an actual preflight confirmation, and termination from end of sampling',()=>{
  const s=sample(), phases={basis:'无阶段标记'};
  s.protocol.preflight={checkSafety:true};
  let html=protocol.protocol(s,phases,helpers);
  assert.match(html,/25% MVC/);assert.doesNotMatch(html,/操作者已确认/);
  assert.match(html,/未记录带原因的终止标记/);
  s.source='device';s.events=[{kind:'termination',t0:11500,t1:11500,reason:'主动结束',rpe:12}];
  html=protocol.protocol(s,phases,helpers);
  assert.match(html,/人体连接的安全供电或隔离（操作者已确认）/);
  assert.match(html,/距开始 1.5 秒，主动结束/);assert.match(html,/RPE 为 12 分/);
  assert.doesNotMatch(html,/25% MVC/);
});
