// 需要浏览器的回归测试：node --test tests/browser.test.mjs（先在 scripts/ 下 npm install；build.py 要能跑）
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { browserEnv } from '../scripts/browser.mjs';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const S = f => path.join(ROOT, 'scripts', f);
const PY = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const td = fs.mkdtempSync(path.join(os.tmpdir(), 'hpd-'));
const spec = JSON.parse(fs.readFileSync(path.join(ROOT, 'reference/example-spec.json'), 'utf8')); delete spec.underlay;
// 故意不设语系：中文文件名的导出也必须正常
const env = { ...process.env }; for (const k of ['LANG', 'LC_ALL', 'LC_CTYPE']) delete env[k];
const runFor = (minutes, cmd, ...a) => { const r = spawnSync(cmd, a, { encoding: 'utf8', env, timeout: minutes * 60000 }); return { code: r.status, out: r.stdout + r.stderr }; };
const run = (cmd, ...a) => runFor(7, cmd, ...a);
const build = (name, over) => { const j = path.join(td, name + '.json'), h = path.join(td, name + '.html'); fs.writeFileSync(j, JSON.stringify({ ...spec, ...over })); const r = run(PY, S('build.py'), j, '-o', h); assert.equal(r.code, 0, r.out); return h; };
let plain, auto, broken;
before(() => { plain = build('plain', {}); auto = build('auto', { autoElec: true }); broken = build('broken', { expectDims: { left: [1, 2, 3] } }); });
after(() => fs.rmSync(td, { recursive: true, force: true }));

test('browserEnv：只在 Linux 且没有 UTF-8 语系时补', () => {
  assert.equal(browserEnv({}, 'linux').LC_ALL, 'C.UTF-8');
  assert.equal(browserEnv({ LANG: 'zh_CN.UTF-8', LC_ALL: 'C' }, 'linux').LC_ALL, 'C.UTF-8');
  assert.equal(browserEnv({ LANG: 'zh_CN.UTF-8' }, 'linux').LC_ALL, undefined);
  assert.equal(browserEnv({}, 'win32').LC_ALL, undefined);
});
test('check.mjs 退出码：正常 0、尺寸对不上 2', () => {
  let r = run('node', S('check.mjs'), plain, path.join(td, 'c1')); assert.equal(r.code, 0, r.out);
  r = run('node', S('check.mjs'), broken, path.join(td, 'c2')); assert.equal(r.code, 2, r.out);
});
test('elecaudit.mjs 退出码：布好水电 0、没布 2', () => {
  let r = run('node', S('elecaudit.mjs'), auto); assert.equal(r.code, 0, r.out);
  r = run('node', S('elecaudit.mjs'), plain); assert.equal(r.code, 2, r.out);
});
test('qa.mjs：没带水电的方案，单独跑水电步骤也能过，中文文件名不丢', () => {
  const out = path.join(td, 'qa');
  const r = run('node', S('qa.mjs'), plain, out, '--lite', '--quick', '--only', '管线编辑,分别导出,分享文件'); assert.equal(r.code, 0, r.out);
  const files = fs.readdirSync(path.join(out, 'downloads'));
  assert.equal(files.filter(f => f.endsWith('.dxf')).length, 5, files.join()); assert.ok(files.some(f => f.endsWith('-分享.html')), files.join());
});
test('qa.mjs：没有显卡也能跑完漫游组', () => {
  const r = runFor(25, 'node', S('qa.mjs'), auto, path.join(td, 'walk'), '--lite', '--quick', '--only', 'walk'); assert.equal(r.code, 0, r.out);
  console.log(r.out);  // 每一步的耗时：软件渲染的速度在不同机器上差很多
  // 渲染超时会记成 SKIP（未验证）而不算失败：这里要求每一步都真的通过
  assert.doesNotMatch(r.out, /^SKIP/m, r.out); assert.match(r.out, /6 \/ 6 通过/, r.out);
});
