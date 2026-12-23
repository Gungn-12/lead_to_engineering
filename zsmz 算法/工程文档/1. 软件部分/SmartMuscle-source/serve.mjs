import {createLive} from "./live.mjs";const live=createLive();
import {archive} from "./archive.mjs";
import http from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { extname, join, normalize, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createLocalStore } from './local-store.mjs';
import reportInsight from './api/report-insight.js';

const root = join(fileURLToPath(new URL('.', import.meta.url)), 'assets', 'studio');
const port = Number(process.env.SMARTMUSCLE_PORT || 8765);
const storage = await createLocalStore(process.env.SMARTMUSCLE_DATA_ROOT || join(fileURLToPath(new URL('.', import.meta.url)), 'data'));
const types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.wasm': 'application/wasm', '.png': 'image/png', '.gz': 'application/gzip', '.task': 'application/octet-stream' };

const trainerArchive=archive(process.env.SMARTMUSCLE_DATA_ROOT || join(fileURLToPath(new URL(".",import.meta.url)),"data"));
const server = http.createServer(async (request, response) => {
  try {
    const url = new URL(request.url, `http://${request.headers.host}`);
    if(url.pathname.startsWith("/api/live"))return live(request,response,url);
    if(url.pathname==="/api/trainer")return await trainerArchive(request,response);
    if (url.pathname === '/api/report-insight') {
      await reportInsight(request, response);
      return;
    }
    if (await storage(request, response, url)) return;
    const pathname = decodeURIComponent(url.pathname);
    const relative = pathname === '/' ? 'index.html' : pathname.replace(/^\/+/, '');
    const target = normalize(join(root, relative));
    if (!target.startsWith(root + sep)) throw Object.assign(Error('forbidden'), { code: 'EACCES' });
    const info = await stat(target);
    if (!info.isFile()) throw Object.assign(Error('not found'), { code: 'ENOENT' });
    const body = await readFile(target);
    response.writeHead(200, { 'Content-Type': types[extname(target)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
    response.end(body);
  } catch (error) {
    response.writeHead(error.code === 'ENOENT' ? 404 : 403, { 'Content-Type': 'text/plain; charset=utf-8' });
    response.end(error.code === 'ENOENT' ? 'Not found' : 'Forbidden');
  }
});

server.listen(port, '127.0.0.1', () => {
  console.log(`SmartMuscle: http://127.0.0.1:${server.address().port}/`);
  console.log('请用 Chrome 或 Edge 打开，以使用 Web Serial 连接 WS63 采集板。');
});
