'use strict';
/* 本地数据保管：优先把完整记录写进电脑磁盘（start.py 提供的 /api/*），
   浏览器 IndexedDB 只作为离线缓存。所有写入都经过 sha256 回读校验。 */
const SmartStorage = (() => {
  const API = new URL('api/', location.href);
  const android = typeof window !== 'undefined' && window.MobileHost && typeof window.MobileHost.saveAuto === 'function';
  // The disk service is bound to loopback. Hosted pages archive in their own IndexedDB.
  const browserOnly = !android && !['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
  let token = null, tokenAt = 0, status = { online: false, known: false, error: '', saving: false };
  const listeners = new Set();
  if (android) {
    let dir = '';
    try { dir = window.MobileHost.dataPath(); } catch { dir = ''; }
    status = { online: true, mode: 'android', dataRoot: dir, mirrorRoot: '', retention: 40, sessionCount: 0, sessionBytes: 0, lastSaved: '', error: '' };
  }

  const url = (path, query) => {
    const u = new URL(path, API);
    if (query) for (const [k, v] of Object.entries(query)) if (v != null) u.searchParams.set(k, v);
    return u.toString();
  };
  async function tokenValue(force = false) {
    if (token && !force && Date.now() - tokenAt < 6 * 3600e3) return token;
    const r = await fetch(url('token'), { cache: 'no-store' });
    if (!r.ok) throw Error('本地数据服务拒绝令牌（HTTP ' + r.status + '）');
    const v = await r.json();
    token = v.token; tokenAt = Date.now();
    return token;
  }
  async function call(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (!options.noToken) headers['X-SmartMuscle-Token'] = await tokenValue();
    if (options.json !== undefined) {
      headers['Content-Type'] = 'application/json; charset=utf-8';
      options.body = JSON.stringify(options.json);
    }
    const r = await fetch(url(path, options.query), { ...options, headers, cache: 'no-store' });
    let data = null;
    try { data = await r.json(); } catch { data = { ok: false, error: '服务返回了非 JSON 内容（HTTP ' + r.status + '）' }; }
    if (!r.ok || data?.ok === false) throw Error(data?.error || '本地数据服务错误 HTTP ' + r.status);
    return data;
  }
  function emit() { for (const fn of listeners) { try { fn(status); } catch { } } }
  function set(patch) { status = { ...status, ...patch, known: true }; emit(); return status; }

  async function refresh(silent = true) {
    if (browserOnly) return set({ mode: 'browser', online: false, error: '' });
    if (android) { set({ online: true, mode: 'android' }); return status; }
    try {
      const r = await fetch(url('status'), { cache: 'no-store' });
      if (!r.ok) throw Error('HTTP ' + r.status);
      const s = await r.json();
      set({ online: true, error: '', ...s });
      await tokenValue().catch(() => { });
      return status;
    } catch (e) {
      set({ online: false, error: silent ? '本地数据服务未启动' : String(e.message || e) });
      return status;
    }
  }
  function relativeAge(ms) {
    if (!Number.isFinite(ms) || ms <= 0) return '—';
    const s = Math.round((Date.now() - ms) / 1000);
    if (s < 5) return '刚刚';
    if (s < 60) return s + ' 秒前';
    if (s < 3600) return Math.round(s / 60) + ' 分钟前';
    if (s < 86400) return Math.round(s / 3600) + ' 小时前';
    return Math.round(s / 86400) + ' 天前';
  }
  function sizeText(n) {
    n = Number(n || 0);
    for (const unit of ['B', 'KB', 'MB', 'GB', 'TB']) {
      if (n < 1024 || unit === 'TB') return unit === 'B' ? Math.round(n) + ' B' : n.toFixed(1) + ' ' + unit;
      n /= 1024;
    }
    return n.toFixed(1) + ' TB';
  }

  /* 保存整场记录：返回 {ok,file,bytes,sha256,mirror,...}。调用方负责提示。 */
  async function saveSession(snapshot, note = '') {
    if (!snapshot || snapshot.schema !== 'smartmuscle.session.v1') throw Error('不是完整会话格式，无法写入磁盘');
    if (android) {
      set({ saving: true });
      const protocol = snapshot.protocol || {};
      const stamp = new Date();
      const two = n => String(n).padStart(2, '0');
      const name = 'session-' + stamp.getFullYear() + two(stamp.getMonth() + 1) + two(stamp.getDate()) + '-' + two(stamp.getHours()) + two(stamp.getMinutes()) + two(stamp.getSeconds()) + '-' + String(protocol.subject || 'anonymous').replace(/[^\w\u4e00-\u9fa5-]+/g, '-').slice(0, 30) + '.json';
      const body = JSON.stringify(snapshot);
      try {
        window.MobileHost.saveAuto(name, body);
        set({ saving: false, lastSaved: stamp.toISOString(), lastFile: name, lastBytes: body.length, error: '' });
        lastDiskCursor = Math.max(snapshot.raw?.emg?.at(-1)?.t_ms || 0, snapshot.raw?.imu?.at(-1)?.t_ms || 0, snapshot.raw?.flex?.at(-1)?.t_ms || 0);
        return { ok: true, file: name, bytes: body.length, sha256: '', saved_at: stamp.toISOString(), dataRoot: status.dataRoot, mode: 'android' };
      } catch (e) {
        set({ saving: false, error: '手机写入失败：' + e.message });
        throw Error('手机写入失败：' + e.message);
      }
    }
    if (!status.online) await refresh(false);
    if (!status.online) throw Error('本地数据服务未启动，数据只在浏览器缓存里');
    set({ saving: true });
    try {
      const body = JSON.stringify(snapshot);
      const r = await call('save', { method: 'POST', headers: { 'Content-Type': 'application/json; charset=utf-8' }, body, noToken: false });
      set({ saving: false, sessionCount: r.sessionCount, lastSaved: r.saved_at, lastFile: r.file, lastBytes: r.bytes, lastSha: r.sha256, mirror: r.mirror, error: '' });
      return r;
    } catch (e) {
      set({ saving: false, online: /HTTP 403/.test(String(e.message)) ? status.online : status.online, error: String(e.message || e) });
      if (/HTTP 403/.test(String(e.message))) token = null;
      throw e;
    }
  }
  async function listSessions() {
    if (android) {
      try {
        return JSON.parse(window.MobileHost.listAuto() || '[]').map(r => ({ file: 'phone/' + r.name, name: r.name, bytes: r.bytes, saved_at: new Date(r.mtime).toISOString(), subject: '', points: '', phone: true }))
          .sort((a, b) => new Date(b.saved_at) - new Date(a.saved_at));
      } catch { return []; }
    }
    return (await call('list')).records;
  }
  async function latest(subject) { return call('latest', { query: { subject: subject || '' } }); }
  async function download(payload, filename) {
    const blob = new Blob([JSON.stringify(payload)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }
  async function loadFile(rel) {
    if (android) {
      const name = String(rel || '').replace(/^phone\//, '');
      const text = window.MobileHost.loadAuto(name);
      if (!text) throw Error('手机上没有找到这个文件，可能已被移动或删除');
      const payload = JSON.parse(text);
      if (payload?.schema !== 'smartmuscle.session.v1') throw Error('文件不是完整会话格式');
      return payload;
    }
    const headers = { 'X-SmartMuscle-Token': await tokenValue() };
    const r = await fetch(url('file', { file: rel }), { headers, cache: 'no-store' });
    const text = await r.text();
    if (!r.ok) {
      let msg = '读取失败 HTTP ' + r.status;
      try { msg = JSON.parse(text).error || msg; } catch { }
      throw Error(msg);
    }
    let payload;
    try { payload = JSON.parse(text); } catch { throw Error('磁盘文件不是有效 JSON'); }
    if (payload?.schema === 'smartmuscle.session.v1') return payload;
    if (payload?.ok === false) throw Error(payload.error || '读取失败');
    throw Error('磁盘文件不是完整会话格式');
  }
  async function remove(rel) {
    if (android) throw Error('手机上的文件请在系统文件管理器里删除（路径见上方数据文件夹）');
    const r = await call('delete', { method: 'POST', json: { file: rel, confirm: 'DELETE' } });
    set({ sessionCount: Math.max(0, (status.sessionCount || 0) - 1) });
    return r;
  }
  async function backupAll(note) {
    if (android) throw Error('手机端请把整个数据文件夹复制到电脑：用 USB 连接后进入上方路径');
    return call('backup', { method: 'POST', json: { note: note || '' } });
  }
  async function settings(patch) {
    if (android) throw Error('手机端数据目录固定为应用专属目录，不支持更改');
    return call('settings', { method: 'POST', json: patch });
  }
  async function pickFolder() {
    if (android) throw Error('手机端数据目录固定，不支持更改');
    return call('pick-folder', { method: 'POST', json: {} });
  }
  async function openFolder() {
    if (android) {
      const path = status.dataRoot || '';
      throw Error('手机路径：' + path + '（用 USB 连接电脑后可在资源管理器打开）');
    }
    return call('open', { method: 'POST', json: {} });
  }
  async function shutdown() { try { return await call('shutdown', { method: 'POST', json: {} }); } catch { return null; } }
  function onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); }
  function tokenSync() { return android ? 'android' : token; }

  refresh(true);
  if (!android && !browserOnly) setInterval(() => refresh(true), 10000);
  return { API, android, browserOnly, refresh, saveSession, listSessions, latest, download, loadFile, remove, backupAll, settings, openFolder, pickFolder, shutdown, onChange, tokenSync, status: () => status, sizeText, relativeAge, url };
})();
