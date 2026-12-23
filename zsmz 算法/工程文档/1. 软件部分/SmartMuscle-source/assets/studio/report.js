'use strict';
(function(root){
const monitoring=typeof module!=='undefined'?require('./monitor.js'):root.SmartMonitor;
const insights=typeof module!=='undefined'?require('./insights.js'):root.SmartInsights;
const base=typeof module!=='undefined'?require('./report-core.js'):root.SmartReport;
const esc=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const finite=a=>a.filter(Number.isFinite),avg=a=>a.length?a.reduce((s,x)=>s+x,0)/a.length:null;
const fmt=(v,n=1)=>Number.isFinite(v)?v.toFixed(n):'待采集';
const delta=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a)>1e-9?(b-a)/Math.abs(a)*100:null;
const cv=a=>{a=finite(a);const m=avg(a);return a.length>=3&&m>0?Math.sqrt(avg(a.map(x=>(x-m)**2)))/m*100:null};
function split(rows,key){const a=rows.filter(r=>Number.isFinite(r[key]));if(a.length<6)return {n:a.length,first:null,last:null,change:null};const n=Math.floor(a.length/3),first=avg(a.slice(0,n).map(r=>r[key])),last=avg(a.slice(-n).map(r=>r[key]));return {n:a.length,batch:n,first,last,change:delta(first,last)}}
function changeText(z,unit){return z.change===null?'当前有效记录不足，暂不比较前后变化。':'前段均值 '+fmt(z.first)+' '+unit+'，后段 '+fmt(z.last)+' '+unit+'，'+(z.change>=0?'增加':'减少')+' '+fmt(Math.abs(z.change))+'%。'}
function line(rows,key,label,color,events=[]){const a=rows.filter(r=>Number.isFinite(r[key]));if(!a.length)return '<div class="empty">'+esc(label)+'：尚无可显示的有效记录。</div>';const t=r=>r.t1??r.t_ms,start=t(a[0]),end=t(a.at(-1));let lo=Infinity,hi=-Infinity;for(const r of a){lo=Math.min(lo,r[key]);hi=Math.max(hi,r[key])}const y=v=>150-(v-lo)/(hi-lo||1)*108,x=v=>58+(v-start)/Math.max(1,end-start)*790;let path='',prev=null;for(let i=0;i<a.length;i+=Math.max(1,Math.ceil(a.length/650))){const r=a[i];path+=(!prev||t(r)-t(prev)>1200?'M':'L')+x(t(r)).toFixed(1)+','+y(r[key]).toFixed(1);prev=r}let annotations='';for(const e of events.slice(0,50)){if(e.t1<start||e.t0>end)continue;const left=x(Math.max(start,e.t0)),right=x(Math.min(end,e.t1));annotations+='<rect x="'+left.toFixed(1)+'" y="30" width="'+Math.max(2,right-left).toFixed(1)+'" height="125" fill="#fff0d7"><title>'+esc(e.detail)+' '+fmt(e.t0/1000)+'–'+fmt(e.t1/1000)+'s</title></rect>'}return '<figure><figcaption>'+esc(label)+'</figcaption><svg viewBox="0 0 900 190" role="img" aria-label="'+esc(label)+'"><rect width="900" height="190" fill="#ffffff"/>'+annotations+'<path d="M58 38H850 M58 94H850 M58 150H850" stroke="#e4eaf2"/><path class="trace" d="'+path+'" fill="none" stroke="'+color+'" stroke-width="2.1"/><g fill="#435671" font-size="12"><text x="4" y="43">'+fmt(hi)+'</text><text x="4" y="151">'+fmt(lo)+'</text><text x="58" y="178">'+fmt(start/1000)+' s</text><text x="788" y="178">'+fmt(end/1000)+' s</text></g>'+a.filter((_,i)=>i%Math.max(1,Math.ceil(a.length/650))===0).map(r=>'<circle class="point" cx="'+x(t(r)).toFixed(1)+'" cy="'+y(r[key]).toFixed(1)+'" r="2" fill="'+color+'"/>').join('')+'</svg></figure>'}
function timeline(events,end,start=0){const selected=events.filter(e=>['fatigue_trend','quality','manual','video_manual'].includes(e.kind)),colors={fatigue_trend:'#c06d11',quality:'#2867a5',manual:'#638274',video_manual:'#638274'};return '<figure><figcaption>重点复核时间轴 · 每条保留设备时间</figcaption><svg viewBox="0 0 900 155" role="img" aria-label="异常与人工标注时间轴"><rect width="900" height="155" fill="#ffffff"/>'+['肌电联合变化','参考动作偏离','人工标注'].map((s,i)=>'<text x="0" y="'+(34+i*39)+'" fill="#435671" font-size="13">'+s+'</text><path d="M130 '+(30+i*39)+'H860" stroke="#e4eaf2"/>').join('')+selected.map(e=>{const row=e.kind==='fatigue_trend'?0:e.kind==='quality'?1:2;return '<rect x="'+(130+730*(e.t0-start)/Math.max(1,end-start)).toFixed(1)+'" y="'+(20+39*row)+'" width="'+Math.max(3,730*(e.t1-e.t0)/Math.max(1,end-start)).toFixed(1)+'" height="18" rx="3" fill="'+colors[e.kind]+'"><title>'+esc(e.detail)+' '+fmt(e.t0/1000)+'–'+fmt(e.t1/1000)+' s</title></rect>'}).join('')+'<text x="130" y="148" fill="#435671" font-size="12">'+fmt(start/1000)+' s</text><text x="800" y="148" fill="#435671" font-size="12">'+fmt(end/1000)+' s</text></svg></figure><p class="caption">颜色表示提示来源，不表示诊断等级。重叠提示可能来自同一段连续变化，不能把条数当疲劳次数。</p>'}
const trainingReview = typeof module !== 'undefined' ? require('./training-review.js') : root.SmartTrainingReview;
const formReview = typeof module !== 'undefined' ? require('./form-review.js') : root.SmartFormReview;
const aiSection = typeof module !== 'undefined' ? require('./report-ai-section.js') : root.SmartReportAISection;
const reportDetail = typeof module !== 'undefined' ? require('./report-detail.js') : root.SmartReportDetail;
const reportStyles = `
:root {
  color-scheme:light;
  --paper:#f5f6ee;--surface:#fff;--layer:#edf1e8;--ink:#10271a;--body:#314539;
  --muted:#58675c;--line:#dfe6d9;--accent:#276a31;--tint:#e2f7dc;--mint:#ebf6e3;
  --forest:#0b2116;--lime:#72ef4b;
  --plot:#fff;--grid:#e5e9df;
}
* {box-sizing:border-box}
html {background:var(--paper);color:var(--ink)}
body {
  max-width:1120px;margin:0 auto;padding:clamp(16px,3vw,38px);
  font:16px/1.65 "DM Sans",Inter,"PingFang SC","Microsoft YaHei",system-ui,sans-serif;
  color:var(--body);overflow-wrap:anywhere
}
h1,h2,h3,dt,strong,b,figcaption {color:var(--ink)}
h1 {font-weight:700;font-size:clamp(26px,3.4vw,38px);letter-spacing:-.045em;line-height:1.23;margin:12px 0}
h2 {margin:24px 0 12px;font-size:clamp(19px,2.2vw,23px);letter-spacing:-.025em;line-height:1.4}
h3 {margin:0 0 8px;font-size:16px;line-height:1.45}
p {margin:9px 0}
a,summary {color:var(--accent)}
a:focus-visible,summary:focus-visible {outline:2px solid var(--accent);outline-offset:4px}
.report-header,.feedback-card,.report-section,.function-results,.card,.story,.action,.result,.hero,.note,.empty,figure,details {
  min-width:0;border:1px solid var(--line);background:var(--surface);border-radius:18px
}
.report-header {display:flex;justify-content:space-between;align-items:center;gap:20px;padding:clamp(20px,3.3vw,34px)}
.report-header small {display:inline-flex;align-items:center;gap:8px;color:var(--accent);font-weight:650;font-size:13px}
.report-header small:before {content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
.facts {display:flex;align-items:center;flex-wrap:wrap;gap:4px 12px;font-size:14px;color:var(--muted)}
.facts span+span {border-left:1px solid var(--line);padding-left:12px}
.report-duration {display:grid;align-content:center;justify-items:start;flex-shrink:0;border-radius:14px;background:var(--tint);min-width:136px;padding:12px 18px}
.report-duration span {font-size:13px;color:var(--muted)}
.report-duration strong {font:650 clamp(23px,3vw,33px)/1.25 "DM Sans",Inter,system-ui,sans-serif;letter-spacing:-.04em;font-variant-numeric:tabular-nums}
.report-duration em {font:500 14px/1.4 system-ui,sans-serif;letter-spacing:0;margin-left:5px}
.feedback-grid,.grid,.cards {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.cards {grid-template-columns:repeat(auto-fit,minmax(min(165px,100%),1fr));margin:14px 0}
.feedback-card,.card,.story,.action,.result,.hero,.note,.empty {padding:clamp(16px,2.1vw,23px);overflow-wrap:anywhere}
.feedback-card {position:relative;font-variant-numeric:tabular-nums}
.feedback-card:first-child:not(.pending) {background:var(--forest);border-color:transparent;color:#e2eddf}
.feedback-card:first-child:not(.pending) :is(h3,strong) {color:white}
.feedback-card:first-child:not(.pending) small {color:#c6d8c7}
.effort-profile {margin-top:10px}
.effort-profile svg {height:46px;background:transparent;overflow:visible}
.effort-profile .chart-grid {stroke:#45604e;stroke-dasharray:2 5}
.effort-profile .chart-path {fill:none;stroke:var(--lime);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.effort-profile .chart-dot {fill:var(--lime);stroke:var(--forest);stroke-width:1}
.effort-profile .chart-time {display:flex;justify-content:space-between;gap:8px;color:#c6d8c7;font-size:11px;line-height:1.4}
.feedback-card:nth-child(3):not(.pending) {border-color:#d6e1cf}
.feedback-card.pending {background:var(--surface)}
.feedback-card h3,.card span,.report-duration span {font-size:14px;font-weight:550}
.feedback-card strong,.card strong {display:block;font-size:clamp(22px,2.9vw,31px);line-height:1.35;letter-spacing:-.045em;margin:7px 0}
.feedback-card small,.caption,.muted {color:var(--muted);font-size:13px}
.feedback-card small {display:block;margin-top:8px}
.feedback-card p {margin:4px 0}
.report-section {margin-top:14px;padding:17px 22px;background:var(--mint);border-color:#d7e6cf}
.report-section h2 {margin:0 0 8px}
.report-section p {margin:5px 0}
.ai-report-paragraph {padding:9px 0;break-inside:avoid}.ai-report-paragraph+.ai-report-paragraph {border-top:1px solid var(--line)}.ai-report-paragraph small {color:var(--muted);font-size:12px}
.function-results {margin:0;padding:4px 20px}
.function-results div {display:grid;grid-template-columns:minmax(108px,.34fr) minmax(0,1fr);gap:12px;padding:12px 0}
.function-results div+div {border-top:1px solid var(--line)}
.function-results dt {font-weight:600}.function-results dd {margin:0}
footer,.footer {color:var(--muted);font-size:12px;margin:22px 0 0;padding-top:12px;border-top:1px solid var(--line)}
details {overflow-x:auto;padding:16px 18px;margin:16px 0}
summary {cursor:pointer;font-weight:600}
.section {border-top:1px solid var(--line);margin-top:22px}
.story,.hero,.action,.result,.empty {margin:12px 0}
figure {margin:16px 0;padding:14px 16px}
figcaption {font-weight:600;margin-bottom:10px}
svg {width:100%;height:auto;display:block;background:var(--plot)}
svg text {fill:var(--muted);font:12px system-ui,sans-serif}
svg path[stroke="#e4eaf2"] {stroke:var(--grid)}
svg rect[fill="#fff0d7"] {fill:#fcead2}
table {width:100%;border-collapse:collapse;color:var(--body);font-size:13px;line-height:1.5;background:var(--surface)}
td,th {padding:9px;text-align:left;border-bottom:1px solid var(--line)}
th {background:var(--layer);color:var(--ink)}
@media(max-width:620px) {
  body {padding:12px}
  .report-header {padding:18px;align-items:start;gap:10px;flex-wrap:wrap}
  .report-duration {min-width:0;display:flex;gap:7px;align-items:center;padding:4px 9px;border-radius:7px}
  .report-duration strong {font-size:16px}.report-duration em {font-size:12px}
  .feedback-grid,.grid {grid-template-columns:1fr}
  .feedback-card,.card,.report-section {padding:15px}
  .function-results {padding:3px 15px}.function-results div {grid-template-columns:1fr;gap:2px}
  .feedback-card strong {font-size:23px}
  table {font-size:12px}td,th {padding:6px 3px}
}
.report-contents {display:flex;align-items:center;flex-wrap:wrap;gap:6px 14px;margin:18px 0 8px;padding:12px 16px;border-radius:12px;background:var(--mint)}
.report-contents strong {color:var(--ink);font-size:14px}
.report-contents a {font-size:14px;text-underline-offset:3px}
.report-group {scroll-margin-top:8px}
.detail-chapter {margin:20px 0;padding:18px 22px;border:1px solid var(--line);border-radius:15px;background:var(--surface)}
.detail-chapter h2 {margin:0 0 9px}
.detail-chapter h3 {margin:12px 0 4px}
.detail-table {max-width:100%;overflow-x:auto}
.detail-table th[scope=row] {font-weight:600;background:transparent}
.review-list {padding-left:1.4em}.review-list li+li {margin-top:10px}
.detail-chapter .caption {margin:8px 0 0}
@media(max-width:620px){.detail-chapter{padding:12px}.detail-table td,.detail-table th{min-width:4em}}
@media print {
  .report-contents {display:none}
  .detail-chapter {margin:7px 0;padding:7px 10px;border-radius:7px}
  .detail-chapter p {margin:4px 0}
  .detail-chapter h3 {margin:6px 0 3px}
  .detail-chapter ul,.detail-chapter ol {margin:5px 0}
  .review-list li+li {margin-top:5px}
  .detail-table {overflow:visible}
  .detail-table thead {display:table-header-group}
  .detail-table td,.detail-table th {padding:3px 6px;font-size:10.5px}
  .detail-chapter p {orphans:2;widows:2}
  .detail-chapter h2,.detail-chapter h3,.detail-chapter > p:first-of-type {break-after:avoid}
  .review-list li {break-inside:avoid}
  :root {--paper:#fff;--surface:#fff;--layer:#f3f4f7;--ink:#151823;--body:#293040;--muted:#465066;--line:#c8ccda;--tint:#fff;--mint:#fff}
  body {font-size:12px;line-height:1.45;max-width:none;margin:0;padding:8px}
  .report-header {border:0;border-bottom:1px solid var(--line);border-radius:0;padding:0 0 7px}
  .report-header h1 {font-size:23px;margin:3px 0 5px}
  .report-header small,.facts,.report-duration span {font-size:11px}
  .report-duration {border:1px solid var(--line);min-width:0;padding:5px 9px}
  .report-duration strong {font-size:19px}
  h2 {font-size:16px;margin:12px 0 6px;break-after:avoid}
  .feedback-grid {grid-template-columns:1fr 1fr;gap:6px}
  .feedback-grid .feedback-card {padding:7px 10px;background:white;border:1px solid var(--line);border-radius:7px}
  .feedback-grid .feedback-card:first-child:not(.pending) {background:white;color:var(--body)}
  .feedback-grid .feedback-card:first-child:not(.pending) :is(h3,strong) {color:var(--ink)}
  .feedback-grid .feedback-card:first-child:not(.pending) small {color:var(--muted)}
  .effort-profile {display:none}
  .feedback-card strong {font-size:17px;margin:2px 0}
  .feedback-card h3 {font-size:12px}
  .feedback-card small,.muted,.caption {font-size:10.5px}.feedback-card small {margin:3px 0}
  .report-section {margin-top:8px;padding:7px 10px;border-radius:7px}
  .function-results {padding:1px 9px;border-radius:7px}.function-results div {grid-template-columns:1fr 3fr;padding:3px 0;gap:6px}
  .feedback-card,.report-section,.function-results div,.action,.story,figure,tr {break-inside:avoid}
  details {display:none}
  footer,.footer {font-size:10px;margin-top:5px;padding-top:3px;break-inside:avoid}
}
`;
function reportHeader(source, title, facts, duration) {
  const metadata = facts.map(fact => '<span>'+esc(fact)+'</span>').join('');
  const time = Number.isFinite(duration) ? '<div class="report-duration"><span>记录时长</span><strong>'+fmt(duration)+'<em>秒</em></strong></div>' : '';
  return '<header class="report-header"><div><small>'+esc(source)+'</small><h1>'+esc(title)+'</h1><div class="facts">'+metadata+'</div></div>'+time+'</header>';
}
function effortProfile(s) {
  const streams = Object.values(s.raw || {}).filter(data => data.length);
  if (!streams.length) return '';
  const start = Math.min(...streams.map(data => data[0].t_ms));
  const end = Math.max(...streams.map(data => data.at(-1).t_ms));
  const ratings = (s.events || []).filter(e => e.kind === 'rpe' && Number.isInteger(e.rpe) &&
    e.rpe >= 6 && e.rpe <= 20 && e.t0 >= start && e.t0 <= end).sort((a,b) => a.t0 - b.t0);
  if (ratings.length < 2) return '';
  const first = ratings[0], last = ratings.at(-1), span = last.t0 - first.t0;
  if (span <= 0) return '';
  const stride = Math.max(1, Math.ceil(ratings.length / 200));
  const points = ratings.filter((_,i) => i % stride === 0 || i === ratings.length - 1).map(e => ({
    x:(4 + 292 * (e.t0 - first.t0) / span).toFixed(1), y:(40 - 35 * (e.rpe - 6) / 14).toFixed(1)
  }));
  const seconds = ms => fmt((ms - start) / 1000) + ' s';
  const path = points.map(p => p.x + ',' + p.y).join(' ');
  const dots = points.length <= 20 ? points.map(p => '<circle class="chart-dot" cx="'+p.x+'" cy="'+p.y+'" r="2.7"/>').join('') : '';
  return '<div class="effort-profile"><svg viewBox="0 0 300 46" preserveAspectRatio="none" role="img" aria-label="本人用力评分随训练时间的变化，量表范围 6 至 20"><path class="chart-grid" d="M0 5H300 M0 22H300 M0 40H300"/><polyline class="chart-path" points="'+path+'"/>'+dots+'</svg><div aria-hidden="true" class="chart-time"><span>'+seconds(first.t0)+'</span><span>'+seconds(last.t0)+'</span></div></div>';
}
function feedbackCard(title, value, interpretation, evidence, available, chart = '') {
  return '<article class="feedback-card'+(available?'':' pending')+'"><h3>'+esc(title)+'</h3><strong>'+esc(value)+'</strong><p>'+esc(interpretation)+'</p>'+(evidence?'<small>'+esc(evidence)+'</small>':'')+chart+'</article>';
}
function functionResults(rows) {
  return '<h2>本场项目功能验证</h2><dl class="function-results">'+rows.map(([name,result])=>'<div><dt>'+esc(name)+'</dt><dd>'+esc(result)+'</dd></div>').join('')+'</dl>';
}
function traineeFeedback(s, duration, related) {
  const p=s.protocol||{}, t=trainingReview.summarize(s), form=formReview.summarize(s);
  const publicData=s.source==='public';
  const name=p.profileNick||p.subject||'本场训练者';
  const facts=[name,p.exercise,p.targetMuscle,Number.isFinite(p.load_kg)?p.load_kg+' kg':null].filter(Boolean);
  const source=publicData?'公开训练示例 · '+(p.dataset||'公开记录'):s.source==='device'?'本次设备采集':'导入训练记录';
  const channels=[['emg','肌电'],['imu','惯性'],['flex',s.config?.mechanicalKind==='fmg'?'压力':'机械输入']].filter(([k])=>s.raw?.[k]?.length).map(([,name])=>name);
  const feature=([key,label])=>feedbackCard(label,t[key].value,t[key].interpretation,t[key].evidence,t[key].available,key==='effort'&&t[key].available?effortProfile(s):'');
  const rows=[
    ['同步采集',channels.length?'已记录'+channels.join('、')+'。':'本场没有原始采样。'],
    ['肌电分析',s.windows?.length?'生成 '+s.windows.length+' 个有效肌电窗。'+(s.restBaseline?'已建立本场静息参考。':'缺少静息参考，无法量化相对静息的激活倍数。'):'缺少有效肌电窗，暂不能评价激活变化。'],
    ['姿态复核',form.eligible ? form.source+' · 已评 '+form.eligible+' 次完整动作。' : form.value+'。'+form.detail],
    ['训练报告','支持逐段回看和 HTML、PDF 导出；分析页可下载逐窗 CSV。']
  ];
  return '<main class="feedback" id="training-feedback">'+reportHeader(source,'本次训练反馈报告',facts,duration)+'<h2>训练者反馈</h2><div class="feedback-grid">'+feature(['effort','训练用力程度'])+feedbackCard('训练姿态符合度',form.value,form.detail,'',form.eligible>0)+feature(['activation','肌肉激活程度'])+feature(['change','前后段表现'])+'</div>'+aiSection.html(s)+'<section class="report-section"><h2>动作完成与节律</h2><p><b>'+esc(form.rhythm.value)+'</b>　'+esc(form.rhythm.detail)+'</p>'+(form.next?'<p><b>下次复核</b>　'+esc(form.next)+'</p>':'')+'</section>'+functionResults(rows)+reportDetail.html(s, related)+'</main>';
}
function benchFeedback(s, channels) {
  const available = channels.filter(c => c.points);
  const common = available.length === 3 ? Math.min(...available.map(c => c.last)) - Math.max(...available.map(c => c.first)) : null;
  const sync = common === null ? '正在比对三路记录，缺少'+channels.filter(c=>!c.points).map(c=>c.name).join('、')+'，无法计算三路交集。' :
    common <= 0 ? '三路首末时间范围没有正时长交集。' :
    '三路首末时间范围重叠 '+fmt(common/1000,3)+' 秒，可按同一板端时轴定位各通道。区间内连续性见下方缺口计数。';
  const windows = s.windows || [];
  const emg = channels.find(c => c.key === 'emg');
  const intervals = windows.filter(w => Number.isFinite(w.t0) && Number.isFinite(w.t1) && w.t1 > w.t0)
    .map(w=>[Math.max(emg.first,w.t0),Math.min(emg.last,w.t1)]);
  const covered = insights.union(intervals);
  const span = emg.last - emg.first;
  const coverage = emg.points && span > 0 ? '窗覆盖 '+fmt(covered/1000,2)+' 秒，占肌电记录时间跨度的 '+fmt(100*covered/span,1)+'%。重叠部分只计算一次。' :
    '计算覆盖率需要至少两个不同时刻的肌电样本。';
  const blockCount = s.benchEvidence?.blocks;
  const ingress = Number.isSafeInteger(blockCount) ? '已解码 '+blockCount+' 个 SMB1 包。' : '该记录未保存 SMB1 包计数。';
  return '<section class="feedback"><h2>这段台架记录验证了什么</h2><p>本场检查采集板输出能否在浏览器中重建为有时间戳的信号，并送入分析。训练用力程度、动作姿态和生理疲劳需要另采人体佩戴记录。</p>'+
    functionResults([
      ['码流接收', ingress+'收到 '+available.length+' 路输入、共 '+channels.reduce((n,c)=>n+c.points,0)+' 个样本点。'],
      ['通道时间对齐', sync+'传感器的实际采样时差仍需同一物理事件核验。'],
      ['肌电窗口处理', '生成 '+windows.length+' 个有效分析窗。'+coverage]
    ])+'</section>';
}

function html(s,related){const p=s.protocol||{},c=s.config||{},raw=s.raw||{},w=s.windows||[],reps=s.reps||[],ev=s.events||[],v=base.summary(s),rpe=v.rpe,lastRpe=rpe.at(-1),firstRpe=rpe[0],fat=ev.filter(e=>e.kind==='fatigue_trend'),quality=ev.filter(e=>e.kind==='quality'),rawTimes=Object.values(raw).filter(a=>a.length).map(a=>[a[0].t_ms,a.at(-1).t_ms]),start=rawTimes.length?Math.min(...rawTimes.map(x=>x[0])):0,end=rawTimes.length?Math.max(...rawTimes.map(x=>x[1])):0,duration=(end-start)/1000;
const emgReps=reps.filter(r=>r.emg&&Number.isFinite(r.emg.rms)&&Number.isFinite(r.emg.mdf)),descriptors=emgReps.length>=6?emgReps.map(r=>r.emg):w,rms=split(descriptors,'rms'),mdf=split(descriptors,'mdf'),rom=split(reps,'rom_deg'),tempo=split(reps,'duration_s'),periodCV=cv(reps.map(r=>r.duration_s)),rpeDelta=lastRpe&&firstRpe?lastRpe.rpe-firstRpe.rpe:null;
const activeStreams=['emg','imu','flex'].filter(k=>v.counts[k]>0),missing=['emg','imu','flex'].filter(k=>!v.counts[k]),streamIssues=Object.entries(s.stats||{}).filter(([k,q])=>q.missing||q.gaps||q.invalid),reference=p.referenceConfirmed==='已由指导者确认本次示范',fmg=c.mechanicalKind==='fmg';
const title=s.source==='bench'?'台架采集':p.profileNick||p.subject||'本次训练者';
const completion=monitoring.mode(s)!=='dynamic'?'本场按肌肉状态事件监测：观察相对静息活动、保持阶段、肌电频谱与机械响应。没有动态重复计数不代表监测失败；活动区间需要静息参考，保持时长由真实阶段标记确定。':reps.length?'系统按IMU规则划分出 '+reps.length+' 次完整重复，平均向心 '+fmt(avg(finite(reps.map(r=>r.concentric_s))),2)+' 秒、平均离心 '+fmt(avg(finite(reps.map(r=>r.eccentric_s))),2)+' 秒。'+(periodCV!==null?'本场周期变异系数为 '+fmt(periodCV)+'%，它描述动作间的离散程度；当前没有经过验证的好坏分界。':'完整周期还不足以计算可靠的节律变异。'):'当前未形成动态重复计数。若本场是等长保持或手部任务，这不代表未完成训练；若是肘屈伸，应先核对主轴方向、阈值和录像。';
const posture=quality.length?'有 '+quality.length+' 段幅度或用时偏离本人前三次参考。'+(reference?'档案注明示范已由指导者确认，建议优先回看这些片段。':'本场示范尚未确认，因此这些提示只能说明“与开头不同”，不能直接判为错误动作。'):'当前未记录参考偏离事件。没有事件可能与任务、参考、阈值或数据量有关，不能自动给出动作标准通过结论。';
const rpeStory=lastRpe?'本人RPE从 '+firstRpe.rpe+' 记录到 '+lastRpe.rpe+'，变化 '+(rpeDelta>=0?'+':'')+rpeDelta+' 分；末次评分在设备 '+fmt(lastRpe.t_ms/1000)+' 秒。'+(lastRpe.rpe>=17?'本人末次报告较高用力感，应按既定停止条件与指导者复核，不以“系统未报警”作为继续训练依据。':'该分数表示本人的用力感受，需要和本人同条件历史比较，不能视为生理疲劳的金标准。'):'本场没有本人RPE，无法判断训练者的主观感受是否随信号变化。下次应按采集协议在组末或指定时点填写。';
const mechanical=!v.counts.flex?'本场没有柔性通道，围度/局部形变、机械滞后和恢复过程均不能评价。':fmg?'第三路是FMG压力电压，仅用于验证同步机械信号处理。它不能代替柔性形变或整圈肌肉围度。':!monitoring.calibratedFlex(c)?'本场柔性信号仍为原始单位。响应可以回看，但需要参考尺及加载/卸载标定后才能解释为毫米变化。':'柔性已配置标定参数，可查看逐次幅度、上升时间和肌电包络峰滞后。其正确性仍依赖佩戴几何与标定；恢复过程尚需独立标注的休息段分析。';
const segmentationNote=emgReps.length>=6?'前后比较优先使用有完整肌电特征的重复动作，取前1/3和后1/3。':'完整动作特征不足时，前后比较使用有效滑动窗的前1/3和后1/3。';
const actions=[{label:'先确认参考与佩戴',why:reference?'本次档案已注明示范确认，后续应保持机位、负荷和佩戴方式一致。':'初始动作尚未被确认，直接比较可能把个人习惯或机位变化当成动作退化。',do:'请指导者核对示范，并在相同负荷下建立静息与肌电参考。'}, {label:quality.length?'复核参考偏离片段':'补充可核对的动作证据',why:quality.length?'优先从 '+fmt(quality[0].t0/1000)+'–'+fmt(quality[0].t1/1000)+' 秒开始回看；偏离本身不是动作错误标签。':'同场录像或人工逐次复核可帮助检查动作表现，具体覆盖次数见本报告首页。',do:'按设备时间回到平台的片段回看，结合录像标注向心、离心和完整动作。'}, {label:lastRpe&&lastRpe.rpe>=17?'核对本人较高用力感':'保留同条件重复记录',why:lastRpe&&lastRpe.rpe>=17?'末次本人RPE为 '+lastRpe.rpe+'；需同时考虑负荷、姿态和原始信号。':'单场只能描述这一次表现，不能代表长期进步或稳定的个人疲劳模型。',do:lastRpe&&lastRpe.rpe>=17?'按已批准的训练/终止协议与指导者复核，不由本报告自动决定加重或继续。':'按同任务、同负荷、同侧别记录下一场，保留本人RPE和完整JSON。'}];
const iq=insights.quality(s),ia=insights.rpeAssociation(s),activation=(s.events||[]).filter(e=>e.kind==='activation'),reviewed=(s.events||[]).filter(e=>e.reviews?.length);const extra='<div class="story"><h3>处理依据与本场复核</h3><p>本场有效窗覆盖 '+fmt(iq.covered_pct)+'%，按窗口时间并集合计，避免重复累计重叠窗口。分析版本：'+esc(s.analysis_version||'旧版/未记录')+'。</p><p>相对静息活动区间 '+activation.length+' 段，合并持续 '+fmt(insights.union(activation.map(e=>[e.t0,e.t1]))/1000)+' 秒；未建立静息参考时不生成活动标签。活动不是肌力或MVC百分比。</p><p>本人RPE配对 '+ia.n+' 个：RMS相关 r='+fmt(ia.rms_r,2)+'，MDF相关 r='+fmt(ia.mdf_r,2)+'。每条评分匹配此前最多5秒且不与前一评分重叠的有效窗；单场相关不能证明因果。</p><p>已人工复核 '+reviewed.length+' 个事件。'+esc(p.notes||'未填写场次备注/终止原因。')+'</p><p>佩戴/电极配置编号：'+esc(p.setupId||'未填写')+'；现场人工确认 '+Object.values(p.preflight||{}).filter(Boolean).length+'/4 项。确认只代表使用者声明，仍需保留标定和现场证据。</p><p>0.9版本的疲劳相关规则要求连续3个有效窗满足RMS升高且MDF降低，包含2秒分析窗和连续确认延迟。缺口或削顶后重置确认。旧版导入记录保留原提示，不自动声称使用新算法。</p></div>';
const original=base.html(s),appendixStart=original.indexOf('<h2>1 数据质量'),appendix=appendixStart>=0?original.slice(appendixStart,original.lastIndexOf('</html>')):'';
return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+esc(title)+' · 个人训练分析报告</title><style>'+reportStyles+'</style></head><body>'+traineeFeedback(s,duration,related)+'<details class="session-evidence"><summary>展开分段曲线、设备质量与原始证据</summary><section class="section"><h2>01 · 这次动作完成得怎么样</h2><div class="story"><h3>完成与节律</h3><p>'+esc(completion)+'</p><p>'+esc(changeText(tempo,'s'))+'</p><p>'+esc(posture)+'</p></div><div class="story"><h3>幅度变化怎样理解</h3><p>'+esc(changeText(rom,'°'))+'</p><p>幅度来自当前IMU主轴的相对转动，并非经过标定的解剖关节角。前后变化也可能来自传感器滑移或身体姿态改变，需和同场录像一起解释。</p></div></section><section class="section" id="evidence"><h2>02 · 肌电变化与本人感受是否一致</h2><div class="grid"><article class="story"><h3>激活幅度观察</h3><p>'+esc(changeText(rms,'μV'))+'</p><p>RMS反映表面电活动幅度；它会受负荷、招募方式和电极接触影响，不能换算成绝对肌力，也不等同“练得更好”。</p></article><article class="story"><h3>频率观察</h3><p>'+esc(changeText(mdf,'Hz'))+'</p><p>MDF降低可以是疲劳相关线索，但动态收缩中的长度、角度和负荷变化也会影响频谱。需要比较相同阶段，不能只凭频率下降下结论。</p></article></div>'+line(w,'rms','肌电激活幅度进程 · RMS / μV','#157b76',fat)+line(w,'mdf','肌电频率进程 · MDF / Hz','#2867a5',fat)+'<p class="caption">淡黄色区间为现有规则的肌电联合变化提示。'+esc(segmentationNote)+'前后段比较仅作描述；重叠窗并非独立样本，未控制负荷和角度时不能归因为疲劳。</p><div class="story"><h3>本人感受提供了什么补充</h3><p>'+esc(rpeStory)+'</p></div>'+line(rpe.map(r=>({t1:r.t_ms,value:r.rpe})),'value','本人用力感记录 · Borg RPE 6–20','#9d601b')+'</section><section class="section"><h2>03 · 哪些时刻值得回看</h2>'+timeline(ev,end,start)+'<div class="story"><p>'+(quality.length?'本场记录了 '+quality.length+' 个参考偏离区间，优先核对后段是否与开头示范不同。':'本场未记录参考偏离区间，仍需人工核对任务与参考是否适用。')+' '+(fat.length?'另有 '+fat.length+' 个肌电联合变化提示区间，不能把它们当成独立的疲劳发作。':'疲劳提示缺失不代表没有疲劳。')+'</p><p>回到平台“片段回看”，按设备秒数定位原始曲线，再载入同场录像核对；建议先查看'+(quality[0]?' '+fmt(quality[0].t0/1000)+'–'+fmt(quality[0].t1/1000)+' 秒的参考偏离。':'已人工标注或本人RPE明显变化的时段。')+'</p></div></section><section class="section"><h2>04 · 数据能支持哪些结论</h2><div class="story"><h3>机械信号与恢复</h3><p>'+esc(mechanical)+'</p><h3>采集质量</h3><p>'+esc('本场收到 '+activeStreams.join('、')+' 通道。'+(missing.length?'缺少 '+missing.join('、')+'，相应结论保持待采集。':'三路均有输入，但仍需确认时间与单位。')+(streamIssues.length?'发现缺号、时间缺口或无效采样，应优先排查这些问题。':'记录内未检测到上述连续性问题；这不能替代真实无线链路和标定验收。'))+'</p><p>单场观察不能证明长期进步、跨人疲劳准确率或多模态融合收益。建议保存同条件重复场次后再比较。</p></div></section><section class="section"><h2>05 · 下一步建议</h2>'+actions.map((a,i)=>'<article class="action"><strong>'+String(i+1).padStart(2,'0')+' · '+esc(a.label)+'</strong><p>依据：'+esc(a.why)+'</p><p>怎么做：'+esc(a.do)+'</p></article>').join('')+'<p class="muted">本报告不提供自动加重、继续力竭或康复处方。出现不适时按既定安全协议停止并由指导者复核。</p></section><section class="section"><h2>06 · 证据与详细数据</h2>'+extra+'<p>阅读结论时不必逐行查看全部采样。需要复算或答辩时，再展开附录核对原曲线、各次动作、本人评分和指标定义。</p><details><summary>展开原始曲线、通道质量、逐次特征与全部事件</summary>'+appendix+'</details><details><summary>报告是怎样生成的，参考了哪些开源项目</summary><p>采用按人、按场次组织记录的结构，参考wger；采用可独立打开的HTML与质量检查，参考MNE Report；用共享时间轴标注提示，参考Grafana与NeuroKit2。当前未集成这些项目的训练平台或复制其代码。</p><p><a href="https://github.com/wger-project/wger">wger</a> · <a href="https://mne.tools/stable/auto_tutorials/intro/70_report.html">MNE Report</a> · <a href="https://grafana.com/docs/grafana/latest/visualizations/dashboards/build-dashboards/annotate-visualizations/">Grafana annotations</a> · <a href="https://neuropsychology.github.io/NeuroKit/functions/events.html">NeuroKit2 events</a></p><p>字段缺失不生成结论，RPE由本人输入，描述性变化不自动变成疲劳诊断。本节建议来自条件规则。报告中的「AI 训练解读」只在用户选择生成并通过证据校验后加入。</p></details></section></details><p class="footer">SMARTMUSCLE · 会话 '+esc(s.id)+' · 来源 '+esc(p.dataset||s.source)+'</p></body></html>';
}
function benchHtml(s) {
  const raw = s.raw || {}, e = s.benchEvidence || {}, stats = s.stats || {};
  const names = {emg:'CH1 / EMG 输入',imu:'IMU',flex:'CH4 原始 ADC'};
  const channels = Object.entries(names).map(([key,name]) => {
    const samples = raw[key] || [], points = samples.length, q = stats[key] || {};
    const first = samples[0]?.t_ms, last = samples.at(-1)?.t_ms;
    const rate = points > 1 && last > first ? (points-1)*1000/(last-first) : null;
    const completeness = points && Number.isSafeInteger(q.missing) && q.missing >= 0 ? points/(points+q.missing)*100 : null;
    return {key,name,points,first,last,rate,completeness,q};
  });
  const present = channels.filter(c=>c.points);
  const duration = present.length ? (Math.max(...present.map(c=>c.last))-Math.min(...present.map(c=>c.first)))/1000 : null;
  const rows = channels.map(c => {
    const fromConfig = s.config?.[c.key+'Fs'];
    const values = [c.name,c.points,Number.isFinite(fromConfig)?fmt(fromConfig,0):'未记录',Number.isFinite(c.rate)?fmt(c.rate,2):'—',
      Number.isFinite(c.completeness)?fmt(c.completeness,2)+'%':'—',c.q.missing??'未统计',c.q.gaps??'未统计',c.q.invalid??'未统计'];
    return '<tr>'+values.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>';
  }).join('');
  const evidence = [['原始日志',e.log],['日志 SHA-256',e.logSha256],['固件 all 包 SHA-256',e.firmwareAllSha256],
    ['非九轴包数',e.nonNineAxisBlocks],['未携带磁场的 IMU 样本',stats.imu?.magMissing],['会话 ID',s.id]]
    .map(([k,v])=>'<tr><th>'+esc(k)+'</th><td>'+esc(v??'未记录')+'</td></tr>').join('');
  const trouble = present.filter(c=>c.q.gaps>0 || c.q.missing>0 || c.q.invalid>0);
  const continuity = trouble.length ? '优先检查 '+trouble.map(c=>c.name).join('、')+'。在原始日志中对照缺口前后的序号、板端时间与 CRC，再重做同条件台架回放。' :
    present.length && present.every(c=>[c.q.gaps,c.q.missing,c.q.invalid].every(n=>n===0)) ?
      '已收通道的缺号、间断和非法值计数均为零。进一步验证链路时，可延长记录并将计数与原始串口日志、板端丢块计数对照。' :
      '可补充连续台架记录及原始串口日志，核对各通道序号、CRC 和板端丢块计数。';
  const sampling='<div class="detail-table"><table><tr><th>通道</th><th>实收点数</th><th>配置 Hz</th><th>推算 Hz</th><th>序号实收率</th><th>缺号点数</th><th>采样间断次数</th><th>非法样本</th></tr>'+rows+'</table></div>'+
    '<p>推算频率按相邻采样间隔数除以首末板端时间跨度计算。序号实收率为实收点数除以实收与缺号点数之和，仅覆盖首末有效样本之间。序号跳变和异常时间间隔均可触发间断计数。</p>';
  const plots='<p>横轴使用板端时间，完整原始点保存在会话 JSON 中。</p>'+
    line(raw.emg||[],'value','CH1 原始输入（配置换算 μV）','#147c70')+line(raw.imu||[],'rate','IMU 主轴角速度（°/s）','#356c9b')+line(raw.flex||[],'value','CH4 原始 ADC 码','#9d6c2e');
  const project=reportDetail.benchProject(s,{sampling,plots,continuity,provenance:'<div class="detail-table"><table>'+evidence+'</table></div>'});
  return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SmartMuscle 台架链路验证报告</title><style>'+reportStyles+'</style></head><body>'+
    reportHeader('WS63 · SMB1','台架链路验证报告',['台架实采','非人体实验'],duration)+benchFeedback(s,channels)+project+
    '<footer>SmartMuscle · 台架链路验证</footer></body></html>';
}
function monitoringHtml(s,related){if(s.source==='bench'||s.benchEvidence)return benchHtml(s);let h=html(s,related);const m=monitoring.summary(s),d=s.device_profile||{};
 const q=root.SmartQuality?root.SmartQuality.score(s):null,qt=root.SmartQuality?root.SmartQuality.temporal(s):null,ql=root.SmartQuality?root.SmartQuality.ticker(s):null;
 // 0.15：扩展特征库（MFTR/谱熵/样本熵/波峰因数/谱质心），按完整重复计算并汇总
 if(root.SmartFeatureBank&&Array.isArray(s.reps)&&s.reps.length){
  const fb=s.reps.filter(r=>r.emg&&r.emg_features&&typeof r.emg_features==='object').map(r=>r.emg_features);
  if(fb.length){
   const avg=k=>{const v=fb.map(x=>x[k]).filter(Number.isFinite);return v.length?v.reduce((a,b)=>a+b,0)/v.length:null};
   const ext='<section class="section"><h2>扩展特征库（按完整重复汇总）</h2><p>以下指标与实时六项特征同源，按每次完整重复重新计算后取平均；MFTR 与谱熵常用于疲劳相关分析，但同样不能单独作为疲劳等级。</p><table><tr><th>特征</th><th>均值</th><th>读法</th></tr>'
    +[['谱质心 Hz',avg('centroid'),'功率分布的重心位置'],['谱带宽 Hz',avg('bandwidth'),'功率分散程度'],['95% 边缘频率 Hz',avg('edge95'),'95% 功率上界'],['MFTR',avg('mftr'),'中值/均值频率比，疲劳时倾向下降'],['谱熵',avg('entropy'),'越接近 1 越无序'],['样本熵',avg('sampen'),'非线性复杂度，点数足够才算'],['波峰因数',avg('crest'),'>4 提示尖峰伪迹'],['波形长度速率',avg('wl_rate'),'单位时间波形长度']]
      .map(([n,v,note])=>'<tr><td>'+esc(n)+'</td><td>'+fmt(v,3)+'</td><td>'+esc(note)+'</td></tr>').join('')
    +'</table><p class="caption">缺失值显示“待采集”，不插值、不用零填充。</p></section>';
   h=h.replace('<h2>2 原始曲线与指标进程</h2>',ext+'<h2>2 原始曲线与指标进程</h2>');
  }
 }
 if(q){
  const tone=v=>v===null||v===undefined?'var(--muted)':v>=80?'var(--ice)':v>=60?'var(--warn)':'var(--alert)';
  const scoreBlock='<section class="section"><h2>本场质量与时间特征</h2>'
   +'<div class="cards">'+q.items.map(i=>'<div class="card"><span>'+esc(i.name)+'</span><strong style="color:'+tone(i.value)+'">'+(i.value===null?'不适用':i.value)+'</strong><span>'+esc(i.raw)+'</span></div>').join('')+'</div>'
   +'<p>可用分项平均（仅供参考）：<strong>'+esc(q.composite===null?'待采集':String(q.composite))+'</strong>。'+esc(q.verdict)+'</p>'
   +'<p>'+esc(q.readiness.ok?'前提条件已满足：有肌电、静息与同负荷参考，无中断或削顶。':'前提条件不足：'+q.readiness.issues.join('；')+'。')+'</p>'
   +'<div class="grid">'+q.items.map(i=>'<article class="story"><h3>'+esc(i.name)+'</h3><p>'+esc(i.note)+'</p></article>').join('')+'</div>'
   +'<h3>提醒分级</h3>'+(ql&&ql.rows.length?'<table><tr><th>级别</th><th>类别</th><th>设备时间</th><th>说明</th><th>人工复核</th></tr>'+ql.rows.slice(0,60).map(r=>'<tr><td>'+({severe:'严重',warn:'需复核',info:'信息'})[r.level]+'</td><td>'+esc(r.label)+'</td><td>'+fmt(r.t0/1000)+'–'+fmt(r.t1/1000)+' s</td><td>'+esc(r.detail)+'</td><td>'+esc(r.reviewed||'未复核')+'</td></tr>').join('')+'</table><p class="caption">严重=采样中断；需复核=动作参考偏离或肌电联合变化；信息=活动区间与人工标注。条数不等于疲劳次数或动作错误次数。</p>':'<p>本场没有可列出的提醒。没有提醒不等于没有疲劳或动作问题。</p>')
   +(qt&&qt.ok?'<h3>前后段对比</h3><p>'+esc(qt.statements.join('；')||'前后段指标没有明显差别')+'。</p>':'')
   +'</section>';
  h=h.replace('<h2>2 原始曲线与指标进程</h2>',scoreBlock+'<h2>2 原始曲线与指标进程</h2>');
 }
 const phaseRows=monitoring.phaseMeasurements(s).map(e=>'<tr><td>'+esc(e.phase||e.detail)+'</td><td>'+fmt(e.t0/1000)+'–'+fmt(e.t1/1000)+' s</td><td>'+fmt((e.t1-e.t0)/1000)+' s</td><td>'+e.count+'</td><td>'+fmt(e.rms)+'</td><td>'+fmt(e.mdf)+'</td></tr>').join('');const recoveryRows=m.recovery.rows.map(r=>'<tr><td>'+fmt(r.start/1000)+' s</td><td>'+fmt(r.band_mm,3)+' mm</td><td>'+(r.return_s==null?'未确认':fmt(r.return_s)+' s')+'</td><td>'+esc(r.reason)+'</td></tr>').join('');
 const wire=s.protocol?.boardCapture;
 const linkSummary=wire ? '<p>本场 SMB1 输入 · '+esc(wire.transport||'未记录链路')+' · 解码并送入分析 '+esc(wire.blocks)+' 包 · 六轴降级 '+esc(wire.nonNineAxis)+' 包 · 解析或配置异常 '+esc(wire.errors)+' 包。</p>' : '';
 const block='<section class="section"><h2>监测任务、设备与恢复观察</h2>'+linkSummary+' <p>本场任务类型：'+esc(({dynamic:'动态抗阻',isometric:'等长保持',grip:'低负荷握力',observation:'静息/恢复观察'})[m.mode])+'；场景：'+esc(s.protocol?.scenario||'来源未提供')+'。</p><p>设备编号：'+esc(d.deviceId||'未绑定')+'；固件：'+esc(d.firmwareVersion||'未提供')+'；标定：'+esc(d.calibrationId||'未提供')+'；佩戴位置：'+esc(d.devicePlacement||'未提供')+'。</p><p>记录内'+m.streams.length+'路信号的共同时间范围为 '+fmt(m.overlap_s)+' 秒。此交集不证明物理同步；需结合板端时钟与现场检查。</p>'+(phaseRows?'<table><tr><th>阶段</th><th>设备起止</th><th>持续</th><th>有效窗</th><th>RMS 中位数 μV</th><th>MDF 中位数 Hz</th></tr>'+phaseRows+'</table><p>每个阶段仅汇总完整落在其起止时间内的有效肌电窗。跨越阶段边界的窗口保留在全场 CSV 中。</p>':'<p>本场未标记静息、保持、休息与恢复阶段，不能自动生成这些阶段的真值。</p>')+'<h3>机械读数返回基线带</h3><p>'+esc(m.recovery.reason)+'</p>'+(recoveryRows?'<table><tr><th>恢复起点</th><th>基线带</th><th>返回时间</th><th>说明</th></tr>'+recoveryRows+'</table>':'')+'</section>';
 h=h.replace('<section class="section" id="evidence">',block+'<section class="section" id="evidence">');if(m.mode!=='dynamic')h=h.replace(/<span>IMU规则识别<\/span><strong>\d+ 次<\/strong><span>仍需录像真值核对<\/span>/,'<span>相对静息活动区间</span><strong>'+(s.restBaseline?m.activity_intervals.length+' 段':'待静息标定')+'</strong><span>需静息参考与人工核对</span>');return h;}
root.SmartReport={html:monitoringHtml,summary:base.summary};if(typeof module!=='undefined')module.exports=root.SmartReport;
})(typeof globalThis!=='undefined'?globalThis:window);
