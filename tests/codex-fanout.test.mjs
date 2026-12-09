// Fan-out orchestrator: parsing, scope rules and a full run against a fake Codex binary.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { chmodSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync, mkdirSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { buildPrompt, inScope, main, overlaps, parseArgs, parseTask } from '../scripts/codex-fanout.mjs';

const task = (id, scope, extra = '') => `---\nid: ${id}\ntitle: Tarefa ${id}\nscope:\n${scope.map((s) => `  - ${s}`).join('\n')}\n${extra}---\nFaça ${id}.\n`;

test('parses front matter, defaults the branch and rejects unsafe scope', () => {
  const parsed = parseTask('a.md', task('alpha', ['backend/x.py', 'deploy/tenants/'], 'checks:\n  - npm run check\n'));
  assert.equal(parsed.branch, 'codex/alpha');
  assert.deepEqual(parsed.scope, ['backend/x.py', 'deploy/tenants/']);
  assert.deepEqual(parsed.checks, ['npm run check']);
  assert.equal(parsed.body, 'Faça alpha.');
  assert.throws(() => parseTask('b.md', task('beta', ['../outside'])), /inside the repository/);
  assert.throws(() => parseTask('c.md', task('Bad Id', ['x'])), /lowercase/);
  assert.throws(() => parseTask('d.md', '---\nid: delta\ntitle: D\n---\nsem escopo'), /scope/);
  assert.throws(() => parseArgs([]), /usage/);
  assert.throws(() => parseArgs(['-j', '0', 'a.md']), /jobs/);
});

test('scope matching and overlap detection', () => {
  assert.ok(inScope('deploy/tenants/a.py', ['deploy/tenants/']));
  assert.ok(!inScope('deploy/tenants2/a.py', ['deploy/tenants/']));
  assert.ok(!inScope('backend/x.pyc', ['backend/x.py']));
  const a = parseTask('a', task('aa', ['deploy/tenants/']));
  const b = parseTask('b', task('bb', ['deploy/tenants/bootstrap.py']));
  const c = parseTask('c', task('cc', ['backend/y.py']));
  assert.equal(overlaps([a, b]).length, 1);
  assert.equal(overlaps([a, c]).length, 0);
});

test('the prompt carries the repository rules, the scope and the no-commit rule', () => {
  const prompt = buildPrompt(parseTask('a', task('aa', ['backend/y.py'], 'checks:\n  - npm run check\n')), 'abc123');
  for (const text of ['AGENTS.md', 'backend/y.py', '`npm run check`', 'NÃO faça commit', 'abc123', 'Faça aa.']) assert.ok(prompt.includes(text), text);
});

test('runs tasks in parallel worktrees, commits, flags scope violations and pushes only clean results', async (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'codex-fanout-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const sh = (cwd, ...args) => {
    const r = spawnSync('git', args, { cwd, encoding: 'utf8' });
    assert.equal(r.status, 0, r.stderr);
    return r.stdout.trim();
  };
  const remote = path.join(root, 'remote.git');
  const repo = path.join(root, 'repo');
  sh(root, 'init', '-q', '--bare', remote);
  sh(root, 'init', '-q', '-b', 'main', repo);
  mkdirSync(path.join(repo, 'src'));
  writeFileSync(path.join(repo, 'src', 'base.txt'), 'base\n');
  writeFileSync(path.join(repo, '.gitignore'), '.codex-runs/\n');
  sh(repo, 'add', '.');
  sh(repo, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '-m', 'base');
  sh(repo, 'remote', 'add', 'origin', remote);

  // Fake Codex: behaviour chosen by the task id (worktree folder name).
  const fake = path.join(root, 'fake-codex.mjs');
  writeFileSync(fake, `#!/usr/bin/env node
import { writeFileSync, mkdirSync } from 'node:fs';
import path from 'node:path';
const args = process.argv.slice(2);
const cwd = args[args.indexOf('--cd') + 1];
const report = args[args.indexOf('--output-last-message') + 1];
const id = path.basename(cwd);
if (!args.at(-1).includes('NÃO faça commit')) process.exit(3);
if (args[args.indexOf('--sandbox') + 1] !== 'workspace-write') process.exit(4);
if (!args.includes('--ignore-user-config')) process.exit(5);
if (id === 'fails') process.exit(1);
if (id === 'outside') writeFileSync(path.join(cwd, 'README.md'), 'fora');
if (id !== 'empty') { mkdirSync(path.join(cwd, 'src'), { recursive: true }); writeFileSync(path.join(cwd, 'src', id + '.txt'), id); }
writeFileSync(report, '1. Implementado: src/' + id + '.txt');
`);
  chmodSync(fake, 0o755);
  const tasks = path.join(root, 'tasks');
  mkdirSync(tasks);
  for (const id of ['good', 'outside', 'fails', 'empty']) writeFileSync(path.join(tasks, `${id}.md`), task(id, [`src/${id}.txt`]));

  const cwd = process.cwd();
  process.chdir(repo);
  t.after(() => process.chdir(cwd));
  const code = await main(['-j', '2', '--push', '--worktrees', path.join(root, 'wt'), ...['good', 'outside', 'fails', 'empty'].map((id) => path.join(tasks, `${id}.md`))],
    { CODEX_BIN: fake });
  assert.equal(code, 1, 'any non-ok task makes the run fail');

  const runs = path.join(repo, '.codex-runs');
  const stamp = spawnSync('ls', [runs], { encoding: 'utf8' }).stdout.trim();
  const summary = JSON.parse(readFileSync(path.join(runs, stamp, 'summary.json'), 'utf8'));
  const by = Object.fromEntries(summary.results.map((r) => [r.id, r]));
  assert.equal(by.good.status, 'ok');
  assert.equal(by.good.pushed, true);
  assert.deepEqual(by.good.files, ['src/good.txt']);
  assert.equal(by.outside.status, 'outside_scope');
  assert.deepEqual(by.outside.outside_scope, ['README.md']);
  assert.equal(by.outside.pushed, false);
  assert.equal(by.fails.status, 'codex_failed');
  assert.equal(by.empty.status, 'no_changes');

  assert.match(sh(remote, 'log', '-1', '--format=%B', 'codex/good'), /Tarefa good[\s\S]*Status: ok[\s\S]*Implementado/);
  assert.equal(spawnSync('git', ['rev-parse', '--verify', 'codex/outside'], { cwd: remote }).status !== 0, true, 'out-of-scope branch is not pushed');
  assert.ok(existsSync(path.join(root, 'wt', 'good', 'src', 'good.txt')));
  assert.equal(sh(repo, 'status', '--porcelain'), '', 'the main checkout stays clean');

  await assert.rejects(main(['--worktrees', path.join(root, 'wt2'), path.join(tasks, 'good.md')], { CODEX_BIN: fake }), /already exists/);
});
