const test = require('node:test');
const assert = require('node:assert/strict');
const { mkdtemp, readFile, writeFile } = require('node:fs/promises');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { spawn } = require('node:child_process');
const { once } = require('node:events');

test('disk sessions survive restart, retain versions, and reject corruption', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'smartmuscle-storage-test-'));
  let child;
  async function start() {
    child = spawn(process.execPath, ['serve.mjs'], { cwd: join(__dirname, '..'),
      env: { ...process.env, SMARTMUSCLE_PORT: '0', SMARTMUSCLE_DATA_ROOT: dir } });
    let text = '';
    const base = await new Promise((resolve, reject) => {
      child.stdout.on('data', chunk => { text += chunk; const m = text.match(/http:\/\/127\.0\.0\.1:(\d+)/); if (m) resolve(m[0]); });
      child.once('error', reject);
      child.once('exit', code => reject(Error('server exited: ' + code)));
    });
    const response = await fetch(base + '/api/token');
    assert.equal(response.status, 200);
    const { token } = await response.json();
    return async (path, body, auth = true) => fetch(base + '/api/' + path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { ...(auth ? { 'X-SmartMuscle-Token': token } : {}), 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body)
    });
  }
  async function stop() { if (child && child.exitCode === null) { child.kill(); await once(child, 'exit'); } }
  try {
    let call = await start();
    const session = { schema: 'smartmuscle.session.v1', id: 'fixture', protocol: { subject: 'TEST' }, raw: { emg: [{ seq: 0, t_ms: 0, value: 2 }], imu: [], flex: [] } };
    assert.equal((await call('save', session, false)).status, 403);
    const saved = await (await call('save', session)).json();
    assert.equal(saved.ok, true);
    assert.match(saved.sha256, /^[a-f0-9]{64}$/);
    session.raw.emg.push({ seq: 1, t_ms: 2, value: 3 });
    const second = await (await call('save', session)).json();
    assert.notEqual(saved.file, second.file);
    assert.equal((await (await call('list')).json()).records.length, 2);
    await stop();
    call = await start();
    const loaded = await (await call('file?file=' + encodeURIComponent(second.file))).json();
    assert.deepEqual(loaded, session);
    assert.equal((await call('file?file=../../package.json')).status, 400);
    const backup = await (await call('backup', {})).json();
    assert.equal(backup.count, 2);
    assert.deepEqual(JSON.parse(await readFile(join(backup.path, second.file), 'utf8')), session);
    const nextRoot = join(dir, 'selected-folder');
    assert.equal((await call('settings', { dataRoot: nextRoot })).status, 200);
    assert.equal((await (await call('list')).json()).records.length, 0);
    await stop();
    call = await start();
    assert.equal((await (await call('status')).json()).dataRoot, nextRoot);
    assert.equal((await call('settings', { dataRoot: dir })).status, 200);
    const file = join(dir, second.file);
    await writeFile(file, (await readFile(file, 'utf8')).replace('"value":3', '"value":4'));
    assert.equal((await call('file?file=' + encodeURIComponent(second.file))).status, 409);
    assert.equal((await (await call('file?file=' + encodeURIComponent(saved.file))).json()).raw.emg.length, 1);
    const removed = await (await call('delete', { file: saved.file, confirm: 'DELETE' })).json();
    assert.equal(removed.ok, true);
    assert.equal(JSON.parse(await readFile(join(removed.recoverableAt, 'session.json'), 'utf8')).raw.emg.length, 1);
    assert.equal((await call('file?file=' + encodeURIComponent(saved.file))).status, 404);
    assert.equal((await (await call('list')).json()).records.length, 1);
  } finally { await stop(); }
});
