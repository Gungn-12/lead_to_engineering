'use strict';
// 页面元素可能被精简掉：绑定前先判空，避免整页脚本中断
const on = (id, ev, fn) => { const el = document.getElementById(id); if (el) el[ev] = fn; };
/* 数据与备份页：把“记录到底存在哪、有没有存住、怎么带走”讲清楚。 */
let diskRows = [], diskFilter = '', diskBusy = false, diskEditOpen = false;

function diskStateLine() {
  const s = SmartStorage.status();
  if (SmartStorage.browserOnly) return '完整记录保存在此设备、此浏览器和站点中。换设备或清理站点数据前，请下载完整 JSON。';
  if (s.mode === 'android') return '手机本机保存已启用：每次停止采集和每 60 秒写入一次应用数据目录，可在电脑上通过 USB 复制。';
  if (!s.online) return '本地数据服务未启动：采集数据只会暂存在这个浏览器里，换浏览器或清缓存会丢。';
  if (s.saving) return '正在写入电脑磁盘…';
  if (s.lastSaved) return '已连接电脑磁盘保管 · 最近写入 ' + SmartStorage.relativeAge(new Date(s.lastSaved).getTime()) + '（' + (s.lastFile || '') + '）';
  return '已连接电脑磁盘保管 · 还没有写入任何记录';
}

function fillDiskStatus() {
  const s = SmartStorage.status();
  const phone = s.mode === 'android';
  for (const id of ['diskBadge', 'diskBadge2']) {
    const badge = $(id);
    if (!badge) continue;
    badge.textContent = SmartStorage.browserOnly ? '浏览器归档' : phone ? (s.saving ? '写入中' : '手机本机保存') : s.online ? (s.saving ? '写入中' : '磁盘已连接') : '磁盘未连接';
    badge.className = 'storage-badge ' + (s.online ? 'is-online' : 'is-offline');
  }
  for (const id of ['diskStateTop', 'diskState']) if ($(id)) $(id).textContent = diskStateLine();
  if ($('diskRoot')) $('diskRoot').textContent = s.dataRoot || '未连接';
  if ($('diskRootEdit') && !diskEditOpen) $('diskRootEdit').value = s.dataRoot || '';
  if ($('diskMirror')) $('diskMirror').textContent = s.mirrorRoot || '未设置（可选）';
  if (SmartStorage.browserOnly && $('diskRoot')) $('diskRoot').textContent = '此浏览器 · ' + location.host;
  if (!SmartStorage.browserOnly && $('diskCount')) $('diskCount').textContent = s.online ? (s.sessionCount || 0) + ' 场' : '—';
  if ($('diskSize')) $('diskSize').textContent = s.online ? SmartStorage.sizeText(s.sessionBytes) : '—';
  if ($('diskFree')) $('diskFree').textContent = s.online ? SmartStorage.sizeText(s.freeBytes) + ' 可用' : '—';
  if ($('diskRetention')) $('diskRetention').value = s.retention || 40;
  if (!SmartStorage.browserOnly && $('diskLast')) $('diskLast').textContent = s.lastSaved ? new Date(s.lastSaved).toLocaleString() : '还没有记录';
  const head = $('dataStatus');
  if (head) head.textContent = diskStateLine();
  const home = $('homeDiskState');
  if (home) home.textContent = SmartStorage.browserOnly ? '本机浏览器归档' : s.online ? (s.sessionCount || 0) + ' 场记录在电脑磁盘 · ' + SmartStorage.sizeText(s.sessionBytes) : '电脑磁盘未连接，记录只在浏览器缓存';
}

async function refreshDiskPanel(force = false) {
  fillDiskStatus();
  if (SmartStorage.browserOnly) {
    $('diskRoot').textContent = '此浏览器 · ' + location.host;
    if (!recoveryDB) return;
    try {
      diskRows = (await readStore('history')).sort((a, b) => b.saved_wall - a.saved_wall).map(r => ({
        id: r.id, file: r.id + '.json', subject: r.protocol?.subject, task: r.protocol?.exercise,
        saved_at: r.saved_wall, points: ['emg','imu','flex'].map(k => (r.counts?.[k] || 0) + ' 点').join(' / ')
      }));
      $('diskCount').textContent = diskRows.length + ' 场';
      $('diskLast').textContent = diskRows.length ? new Date(diskRows[0].saved_at).toLocaleString() : '暂无';
      renderDiskList();
    } catch (error) { $('diskListState').textContent = '读取浏览器归档失败，' + error.message; }
    return;
  }
  if (!SmartStorage.status().online) { diskRows = []; renderDiskList(); return; }
  if (diskBusy) return;
  diskBusy = true;
  try {
    diskRows = await SmartStorage.listSessions();
    renderDiskList();
  } catch (e) {
    if ($('diskListState')) $('diskListState').textContent = '读取磁盘清单失败：' + e.message;
  } finally { diskBusy = false; }
}

function renderDiskList() {
  const host = $('diskList');
  if (!host) return;
  const filter = ($('diskFilter')?.value || '').trim().toLowerCase();
  const rows = diskRows.filter(r => !filter || [r.file, r.subject, r.task].some(v => (v || '').toLowerCase().includes(filter)));
  if ($('diskListState')) {
    const s = SmartStorage.status();
    $('diskListState').textContent = SmartStorage.browserOnly ? (rows.length ? '共 ' + rows.length + ' 场浏览器归档，可下载完整记录。' : '没有符合条件的归档记录。') : !s.online ? '本地数据服务未启动，下面的清单不可用。' : rows.length ? '共 ' + rows.length + ' 份保存版本（按时间倒序）。JSON 可重新载入，配套元数据保存 SHA-256 校验值。' : '磁盘上还没有记录。开始采集后会自动写入。';
  }
  host.replaceChildren();
  for (const r of rows) {
    const row = textNode('article', '', 'disk-row');
    const name = (r.file || '').replace(/^(sessions|phone)\//, '');
    row.append(textNode('strong', r.task || name));
    row.append(textNode('p', [r.subject || '未填写代号', r.task ? name : '', r.bytes == null ? '' : SmartStorage.sizeText(r.bytes), new Date(r.saved_at).toLocaleString(), r.points || ''].filter(Boolean).join(' · ')));
    const bar = textNode('div', '', 'controls');
    bar.append(actionButton('下载到浏览器', async () => {
      try {
        const payload = r.id ? await readBrowserSession(r.id) : await SmartStorage.loadFile(r.file);
        await SmartStorage.download(payload, name);
        toast('已下载 ' + name);
      } catch (e) { toast('下载失败：' + e.message); }
    }));
    bar.append(actionButton('载入回看', async () => {
      if (recording) return toast('先停止采集');
      if (session.cursor !== null && !confirm('载入会替换当前内存记录；未保存数据请先保存。继续？')) return;
      try {
        const payload = r.id ? await readBrowserSession(r.id) : await SmartStorage.loadFile(r.file);
        stopStream();
        session = restore(payload);
        fillProtocol();
        page('analysis');
        renderWorkspace(true);
        toast(r.id ? '已从浏览器归档载入记录' : '已从本机载入并校验：' + name);
      } catch (e) { toast('载入失败：' + e.message); }
    }));
    if (!r.phone && !r.id) bar.append(actionButton('移入回收站', async () => {
      if (!confirm('只把这一个文件移到 数据目录\\trash，不删除其他快照。继续？')) return;
      try { const out = await SmartStorage.remove(r.file); await refreshDiskPanel(); toast('已移入回收站：' + (out.moved || []).join('、')); } catch (e) { toast('删除失败：' + e.message); }
    }));
    row.append(bar);
    host.append(row);
  }
  const phone = SmartStorage.status().mode === 'android';
  for (const id of ['diskBackupAll', 'diskEditToggle', 'diskOpenFolder']) {
    const el = $(id);
    if (el) el.classList.toggle('hidden', phone || SmartStorage.browserOnly);
  }
  if (phone) $('diskBusy')?.classList.add('hidden');
}

async function saveCurrentToDisk(quiet = false) {
  try {
    persistProtocol();
    const r = await persistSession('手动');
    if (r.disk) { if (!quiet) toast('已写入电脑磁盘并通过校验：' + r.file); }
    else if (r.browser && !quiet) toast('已保存到本浏览器');
    else if (!quiet) toast(r.error || '没有可保存的数据');
    fillDiskStatus();
    await refreshDiskPanel();
    return r;
  } catch (e) { if (!quiet) toast('保存失败：' + e.message); return { ok: false, error: e.message }; }
}
async function backupAllToZip() {
  try {
    if (recording) return toast('建议先停止采集再打包，保证快照一致');
    setDiskBusy(true, '正在打包全部记录…');
    const r = await SmartStorage.backupAll('');
    setDiskBusy(false);
    if ($('diskBackupResult')) $('diskBackupResult').textContent = r.format === 'directory'
      ? '已备份到 ' + r.path + '（' + r.count + ' 份记录，保留各文件校验值）'
      : '已生成 ' + r.file + '（' + SmartStorage.sizeText(r.bytes) + '，' + r.records + ' 场）· 校验 ' + r.sha256.slice(0, 16) + '…';
    toast('备份已生成：' + (r.path || r.file));
    await refreshDiskPanel();
  } catch (e) { setDiskBusy(false); toast('打包失败：' + e.message); }
}
function setDiskBusy(busy, text) {
  if ($('diskBusy')) { $('diskBusy').textContent = busy ? (text || '处理中…') : ''; $('diskBusy').classList.toggle('hidden', !busy); }
}

on('diskRefresh', 'onclick', () => refreshDiskPanel(true));
on('diskOpenFolder', 'onclick', async () => {
  try { await SmartStorage.openFolder(); toast('已打开数据文件夹'); }
  catch (e) { toast('打开失败：' + e.message); }
});
on('diskSaveCurrent', 'onclick', () => saveCurrentToDisk());
on('diskBackupAll', 'onclick', backupAllToZip);
on('diskFilter', 'oninput', renderDiskList);
async function chooseDataFolder() {
  try {
    const r = await SmartStorage.pickFolder();
    if (!r || !r.ok || !r.path) { if (r && r.canceled) toast('已取消，仍使用当前目录'); return; }
    if (!confirm('把数据目录切换到：\n' + r.path + '\n\n旧记录不会自动搬过去，需要手动复制。继续？')) return;
    setDiskBusy(true, '正在切换数据目录…');
    await SmartStorage.settings({ dataRoot: r.path });
    await SmartStorage.refresh(false);
    setDiskBusy(false);
    toast('已切换到 ' + r.path);
    await refreshDiskPanel(true);
  } catch (e) { setDiskBusy(false); toast('切换失败：' + e.message); }
}
on('diskChange', 'onclick', chooseDataFolder);

function readBrowserSession(id) {
  return new Promise((resolve, reject) => {
    const request = recoveryDB.transaction('sessions').objectStore('sessions').get(id);
    request.onsuccess = () => request.result ? resolve(request.result) : reject(Error('归档记录已删除'));
    request.onerror = () => reject(request.error);
  });
}
if (SmartStorage.browserOnly) {
  $('diskChange').classList.add('hidden');
  $('diskSaveCurrent').textContent = '归档当前记录';
  $('diskSize').parentElement.classList.add('hidden');
  $('diskBackupResult').nextElementSibling.textContent = '完整 JSON 可从“已保存的记录”中下载，在另一台设备导入后继续复核。';
  $('history').querySelector('article > p').textContent = '按代号和场次保存完整信号与分析摘要。在这里载入记录，或比较两次同条件训练。';
  $('history').querySelector('[data-go="data"]').textContent = '查看归档文件';
  $('saveToDisk').textContent = '归档到此浏览器';
  $('saveToDisk').onclick = () => saveCurrentToDisk();
  PAGE_INFO.data[1] = '在本机浏览器归档、下载与恢复完整训练记录。';
}
SmartStorage.onChange(() => { fillDiskStatus(); });
refreshDiskPanel(true);
setInterval(() => { if (!$('data').classList.contains('hidden')) fillDiskStatus(); }, 5000);

const dataPage = page;
page = function (id) { dataPage(id); if (id === 'data') { fillDiskStatus(); refreshDiskPanel(true); } };
