import { readFile, writeFile, mkdir, readdir, rename, copyFile, statfs } from 'node:fs/promises';
import { join, resolve, isAbsolute } from 'node:path';
import { createHash, randomBytes, randomUUID } from 'node:crypto';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
const run = promisify(execFile);
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const fail = (message, status = 400) => Object.assign(Error(message), { status });

export async function createLocalStore(defaultRoot) {
  const configFile = join(resolve(defaultRoot), 'storage-settings.json');
  let dataRoot = resolve(defaultRoot);
  try { dataRoot = JSON.parse(await readFile(configFile, 'utf8')).dataRoot; }
  catch (e) { if (e.code !== 'ENOENT') throw e; }
  if (!isAbsolute(dataRoot)) throw Error('Storage root must be absolute');
  const token = randomBytes(32).toString('hex');
  let queue = Promise.resolve();
  async function serial(action) {
    const pending = queue.then(action);
    queue = pending.catch(() => {});
    return pending;
  }
  async function prepare() { await mkdir(join(dataRoot, 'sessions'), { recursive: true }); }
  async function records() {
    await prepare();
    const names = (await readdir(join(dataRoot, 'sessions'))).filter(n => n.endsWith('.meta.json'));
    return (await Promise.all(names.map(n => readFile(join(dataRoot, 'sessions', n), 'utf8').then(JSON.parse))))
      .sort((a, b) => b.saved_at.localeCompare(a.saved_at));
  }
  function validateFile(file) {
    if (!/^sessions\/[a-f0-9-]+\.json$/.test(file || '')) throw fail('无效的记录路径');
    return join(dataRoot, file);
  }
  async function load(file) {
    const path = validateFile(file);
    const [body, meta] = await Promise.all([readFile(path), readFile(path + '.meta.json', 'utf8').then(JSON.parse)]);
    if (hash(body) !== meta.sha256) throw fail('记录校验失败，文件内容已改变', 409);
    return JSON.parse(body);
  }
  async function status() {
    const rows = await records();
    const disk = await statfs(dataRoot);
    return { ok: true, dataRoot, mirrorRoot: '', retention: 0, sessionCount: rows.length,
      freeBytes: disk.bavail * disk.bsize,
      sessionBytes: rows.reduce((n, r) => n + r.bytes, 0), lastSaved: rows[0]?.saved_at || '',
      indexFormat: 'json-sidecars', autoDelete: false };
  }
  async function save(body) {
    if (body?.schema !== 'smartmuscle.session.v1' || !body.raw ||
        !['emg', 'imu', 'flex'].every(k => Array.isArray(body.raw[k]))) throw fail('不是完整会话格式');
    await prepare();
    const file = 'sessions/' + randomUUID() + '.json';
    const target = validateFile(file);
    const bytes = Buffer.from(JSON.stringify(body));
    const sha256 = hash(bytes);
    const meta = { file, name: file.slice(9), session_id: body.id, saved_at: new Date().toISOString(),
      subject: body.protocol?.subject || '', task: body.protocol?.exercise || '',
      points: Object.values(body.raw).reduce((n, a) => n + (Array.isArray(a) ? a.length : 0), 0),
      bytes: bytes.length, sha256 };
    // A new immutable version per save. Publish metadata only after read-back.
    await writeFile(target + '.tmp', bytes, { flag: 'wx' });
    if (hash(await readFile(target + '.tmp')) !== sha256) throw fail('写入回读校验失败', 500);
    await rename(target + '.tmp', target);
    await writeFile(target + '.meta.tmp', JSON.stringify(meta), { flag: 'wx' });
    await rename(target + '.meta.tmp', target + '.meta.json');
    return { ok: true, ...meta, dataRoot, sessionCount: (await records()).length, mirror: false };
  }
  async function input(req) {
    let size = 0;
    const chunks = [];
    for await (const chunk of req) {
      size += chunk.length;
      if (size > 100 * 1024 * 1024) throw fail('请求超过 100 MB', 413);
      chunks.push(chunk);
    }
    try { return JSON.parse(Buffer.concat(chunks).toString() || '{}'); }
    catch { throw fail('无效的 JSON'); }
  }
  return async function handle(req, res, url) {
    if (!url.pathname.startsWith('/api/')) return false;
    const send = (code, value) => { res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }); res.end(JSON.stringify(value)); };
    try {
      const host = req.headers.host;
      if (!/^(127\.0\.0\.1|localhost):\d+$/.test(host || '') ||
          (req.headers.origin && req.headers.origin !== 'http://' + host)) throw fail('拒绝跨站请求', 403);
      const action = url.pathname.slice(5);
      if (req.method === 'GET' && action === 'token') { send(200, { token }); return true; }
      if (req.method === 'GET' && action === 'status') { send(200, await status()); return true; }
      if (req.headers['x-smartmuscle-token'] !== token) throw fail('本地访问令牌无效', 403);
      let value;
      if (req.method === 'GET' && action === 'list') value = { records: await records() };
      else if (req.method === 'GET' && action === 'file') value = await load(url.searchParams.get('file'));
      else if (req.method === 'GET' && action === 'latest') {
        const subject = url.searchParams.get('subject');
        const row = (await records()).find(r => !subject || r.subject === subject);
        value = row ? { ok: true, record: row, session: await load(row.file) } : { ok: true, record: null, session: null };
      } else if (req.method === 'POST' && action === 'save') {
        const body = await input(req); value = await serial(() => save(body));
      } else if (req.method === 'POST' && action === 'settings') {
        const body = await input(req);
        if (!isAbsolute(body.dataRoot || '')) throw fail('请选择绝对路径的数据文件夹');
        value = await serial(async () => {
          const next = resolve(body.dataRoot);
          await mkdir(join(next, 'sessions'), { recursive: true });
          await mkdir(resolve(defaultRoot), { recursive: true });
          await writeFile(configFile + '.tmp', JSON.stringify({ dataRoot: next }));
          await rename(configFile + '.tmp', configFile);
          dataRoot = next;
          return status();
        });
      } else if (req.method === 'POST' && action === 'pick-folder') {
        if (process.platform !== 'darwin') throw fail('此平台请设置 SMARTMUSCLE_DATA_ROOT 后启动', 501);
        const { stdout } = await run('/usr/bin/osascript', ['-e', 'POSIX path of (choose folder with prompt "选择 SmartMuscle 数据文件夹")']);
        value = { ok: true, path: stdout.trim() };
      } else if (req.method === 'POST' && action === 'open') {
        if (process.platform !== 'darwin') throw fail('此平台请通过文件管理器打开数据目录', 501);
        await run('/usr/bin/open', [dataRoot]); value = { ok: true };
      } else if (req.method === 'POST' && action === 'delete') {
        const body = await input(req);
        if (body.confirm !== 'DELETE') throw fail('缺少删除确认');
        value = await serial(async () => {
          const path = validateFile(body.file);
          const trash = join(dataRoot, 'trash', randomUUID());
          await mkdir(trash, { recursive: true });
          await rename(path, join(trash, 'session.json'));
          await rename(path + '.meta.json', join(trash, 'session.meta.json'));
          return { ok: true, recoverableAt: trash, moved: [trash] };
        });
      } else if (req.method === 'POST' && action === 'backup') {
        value = await serial(async () => {
          const folder = join(dataRoot, 'backups', randomUUID());
          await mkdir(join(folder, 'sessions'), { recursive: true });
          const rows = await records();
          for (const row of rows) {
            await load(row.file);
            await copyFile(validateFile(row.file), join(folder, row.file));
            await copyFile(validateFile(row.file) + '.meta.json', join(folder, row.file) + '.meta.json');
          }
          return { ok: true, path: folder, count: rows.length, format: 'directory' };
        });
      } else throw fail('该接口尚未实现：' + action, 501);
      send(200, value);
    } catch (e) { send(e.status || (e.code === 'ENOENT' ? 404 : 500), { ok: false, error: e.message }); }
    return true;
  };
}
