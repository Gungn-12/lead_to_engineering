'use strict';

const scopeChannels = [
  {key:'emg', name:'肌电', tag:'EMG', field:'value', unit:'μV', color:'#83f064'},
  {key:'imu', name:'运动', tag:'IMU', field:'rate', unit:'°/s', color:'#86dcca'},
  {key:'flex', name:'机械', tag:'CH4', field:'value', unit:'ADC', color:'#f9cf7b'}
];
let benchPreview = null;
let previewError = false;
let scopeSpan = 2000;

function makeScope(host) {
  host.innerHTML = '<div class="scope-header"><div><small>SIGNAL MONITOR</small><h2>同步信号</h2></div><label>时间窗<select aria-label="波形显示时间窗"><option value="2000">2 秒</option><option value="4000">4 秒</option></select></label></div><div class="trace-list"></div><div class="scope-footer"><span class="scope-source"></span><span>各通道独立纵轴</span></div>';
  host.querySelector('select').onchange = event => {
    scopeSpan = Number(event.target.value);
    document.querySelectorAll('.scope-panel select').forEach(node => node.value = String(scopeSpan));
    updateScopes();
  };
  for (const channel of scopeChannels) {
    const row = document.createElement('div');
    row.className = 'scope-channel';
    row.style.setProperty('--signal', channel.color);
    const label = document.createElement('div');
    label.className = 'scope-label';
    label.append(textNode('b', channel.tag), textNode('span', channel.name));
    const canvas = document.createElement('canvas');
    canvas.setAttribute('aria-label', channel.name + '信号随板端时间的波形');
    row.append(label, canvas, textNode('output', '—'));
    host.querySelector('.trace-list').append(row);
  }
}

function drawScopeTrace(row, channel, source, end) {
  const data = source ? source.range(channel.key, end - scopeSpan, end) : [];
  const canvas = row.querySelector('canvas');
  const width = Math.max(1, Math.round(canvas.clientWidth));
  const height = 53;
  const scale = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) {
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(scale, 0, 0, scale, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const unit = channel.key === 'flex' ? (source?.config.flexUnit || 'adc').replace(/^adc$/i,'ADC') : channel.unit;
  const output = row.querySelector('output');
  const last = data.at(-1)?.[channel.field];
  output.textContent = Number.isFinite(last) ? last.toLocaleString('zh-CN', {maximumFractionDigits:unit === 'ADC' ? 0 : 1}) + ' ' + unit : '—';
  if (!data.length) return;
  let min = Infinity, max = -Infinity;
  for (const sample of data) {
    const v = sample[channel.field];
    if (Number.isFinite(v)) { min = Math.min(min, v); max = Math.max(max, v); }
  }
  ctx.strokeStyle = channel.color;
  ctx.lineWidth = 1.25;
  ctx.beginPath();
  let previous;
  for (const sample of data) {
    const value = sample[channel.field];
    if (!Number.isFinite(value)) { previous = undefined; continue; }
    const x = width * (sample.t_ms - end + scopeSpan) / scopeSpan;
    const y = max === min ? height / 2 : 5 + (height - 10) * (max - value) / (max - min);
    if (previous && previous.segment === sample.segment) ctx.lineTo(x, y);
    else ctx.moveTo(x, y);
    previous = sample;
  }
  ctx.stroke();
}

function updateScopes() {
  const deviceLabel = transportName === '未连接' ? '设备未连接' : transportName;
  if ($('navDevice').textContent !== deviceLabel) $('navDevice').textContent = deviceLabel;
  $('navDevice').classList.toggle('connected', transportName !== '未连接');
  updateHomeTrend();
  for (const panel of document.querySelectorAll('.scope-panel')) {
    if (!panel.offsetWidth) continue;
    const preview = panel.id === 'homeScope' && session.cursor === null && transportName === '未连接' && !recording;
    const source = preview ? benchPreview : session;
    const end = source?.cursor;
    const caption = preview ? (benchPreview ? '台架样例 · 静态预览' : previewError ? '台架样例未载入' : '正在载入台架样例') :
      end == null ? '等待本场采样' : recording ? '本场实收 · 板端时间' : datasetLabel(session.source);
    panel.querySelector('.scope-source').textContent = caption;
    panel.querySelectorAll('.scope-channel').forEach((row, i) => drawScopeTrace(row, scopeChannels[i], end == null ? null : source, end));
  }
}

let homeSpan = 12000;
let lastTrendKey = '';
for (const button of document.querySelectorAll('.range-options button')) {
  button.onclick = () => {
    homeSpan = Number(button.dataset.span);
    for (const other of button.parentElement.children) other.setAttribute('aria-pressed', String(other === button));
    updateHomeTrend();
  };
}

function updateHomeTrend() {
  const canvas = $('trendSurface');
  if (!canvas.clientWidth) return;
  const demo = session.cursor === null && !recording && transportName === '未连接';
  const source = demo ? benchPreview : session;
  const end = source?.cursor;
  const width = canvas.clientWidth, height = canvas.clientHeight;
  const dpr = window.devicePixelRatio || 1;
  const current = source?.currentWindow(recording && !demo);
  const stamp = [source?.id, end, current?.t1, demo, previewError, homeSpan, width, height, dpr, transportName, recording].join('|');
  if (lastTrendKey === stamp) return;
  lastTrendKey = stamp;
  $('homeScopeSource').textContent = demo ? (previewError ? '样例未载入' : '台架样例 · 预览') :
    recording ? '本场实采' : end == null ? '等待采集' : datasetLabel(session.source);
  $('scopeLevel').textContent = Number.isFinite(current?.rms) ? current.rms.toLocaleString('zh-CN',{maximumFractionDigits:1}) : '—';
  canvas.width = Math.round(width*dpr);
  canvas.height = Math.round(height*dpr);
  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);
  ctx.strokeStyle = '#ffffff30';
  ctx.setLineDash([2,4]);
  for (let i=0; i<3; i++) {
    const y = 12 + i*(height-22)/2;
    ctx.beginPath(); ctx.moveTo(0,y); ctx.lineTo(width,y); ctx.stroke();
  }
  ctx.setLineDash([]);
  const first = source?.raw.emg[0]?.t_ms ?? end;
  const start = Math.max(first ?? 0, (end ?? 0)-homeSpan);
  const time = t => end == null ? '—' : ((t-first)/1000).toFixed(1)+' s';
  $('trendLeft').textContent = time(start);
  $('trendMid').textContent = time((start+end)/2);
  $('trendRight').textContent = time(end);
  if (end == null) return;
  const points=[];
  for(let i=source.windows.length-1;i>=0;i--) {
    const w=source.windows[i];
    if(w.t1<start)break;
    if(Number.isFinite(w.rms))points.push(w);
  }
  points.reverse();
  if (!points.length) return;
  const levels=points.map(w=>w.rms);
  const low=Math.min(...levels), high=Math.max(...levels);
  const pad=Math.max((high-low)*0.18,high*.015,0.01);
  const gutter = 39;
  const x = w => gutter+(width-gutter-5)*(w.t1-start)/Math.max(1,end-start);
  const y = w => height-7-(height-16)*(w.rms-low+pad)/(high-low+2*pad);
  ctx.font = '10px system-ui'; ctx.fillStyle = '#b5ceba';
  ctx.fillText(Math.round(high).toLocaleString('zh-CN'), 0, y({rms:high})+3);
  if (high !== low) ctx.fillText(Math.round(low).toLocaleString('zh-CN'), 0, y({rms:low})+3);
  const shade = ctx.createLinearGradient(0,0,0,height);
  shade.addColorStop(0,'#80ee5566'); shade.addColorStop(1,'#74ec4b05');
  let group=[];
  function drawGroup() {
    if(!group.length)return;
    ctx.beginPath();
    group.forEach((w,i)=>i?ctx.lineTo(x(w),y(w)):ctx.moveTo(x(w),y(w)));
    ctx.strokeStyle='#89f462';ctx.lineWidth=2;ctx.lineJoin='round';ctx.stroke();
    ctx.lineTo(x(group.at(-1)),height);ctx.lineTo(x(group[0]),height);ctx.closePath();
    ctx.fillStyle=shade;ctx.fill();
    group=[];
  }
  for(const w of points) {
    if(group.length && w.t1-group.at(-1).t1>1100) drawGroup();
    group.push(w);
  }
  drawGroup();
  const last=points.at(-1);
  ctx.fillStyle='#abff81';ctx.beginPath();ctx.arc(x(last),y(last),3.4,0,Math.PI*2);ctx.fill();
}

async function loadScopePreview() {
  try {
    const response = await fetch('data/ws63-bench-12s.txt');
    if (!response.ok) throw Error();
    const preview = new Muscle.Session({...Muscle.DEFAULT, motionEnabled:false, fatigueEnabled:false}, 'bench');
    for (const line of (await response.text()).trim().split(/\r?\n/)) {
      const block = SmartMuscleProtocol.decodeLine(line);
      if (!block) throw Error();
      Muscle.packet(block.packets, preview);
    }
    benchPreview = preview;
  } catch { previewError = true; }
  updateScopes();
}

function renderHero() {
  const active = session.cursor !== null;
  const connected = transportName !== '未连接';
  const replaying = session.source === 'bench' && Boolean(streamTimer);
  const starts = scopeChannels.map(c => session.raw[c.key][0]?.t_ms).filter(Number.isFinite);
  $('consoleState').textContent = recording ? '采集中' : replaying ? '台架回放中' : active ? '本场记录已就绪' : connected ? '链路已连接' : '设备待连接';
  $('consoleTitle').textContent = recording || replaying ? '正在同步监测' : active ? '复核本场记录' : '连接采集板\n开始本次训练';
  $('consoleDescription').textContent = active ? datasetLabel(session.source) + ' · ' + (session.protocol.exercise || '本场任务') : '连接 WS63，同步记录肌电、运动与机械输入。';
  $('consolePrimary').textContent = recording || replaying ? '查看实时信号' : active ? '查看本场分析' : connected ? '进入同步监测' : '连接采集板';
  $('consoleReplay').hidden = active || connected || recording;
  $('consoleSamples').textContent = scopeChannels.reduce((n,c) => n + session.stats[c.key].accepted, 0).toLocaleString();
  $('consoleDuration').textContent = starts.length ? ((session.cursor - Math.min(...starts))/1000).toFixed(1) : '0.0';
  $('consoleWindows').textContent = session.windows.length.toLocaleString();
  $('consoleChannels').textContent = String(starts.length);
}

$('consolePrimary').onclick = () => page(recording || streamTimer ? 'live' : session.cursor !== null ? 'analysis' : transportName === '未连接' ? 'device' : 'live');
$('consoleReplay').onclick = () => startBenchReplay();
for (const panel of document.querySelectorAll('.scope-panel')) makeScope(panel);
$('modeSelect').onchange = () => SmartMode.set($('modeSelect').value);
const heroBase = renderHome;
renderHome = function () { heroBase(); renderHero(); };
loadScopePreview();
window.setInterval(updateScopes, 350);
renderHero();
