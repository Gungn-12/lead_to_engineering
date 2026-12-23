'use strict';
/* 数据集与数据库页：把"自建数据集"做成可操作的一步——
   选条件 → 自动挑场次 → 存成一个命名数据集 → 导出清单/分析结果。 */
// Build dataset manifests from the same local sessions used by history and recovery.
const browserDatasets = (() => {
  const distinctSubjects = records => new Set(records.map(row => row.subject).filter(Boolean)).size;
  async function archive() {
    const db = recoveryDB || await browserArchiveReady;
    if (!db) throw Error('浏览器归档尚未打开');
    return db;
  }
  async function datasetRequest(action, mode = 'readonly') {
    const db = await archive();
    return new Promise((resolve, reject) => {
      const tx = db.transaction('datasets', mode);
      const req = action(tx.objectStore('datasets'));
      tx.oncomplete = () => resolve(req.result);
      tx.onabort = tx.onerror = () => reject(tx.error || Error('数据集读写中断'));
    });
  }
  async function index() {
    const db = await archive();
    // Read one record at a time so long recordings can be released between callbacks.
    return new Promise((resolve, reject) => {
      const rows = [];
      const request = db.transaction('sessions').objectStore('sessions').openCursor();
      request.onerror = () => reject(request.error);
      request.onsuccess = () => {
        const cursor = request.result;
        if (!cursor) { resolve(rows.sort((a, b) => b.saved_at - a.saved_at)); return; }
        const s = cursor.value, p = s.protocol || {};
        const channels = ['emg', 'imu', 'flex'];
        const points = channels.map(k => s.raw?.[k] || []);
        const active = points.filter(a => a.length);
        const duration = active.length ? (Math.max(...active.map(a => a.at(-1).t_ms)) - Math.min(...active.map(a => a[0].t_ms))) / 1000 : 0;
        const labels = (s.events || []).filter(e => ['rpe', 'manual', 'protocol_phase', 'termination'].includes(e.kind));
        rows.push({id: s.id, source: s.source, subject: p.subject || '', task: p.exercise || '', side: p.side || '',
          saved_at: s.saved_wall, duration_s: duration, emg_points: points[0].length, imu_points: points[1].length,
          flex_points: points[2].length, windows: s.windows?.length || 0, reps: s.reps?.length || 0, labels: labels.length, annotations: labels});
        cursor.continue();
      };
    });
  }
  async function view(limit) {
    const [rows, items] = await Promise.all([index(), datasetRequest(store => store.getAll())]);
    const stats = {subjects: distinctSubjects(rows), sessions: rows.length, datasets: items.length,
      duration_hours: (rows.reduce((n, r) => n + r.duration_s, 0) / 3600).toFixed(2),
      labeled_events: rows.reduce((n, r) => n + r.labels, 0)};
    return [stats, {total: rows.length, items: rows.slice(0, limit)}, {items}];
  }
  async function build({ name, description, filter }) {
    // Refresh at click time so captures finished in another tab are included.
    const rows = await index();
    const side = {left: '左', right: '右'}[filter.side];
    const records = rows.filter(row => (!filter.task || row.task === filter.task) &&
      (!side || row.side === side || row.side === filter.side) && row.duration_s >= filter.min_duration_s &&
      row.reps >= filter.min_reps && ['emg', 'imu', 'flex'].every(k => !filter['require_' + k] || row[k + '_points'] > 0));
    if (!records.length) throw Error('没有符合条件的场次，请调整筛选条件');
    const dataset = {schema: 'smartmuscle.dataset.v1', id: crypto.randomUUID(), name, description, filter,
      created_at: Date.now(), subjects: distinctSubjects(records), items: records.length, records};
    await datasetRequest(store => store.add(dataset), 'readwrite');
    return dataset;
  }
  return {view, build, manifest: id => datasetRequest(store => store.get(id)), remove: id => datasetRequest(store => store.delete(id), 'readwrite')};
})();

const SmartDB = (() => {
  if (SmartStorage.browserOnly) return browserDatasets;
  const api = p => new URL('api/db/' + p, location.href).toString();
  let token = null;
  const headers = async () => {
    if (!token) token = (await SmartStorage.refresh(false), SmartStorage.tokenSync());
    if (!token) throw Error('本地数据库服务未启动，请用 START-Windows.cmd 打开');
    return { 'X-SmartMuscle-Token': token, 'Content-Type': 'application/json; charset=utf-8' };
  };
  async function get(path, query) {
    const u = new URL(api(path));
    for (const [k, v] of Object.entries(query || {})) if (v != null && v !== '') u.searchParams.set(k, v);
    const r = await fetch(u, { headers: await headers(), cache: 'no-store' });
    const d = await r.json().catch(() => ({ ok: false, error: 'HTTP ' + r.status }));
    if (!r.ok || d.ok === false) throw Error(d.error || 'HTTP ' + r.status);
    return d;
  }
  async function post(path, body) {
    const r = await fetch(api(path), { method: 'POST', headers: await headers(), body: JSON.stringify(body || {}) });
    const d = await r.json().catch(() => ({ ok: false, error: 'HTTP ' + r.status }));
    if (!r.ok || d.ok === false) throw Error(d.error || 'HTTP ' + r.status);
    return d;
  }
  return {
    stats: () => get('stats'),
    subjects: () => get('subjects'),
    sessions: (subject, limit) => get('sessions', { subject, limit }),
    datasets: () => get('datasets'),
    build: filter => post('datasets', filter),
    remove: id => post('datasets/delete', { id }),
    manifest: id => get('dataset', { id }),
    label: (session_id, kind, start_ms, end_ms, value) => post('labels', { session_id, kind, start_ms, end_ms, value }),
    analysis: metrics => post('analysis', metrics)
  };
})();

let dbStats = null, dbSessions = [], dbDatasets = [], dbBusy = false, dbTotal = 0, dbLimit = 200;

function dbCard(label, value, note) {
  const d = document.createElement('div');
  d.className = 'db-card';
  d.append(textNode('small', label), textNode('strong', String(value)), textNode('span', note || ''));
  return d;
}

async function refreshDb() {
  const host = $('dbOverview');
  if (!host) return;
  try {
    const [s, list, ds] = SmartStorage.browserOnly ? await browserDatasets.view(dbLimit) : await Promise.all([SmartDB.stats(), SmartDB.sessions('', dbLimit), SmartDB.datasets()]);
    dbTotal = list.total ?? list.items.length;
    $('dbMore').classList.toggle('hidden', dbTotal <= dbLimit);
    dbStats = s; dbSessions = list.items; dbDatasets = ds.items;
    host.replaceChildren(
      dbCard('受试者', s.subjects, '来自场次与个人档案'),
      dbCard('场次', s.sessions, s.duration_hours + ' 小时记录'),
      dbCard('人工标注', s.labeled_events, 'RPE / 阶段 / 片段'),
      dbCard('数据集', s.datasets, '可导出清单')
    );
    renderDbSessions();
    renderDbDatasets();
    if ($('dbState')) $('dbState').textContent = SmartStorage.browserOnly ? '已读取本浏览器归档。可按条件生成含场次摘要与标注的清单。' : '数据库已连接：' + s.sessions + ' 场记录，' + s.subjects + ' 名受试者。原始信号存文件，元信息与标注存数据库。';
  } catch (e) {
    host.replaceChildren(dbCard('数据库', '未连接', SmartStorage.browserOnly ? '请检查浏览器站点存储权限' : '请启动本机数据库服务'));
    if ($('dbState')) $('dbState').textContent = '数据库不可用：' + e.message;
  }
}

function renderDbSessions() {
  const host = $('dbSessions');
  if (!host) return;
  if (!dbSessions.length) { host.replaceChildren(textNode('p', '还没有场次。先完成一次设备采集，数据会自动入库。')); return; }
  const table = document.createElement('table');
  const head = table.insertRow();
  for (const h of ['受试者', '任务', '侧', '时长', 'EMG 点', '有效窗', '重复', '标注', '保存时间']) head.append(textNode('th', h));
  for (const s of dbSessions) {
    const tr = table.insertRow();
    for (const v of [s.subject || '—', s.task || '—', s.side || '—', (s.duration_s || 0).toFixed(1) + ' s', (s.emg_points || 0).toLocaleString(), s.windows || 0, s.reps || 0, s.labels || 0, new Date(s.saved_at).toLocaleString()]) tr.insertCell().textContent = v;
  }
  host.replaceChildren(table);
}

function renderDbDatasets() {
  const host = $('dbDatasets');
  if (!host) return;
  host.replaceChildren();
  if (!dbDatasets.length) { host.append(textNode('p', '还没有数据集。用左边的条件挑场次，生成第一个数据集。')); return; }
  for (const d of dbDatasets) {
    const row = document.createElement('article');
    row.className = 'disk-row';
    row.append(textNode('strong', d.name + ' · ' + d.items + ' 场 / ' + d.subjects + ' 人'));
    row.append(textNode('p', [d.description, '创建于 ' + new Date(d.created_at).toLocaleString()].filter(Boolean).join(' · ')));
    const bar = textNode('div', '', 'controls');
    bar.append(actionButton('导出清单', async () => {
      try {
        const m = await SmartDB.manifest(d.id);
        await SmartStorage.download(m, 'dataset-' + d.id + '-' + d.name.replace(/[^\w\u4e00-\u9fa5-]+/g, '_') + '.json');
        toast('已导出清单（含每场元信息与标注，不含原始数组）');
      } catch (e) { toast('导出失败：' + e.message); }
    }));
    bar.append(actionButton('删除', async () => {
      if (!confirm('只删除数据集组合，不删除原始记录。继续？')) return;
      try { await SmartDB.remove(d.id); await refreshDb(); toast('已删除数据集'); } catch (e) { toast('删除失败：' + e.message); }
    }));
    row.append(bar);
    host.append(row);
  }
}

async function buildDataset() {
  if (dbBusy) return;
  const name = $('dsName').value.trim();
  if (!name) return toast('先给数据集起个名字');
  dbBusy = true;
  try {
    const filter = {
      task: $('dsTask').value,
      side: $('dsSide').value,
      min_duration_s: Number($('dsMinDur').value) || 0,
      min_reps: Number($('dsMinReps').value) || 0,
      require_emg: $('dsNeedEmg').checked,
      require_imu: $('dsNeedImu').checked,
      require_flex: $('dsNeedFlex').checked
    };
    const r = await SmartDB.build({ name, description: $('dsDesc').value.trim(), filter });
    toast('已生成数据集：' + r.items + ' 场 / ' + r.subjects + ' 人');
    $('dsName').value = ''; $('dsDesc').value = '';
    await refreshDb();
  } catch (e) { toast('生成失败：' + e.message); } finally { dbBusy = false; }
}

if (SmartStorage.browserOnly) {
  $('dataset').querySelector('.section-label > span').textContent = '来自此浏览器的训练归档';
  $('dsRefresh').nextElementSibling.textContent = '清单仅保存在当前浏览器，可随时导出。';
}
$('dsBuild').onclick = buildDataset;
$('dbMore').onclick = () => { dbLimit += 200; refreshDb(); };
$('dsRefresh').onclick = refreshDb;
function renderDbPlaceholder() {
  const host = $('dbOverview');
  if (host && !host.children.length) host.replaceChildren(dbCard('数据库', '连接中…', '正在读取本地 SQLite'));
}
const dbPage = page;
page = function (id) { dbPage(id); if (id === 'dataset') { renderDbPlaceholder(); refreshDb(); } };
