'use strict';
/* 本机双层保存：
   1) 磁盘（start.py 的 /api）为长期备份，完整记录 JSON + 说明 + sha256；
   2) 浏览器 IndexedDB 为断网/误关页面的即时恢复区。
   只在有真实采样时写入，公开回放记录不写入个人档案。 */
let recoveryDB = null, activeSave = null, lastBackupId = null, lastDiskWrite = 0, lastDiskHash = '', lastDiskCursor = 0;
const dbRequest = indexedDB.open('smartmuscle-capture', 3);
dbRequest.onupgradeneeded = () => { for (const name of ['sessions', 'history', 'datasets']) if (!dbRequest.result.objectStoreNames.contains(name)) dbRequest.result.createObjectStore(name, { keyPath: 'id' }); };
const browserArchiveReady = new Promise(resolve => {
  dbRequest.addEventListener('success', () => resolve(dbRequest.result));
  dbRequest.addEventListener('error', () => resolve(null));
  dbRequest.addEventListener('blocked', () => resolve(null));
});
dbRequest.onerror = () => { if ($('backupState')) $('backupState').textContent = '浏览器归档不可用，可导出完整 JSON。'; };
dbRequest.onsuccess = () => { recoveryDB = dbRequest.result; refreshBackups(); if (typeof refreshDiskPanel === 'function') refreshDiskPanel(); if (typeof refreshHistory === 'function') refreshHistory(); };

function refreshBackups() {
  if (!recoveryDB || !$('backupSelect')) return;
  const req = recoveryDB.transaction('sessions').objectStore('sessions').getAll();
  req.onsuccess = () => {
    const rows = req.result.sort((a, b) => b.saved_wall - a.saved_wall);
    $('backupSelect').replaceChildren(...rows.map(r => new Option((r.protocol?.subject || '未命名') + ' · ' + (r.protocol?.visit || '') + ' · ' + new Date(r.saved_wall).toLocaleString(), r.id)));
    if ($('backupState')) $('backupState').textContent = rows.length ? '本浏览器有 ' + rows.length + ' 条可恢复记录，可导出完整 JSON 备份。' : '暂无记录。完成设备采集后可在这里恢复。';
  };
}
const STORAGE_MIN_BYTES = 400;

/* 唯一写入口：磁盘优先，成功后更新状态；磁盘不可用时保留浏览器缓存。 */
async function persistSession(reason = '手动') {
  if (session.cursor === null) return { ok: false, skipped: true, error: '还没有数据' };
  if (session.source !== 'device' && session.source !== 'import') return { ok: false, skipped: true, error: '公开回放记录不写入个人档案' };
  if (activeSave && reason === '采集中') return { ok: false, busy: true };
  // Freeze the capture boundary before an earlier autosave yields to this write.
  const snapshot = session.snapshot();
  const data = typeof structuredClone === 'function' ? structuredClone(snapshot) : JSON.parse(JSON.stringify(snapshot));
  const previous = activeSave;
  const saving = Promise.resolve(previous).catch(() => {}).then(() => writeSnapshot(data, reason));
  activeSave = saving;
  try { return await saving; }
  finally { if (activeSave === saving) activeSave = null; }
}
async function writeSnapshot(data, reason) {
  data.saved_wall = Date.now();
  const state = SmartStorage.status();
  const result = { ok: false, reason, browser: false, disk: false, error: '' };
  const archive = recoveryDB || await browserArchiveReady;
  if (archive) {
    try {
      const summary = typeof SmartInsights !== 'undefined' && SmartInsights.snapshot ? SmartInsights.snapshot(data) : null;
      await new Promise((resolve, reject) => {
        const tx = archive.transaction(summary ? ['sessions', 'history'] : ['sessions'], 'readwrite');
        tx.objectStore('sessions').put(data);
        if (summary) tx.objectStore('history').put(summary);
        tx.oncomplete = resolve; tx.onerror = () => reject(tx.error || Error('浏览器存储空间不足')); tx.onabort = () => reject(tx.error || Error('浏览器存储中断'));
      });
      result.browser = true; lastBackupId = data.id;
    } catch (e) { result.error = '浏览器缓存失败：' + e.message; }
  }
  if (!archive) result.error = '无法打开浏览器归档，请关闭同站点的其他页面后重试，或导出完整 JSON。';
  if (state.online) {
    try {
      const r = await SmartStorage.saveSession(data);
      result.disk = true; result.file = r.file; result.bytes = r.bytes; result.sha256 = r.sha256; result.saved_at = r.saved_at; result.mirror = r.mirror;
      lastDiskWrite = Date.now(); lastDiskHash = r.sha256; lastDiskCursor = data.raw ? Math.max(data.raw.emg?.at(-1)?.t_ms || 0, data.raw.imu?.at(-1)?.t_ms || 0, data.raw.flex?.at(-1)?.t_ms || 0) : 0;
    } catch (e) { result.error = (result.error ? result.error + '；' : '') + '磁盘保存失败：' + e.message; }
  } else if (!SmartStorage.browserOnly) result.error = (result.error ? result.error + '；' : '') + '本地数据服务未启动，仅写入浏览器缓存';
  result.ok = result.disk || result.browser;
  refreshBackups();
  if (result.browser && typeof refreshHistory === 'function') refreshHistory();
  if (typeof refreshDiskPanel === 'function') refreshDiskPanel();
  return result;
}

/* 兼容旧调用名 */
function backup() { return persistSession('自动'); }

/* 采集过程中定期落盘：数据量太小就不写，避免一堆空快照。 */
setInterval(() => {
  if (!recording) return;
  const points = ['emg', 'imu', 'flex'].reduce((n, k) => n + (session.stats[k]?.accepted || 0), 0);
  if (points < STORAGE_MIN_BYTES && Date.now() - lastDiskWrite < 120000) return;
  persistSession('采集中');
}, 60000);

$('backupNow').onclick = async () => {
  persistProtocol();
  const r = await persistSession('手动');
  if (r.disk) toast('已写入电脑：' + r.file + '（校验通过）');
  else if (r.browser) toast('已保存到本浏览器，可导出完整 JSON。');
  else toast(r.error || '没有可保存的数据');
};
$('restoreBackup').onclick = () => {
  if (recording) return toast('先停止当前采集');
  if (!recoveryDB || !$('backupSelect').value) return;
  const req = recoveryDB.transaction('sessions').objectStore('sessions').get($('backupSelect').value);
  req.onsuccess = () => { try { stopStream(); session = restore(req.result); fillProtocol(); reviewAt = session.cursor; page('review'); toast('已恢复完整记录，可复核或导出 JSON'); } catch (e) { toast(e.message); } };
};
$('deleteBackup').onclick = () => {
  if (!recoveryDB || !$('backupSelect').value || !confirm('只删除浏览器缓存，不删除电脑磁盘里的文件。继续？')) return;
  const tx = recoveryDB.transaction(['sessions', 'history'], 'readwrite');
  tx.objectStore('sessions').delete($('backupSelect').value);
  tx.objectStore('history').delete($('backupSelect').value);
  tx.oncomplete = () => { refreshBackups(); if (typeof refreshDiskPanel === 'function') refreshDiskPanel(); if (typeof refreshHistory === 'function') refreshHistory(); };
};

/* 关页/切后台的最后一道保险：直接发 keepalive 请求，不等待页面存活。
   只在采集过真实设备数据、且磁盘上还没有这段数据时写入。 */
function unloadSave() {
  if (SmartStorage.android) return;
  if (session.cursor === null || (session.source !== 'device' && session.source !== 'import')) return;
  const state = SmartStorage.status();
  if (!state.online) return;
  const cursor = Math.max(session.raw.emg.at(-1)?.t_ms || 0, session.raw.imu.at(-1)?.t_ms || 0, session.raw.flex.at(-1)?.t_ms || 0);
  if (cursor <= lastDiskCursor) return;
  const data = session.snapshot();
  data.saved_wall = Date.now();
  try {
    const token = SmartStorage.tokenSync ? SmartStorage.tokenSync() : null;
    if (!token) return;
    fetch(new URL('api/save', location.href), {
      method: 'POST', keepalive: true, cache: 'no-store',
      headers: { 'Content-Type': 'application/json; charset=utf-8', 'X-SmartMuscle-Token': token },
      body: JSON.stringify(data)
    });
    lastDiskCursor = cursor;
  } catch { }
}
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') unloadSave(); });
window.addEventListener('pagehide', unloadSave);
