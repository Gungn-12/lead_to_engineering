'use strict';
/* 运动质量面板：分项评分 + 分级提醒 + 时间特征。
   评分只描述本场记录，不构成动作标准或疲劳诊断。 */
let qualityCache = { stamp: '', score: null, ticker: null, temporal: null };
let tickerFilter = 'all';

function qualityStamp(s) {
  return [s.id, (s.windows || []).length, (s.events || []).length, (s.reps || []).length, Boolean(s.baseline), Boolean(s.restBaseline)].join(':');
}
function qualityData() {
  const stamp = qualityStamp(session);
  if (qualityCache.stamp !== stamp) {
    const snap = session.snapshot();
    qualityCache = { stamp, score: SmartQuality.score(snap), ticker: SmartQuality.ticker(snap), temporal: SmartQuality.temporal(snap) };
  }
  return qualityCache;
}

function levelBadge(level) {
  const span = document.createElement('span');
  span.className = 'severity ' + level;
  span.textContent = ({ severe: '严重', warn: '需复核', info: '信息' })[level] || level;
  return span;
}
function scoreTone(value) {
  if (value === null || value === undefined) return 'is-missing';
  if (value >= 80) return 'is-good';
  if (value >= 60) return 'is-mid';
  return 'is-low';
}

function renderQualityPanel() {
  const host = $('qualityScore');
  if (!host) return;
  const q = qualityData(), s = q.score;
  host.replaceChildren();
  const head = document.createElement('article');
  head.className = 'quality-hero ' + scoreTone(s.composite);
  head.append(textNode('small', '本场质量（三个分项的平均，仅供本场复核）'));
  head.append(textNode('strong', s.composite === null ? '待采集' : String(s.composite)));
  head.append(textNode('p', s.verdict));
  host.append(head);
  for (const item of s.items) {
    const card = document.createElement('article');
    card.className = 'quality-item ' + scoreTone(item.value);
    card.append(textNode('small', item.name));
    card.append(textNode('strong', item.value === null ? '不适用' : String(item.value)));
    card.append(textNode('span', item.raw));
    card.append(textNode('p', item.note));
    host.append(card);
  }
  const note = $('qualityReadiness');
  if (note) {
    note.textContent = s.readiness.ok ? '前提条件已满足：有肌电、有静息与同负荷参考、无中断/削顶。' : '条件不足，分数只能作为占位：' + s.readiness.issues.join('；') + '。';
    note.className = 'quiet' + (s.readiness.ok ? '' : ' warn');
  }
}

function renderTicker() {
  const host = $('alertTicker');
  if (!host) return;
  const { rows, counts } = qualityData().ticker;
  const summary = $('alertSummary');
  if (summary) summary.textContent = counts.severe + ' 条严重 · ' + counts.warn + ' 条需复核 · ' + counts.info + ' 条信息；点击“定位”回到原始曲线。';
  if ($('alertCount')) $('alertCount').textContent = counts.severe + counts.warn || '';
  host.replaceChildren();
  const shown = rows.filter(r => tickerFilter === 'all' || r.level === tickerFilter).slice(0, 80);
  if (!shown.length) { host.append(textNode('p', '当前筛选下没有提醒。没有提醒不等于没有疲劳或动作问题。')); return; }
  for (const r of shown) {
    const row = document.createElement('article');
    row.className = 'ticker-row level-' + r.level;
    const head = document.createElement('div');
    head.className = 'ticker-head';
    head.append(levelBadge(r.level));
    head.append(textNode('strong', shortTime(r.t0) + '–' + shortTime(r.t1) + ' · ' + r.label));
    head.append(textNode('small', r.reviewed ? '已复核：' + r.reviewed : '未复核'));
    row.append(head);
    row.append(textNode('p', r.detail));
    if (r.why) row.append(textNode('small', '为什么列出：' + r.why));
    const bar = document.createElement('div');
    bar.className = 'controls';
    bar.append(actionButton('定位曲线与录像', () => jumpToEvent(session.events[r.index])));
    for (const verdict of ['确认', '误报', '不确定']) {
      bar.append(actionButton(verdict, () => {
        const e = session.events[r.index];
        e.reviews ??= [];
        e.reviews.push({ verdict, at: new Date().toISOString() });
        qualityCache.stamp = '';
        renderWorkspace(true);
        toast('已记录人工复核：' + verdict);
      }));
    }
    row.append(bar);
    host.append(row);
  }
  if (rows.length > shown.length) host.append(textNode('small', '共 ' + rows.length + ' 条，只显示前 80 条。'));
}

function renderTemporal() {
  const host = $('temporalStory');
  if (!host) return;
  const t = qualityData().temporal;
  host.replaceChildren();
  if (!t.ok) { host.append(textNode('p', t.reason)); return; }
  host.append(textNode('p', t.statements.length ? t.statements.join('；') + '。' : '前后段指标没有明显差别。'));
  if (t.concentration) host.append(textNode('p', '提醒在三个时间段分别出现 ' + t.hits.join(' / ') + ' 次。集中的位置只是线索，需要回到原始曲线和录像确认是否为同一原因。', 'warn'));
  const table = document.createElement('table');
  const head = table.insertRow();
  for (const h of ['指标', '前段', '后段', '相对变化']) head.append(textNode('th', h));
  for (const [name, m, unit] of [['肌电 RMS', t.rms, 'μV'], ['中值频率 MDF', t.mdf, 'Hz']]) {
    const tr = table.insertRow();
    tr.insertCell().textContent = name;
    if (!m) { for (let i = 0; i < 3; i += 1) tr.insertCell().textContent = '—'; continue; }
    tr.insertCell().textContent = format(m.first) + ' ' + unit;
    tr.insertCell().textContent = format(m.last) + ' ' + unit;
    tr.insertCell().textContent = m.change_pct === null ? '—' : (m.change_pct >= 0 ? '+' : '') + format(m.change_pct) + '%';
  }
  host.append(table);
  host.append(textNode('small', '按时间三等分统计有效窗；这是事后描述，不能当作训练中可用的实时预测。'));
}

function renderQualityAll() {
  renderQualityPanel();
  renderTicker();
  renderTemporal();
}

$('alertFilter').onchange = () => { tickerFilter = $('alertFilter').value; renderTicker(); };
$('qualityRefresh').onclick = () => { qualityCache.stamp = ''; renderQualityAll(); toast('已按当前记录重新计算'); };

const workspaceRender = renderWorkspace;
renderWorkspace = function (force = false) {
  workspaceRender(force);
  if (!$('analysis').classList.contains('hidden')) renderQualityAll();
};

/* 全部页面装饰与初始化完成后，统一进入工作台，避免页面标题停在中途加载的页面。 */
page('overview');
