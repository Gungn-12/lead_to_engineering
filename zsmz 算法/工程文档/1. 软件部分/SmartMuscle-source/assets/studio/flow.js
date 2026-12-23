'use strict';
// A small workflow layer. Acquisition, storage and analysis keep their original APIs.
const PAGE_INFO={overview:['训练工作台','从连接臂带到训练复盘，按步骤完成一次记录。'],device:['连接设备','先选择一条连接方式；首次接板时再核对采样参数。'],live:['采集训练','填写本场信息，建立参考，然后开始记录。'],analysis:['分析复核','先看训练表现，再核对异常片段与信号质量。'],personal:['生成报告','将本场观察、复核结果与原始证据整理成个人报告。'],history:['训练记录','打开已归档场次，或比较同条件下的两次训练。'],data:['数据与备份','电脑磁盘上到底存了什么、存在哪、怎么带走和恢复。'],stability:['链路稳定性测试','连续收包测试：到达间隔、丢包跳变、断流与解析失败。'],compare:['需求覆盖与对比','任务书逐项对照，以及与同类作品的强弱项。'],more:['更多功能','研究、联调与验证工具集中在这里。'],methods:['算法与方法库','每个方法的状态、代码位置与文献出处。'],dataset:['数据集与数据库','自建数据集：选条件、挑场次、存组合、导出清单。'],datasets:['公开数据体验','用已下载的真人记录体验完整流程，数据来源独立标记。'],coach:['录像与姿态参考','可选步骤：保持目标关节可见，录像需与设备时间对齐。'],review:['片段回放','查看已定位的原始信号，并载入同场录像核对。']};
const originalPage=page;
page=function(id){originalPage(id);const info=PAGE_INFO[id]||PAGE_INFO.overview;$('pageTitle').textContent=info[0];$('pageDescription').textContent=info[1];$('pageEyebrow').textContent=['device','live','analysis','personal'].includes(id)?'本次训练 · '+({device:'01 / 04',live:'02 / 04',analysis:'03 / 04',personal:'04 / 04'}[id]):'SMARTMUSCLE · 训练管理';const parent={coach:'live',review:'analysis'}[id]||id;document.querySelectorAll('nav button[data-page]').forEach(b=>{b.classList.toggle('active',b.dataset.page===parent);if(b.dataset.page===parent)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');});if(id==='live'&&session.cursor===null)$('live').querySelector('.training-info').open=true;renderFlow();if(id==='overview')renderHome();if(id==='analysis')renderWorkspace(true);};
document.querySelector('.brand').onclick=e=>{e.preventDefault();page('overview');};
document.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>{if(b.dataset.openEvents)showAnalysisTab('events');page(b.dataset.go);});
for(const b of document.querySelectorAll('[data-connection]'))b.onclick=()=>{document.querySelectorAll('[data-connection]').forEach(x=>{x.classList.toggle('active',x===b);x.setAttribute('aria-selected',String(x===b));});document.querySelectorAll('[data-connection-panel]').forEach(x=>x.classList.toggle('hidden',x.dataset.connectionPanel!==b.dataset.connection));};
function showAnalysisTab(name){document.querySelectorAll('[data-analysis-tab]').forEach(b=>{b.classList.toggle('active',b.dataset.analysisTab===name);b.setAttribute('aria-selected',String(b.dataset.analysisTab===name));});document.querySelectorAll('[data-analysis-panel]').forEach(p=>p.classList.toggle('hidden',p.dataset.analysisPanel!==name));}
document.querySelectorAll('[data-analysis-tab]').forEach(b=>b.onclick=()=>showAnalysisTab(b.dataset.analysisTab));
const originalNewSession=$('newSession').onclick;$('newSession').onclick=()=>{const old=session.id;originalNewSession();if(session.id!==old)page('device');};
const originalStart=$('start').onclick;$('start').onclick=()=>{originalStart();if(recording){$('live').querySelector('.training-info').open=false;$('live').querySelector('.preparation').open=false;renderFlow();}};
const originalPause=$('pause').onclick;$('pause').onclick=()=>{originalPause();renderFlow();};
$('homePrimary').onclick=()=>page(recording?'live':session.cursor!==null?($('reportPreview').srcdoc?'personal':'analysis'):transportName!=='未连接'?'live':'device');
function renderHome(){
 const has=session.cursor!==null,publicData=session.source==='public';$('newSession').classList.toggle('hidden',!has);
 $('homeStateTitle').textContent=recording?'训练正在记录中':has?'本场记录已就绪':'开始一次训练记录';
 $('homeStateDescription').textContent=recording?'采集保持进行中，可以返回查看信号、记录阶段与本人评分。':has?(publicData?'已载入公开真人记录。接下来查看变化，并回看重点片段。':'接下来查看本场变化、复核片段，再生成个人报告。'):'先连接臂带，再填写训练信息并开始采集。';
 const subject=session.protocol.subject||'未填写代号',exercise=session.protocol.exercise||'未填写任务';$('homeSessionMeta').textContent=has?subject+' · '+exercise+' · '+(publicData?'公开记录回放':'当前场次 '+(session.protocol.visit||'')):'';
 const connected=transportName!=='未连接';const text=recording?'返回采集训练':has?($('reportPreview').srcdoc?'查看本场报告':'查看本场分析'):connected?'进入采集训练':'连接设备，开始训练';$('homePrimary').replaceChildren(document.createTextNode(text),textNode('span','→'));
 let stage=recording?1:has?2:connected?1:0;if(has&&$('reportPreview').srcdoc)stage=3;
 document.querySelectorAll('.process-list li').forEach((li,i)=>{li.classList.toggle('current',i===stage);li.classList.toggle('completed',i<stage);li.querySelector('.process-status').textContent=i===stage?'下一步':i<stage?(publicData?'已载入':'已进入'):'待开始';});
}
let flowStamp='',flowSession=null;
function renderFlow(){
 if(flowSession!==session){flowSession=session;delete $('reportSaveState').dataset.reportIssue;$('reportSaveState').textContent='可下载 HTML 或打印为 PDF。';$('reportPreview').srcdoc='';flowStamp='';}
 const stamp=session.id+':'+recording+':'+session.cursor+':'+transportName+':'+Boolean(session.baseline)+':'+Boolean(session.restBaseline)+':'+session.events.length;if(stamp===flowStamp)return;flowStamp=stamp;
 $('headerStatus').textContent=recording?'采集中':session.source==='public'&&session.cursor!==null?'公开数据回放':session.cursor!==null?'本场记录已载入':'准备开始';$('headerStatus').parentElement.classList.toggle('is-recording',recording);
 $('connectionSummary').textContent=transportName==='未连接'?'尚未建立连接':transportName;
 const firstTimes=['emg','imu','flex'].map(k=>session.raw[k][0]?.t_ms).filter(Number.isFinite),duration=firstTimes.length?Math.max(0,(session.cursor-Math.min(...firstTimes))/1000):0;
 $('captureState').textContent=recording?'正在采集 · '+format(duration,1)+' s':session.cursor===null?'尚未开始采集':'采集已停止 · '+format(duration,1)+' s';$('captureState').classList.toggle('is-recording',recording);
 $('prepSummary').textContent=session.restBaseline&&session.baseline?'静息与同负荷参考已建立':'展开检查佩戴与本场参考';
 const ready=[['EMG',!!session.windows.length],['IMU',!!session.stats.imu.accepted],['柔性标定',session.config.mechanicalKind!=='fmg'&&!!session.stats.flex.accepted&&(session.config.flexUnit==='mm'||Number.isFinite(session.config.flexSlope))]];
 $('readinessList').replaceChildren(...ready.map(([name,ok])=>textNode('span',name+' · '+(ok?'有数据':'待检查'),ok?'ready-pill is-ready':'ready-pill')));
 const e=session.events.filter(e=>e.kind==='protocol_phase').at(-1);$('phaseState').textContent=e?'当前阶段：'+e.detail+' · '+shortTime(e.t0):'开始采集后，可记录训练、休息与恢复阶段。';
 $('eventTabCount').textContent=session.events.filter(e=>['quality','fatigue_trend','gap','incomplete','non_target'].includes(e.kind)).length||'';
 if(!$('overview').classList.contains('hidden'))renderHome();
}
page('overview');
