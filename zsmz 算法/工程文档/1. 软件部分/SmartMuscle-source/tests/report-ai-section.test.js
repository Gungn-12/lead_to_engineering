const test=require('node:test');
const assert=require('node:assert/strict');
const ai=require('../assets/studio/report-ai-evidence.js');
const insight=require('../assets/studio/report-ai-section.js');
const report=require('../assets/studio/report.js');
const {verifyDocument}=require('../assets/studio/report-detail.js');
const {Session,restoreSession}=require('../assets/studio/engine.js');

test('includes only an explicitly generated, evidence-matched interpretation across archives and export',()=>{
  const session=new Session({},'device');
  session.add('emg',{seq:0,t_ms:500,value:3});
  const snapshot=session.snapshot(),evidence=ai.build(snapshot);
  const paragraph={text:'{{source}}。{{posture}}。',refs:['source','posture']};
  assert(!report.html(snapshot).includes('id="ai-insight"'));
  snapshot.protocol.aiInsight=insight.create(snapshot,evidence,{paragraphs:[paragraph]},'technique');
  assert(snapshot.protocol.aiInsight);
  const restored=restoreSession(JSON.parse(JSON.stringify(snapshot))).snapshot();
  const html=report.html(restored);
  assert(html.includes('id="ai-insight"'));
  assert(html.includes(ai.expand(paragraph.text,evidence)));
  assert(html.includes('动作姿态与节律 · 由模型根据本场指标生成'));
  assert.doesNotThrow(()=>verifyDocument(html,false));

  const differentId={...restored,id:restored.id+'-other'};
  assert.equal(insight.html(differentId),'');
  restored.events.push({kind:'rpe',t0:500,t1:500,rpe:9});
  assert.equal(insight.html(restored),'');
  assert(!report.html(restored).includes('id="ai-insight"'));
});

test('withholds a tampered or non-human interpretation while preserving the ordinary report',()=>{
  const session=new Session({},'device');
  session.add('emg',{seq:0,t_ms:300,value:2});
  const s=session.snapshot(), ev=ai.build(s);
  s.protocol.aiInsight=insight.create(s,ev,{paragraphs:[{text:'{{source}}。',refs:['source']}]},'overview');
  assert(s.protocol.aiInsight);
  s.protocol.aiInsight.narrative.paragraphs[0].text='<script>wrong</script>';
  assert(!insight.html(s));
  assert(!report.html(s).includes('id="ai-insight"'));
  assert(!insight.html({...s,source:'bench'}));
});
