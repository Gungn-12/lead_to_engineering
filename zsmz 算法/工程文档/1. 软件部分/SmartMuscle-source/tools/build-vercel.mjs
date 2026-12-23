// Stage the web application independently from the local session store and firmware.
import { cp, mkdir, mkdtemp, readdir, readFile, realpath, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { execFileSync } from 'node:child_process';
import { join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
// Check the actual report generator before creating a publishable directory.
execFileSync(process.execPath,['--test','tests/report-coverage.test.js','tests/report-template.test.js','tests/report-ai-evidence.test.js','tests/report-ai-section.test.js','tests/report-insight-api.test.js'],{cwd:root,stdio:'inherit'});
const studio = await realpath(join(root, 'assets/studio'));
const stage = process.argv[2] ? resolve(process.argv[2]) : await mkdtemp(join(tmpdir(), 'smartmuscle-site-'));
await mkdir(stage, { recursive: true });
if ((await readdir(stage)).length) throw Error('发布目录需为空，以免混入其他文件。');
const out = join(stage, 'public');
const html = await readFile(join(studio, 'index.html'), 'utf8');
const assets = new Set(['index.html', 'data-sources.html', 'club.css', 'SmartMuscle.png', 'datasets.json', 'evidence.json', 'public-verification.json', 'research-results.json',
  'data/ws63-board.jpg', 'data/ws63-module.png', 'data/ws63-bench-12s.txt', 'data/bmfd-raw-example.png', 'data/bmfd-trajectories.png', 'pose.task', 'vision_bundle.mjs']);
for (const [, name] of html.matchAll(/<(?:script\b[^>]*?\bsrc|link\b[^>]*?\bhref)=["']([^"']+)["']/gi)) {
  if (!/^[\w.-]+\.(?:js|mjs|css|svg|ico)$/.test(name)) throw Error('请核对引用的前端资源 ' + name);
  assets.add(name);
}
for (const variant of ['vision_wasm_internal', 'vision_wasm_nosimd_internal']) {
  for (const ext of ['js', 'wasm']) assets.add('wasm/' + variant + '.' + ext);
}
const manifest = JSON.parse(await readFile(join(studio, 'datasets.json'), 'utf8'));
for (const { file } of Object.values(manifest)) {
  if (!/^data\/(?:Sub[3-6]_(?:Dy|St)El25|MyoKi-P2[678])\.json\.gz$/.test(file)) throw Error('请核对新增数据的公开许可 ' + file);
  assets.add(file);
}
for (const file of [...assets].sort()) {
  const source = await realpath(join(studio, file));
  if (!source.startsWith(studio + sep)) throw Error('源文件超出网站目录 ' + file);
  await cp(source, join(out, file));
}
// The function imports the same evidence contract that the browser uses.
await mkdir(join(stage, 'api'));
await cp(join(root, 'api/report-insight.js'), join(stage, 'api/report-insight.js'));
await mkdir(join(stage, 'assets/studio'),{recursive:true});
await writeFile(join(stage, 'assets/studio/report-ai-evidence.js'),"module.exports = require('../../public/report-ai-evidence.js');\n");
await cp(join(root, 'vercel.json'), join(stage, 'vercel.json'));
await writeFile(join(stage, '.vercelignore'), await readFile(join(root, '.vercelignore')));
console.log('已准备 ' + assets.size + ' 个前端文件。Vercel 项目根目录\n' + stage);
