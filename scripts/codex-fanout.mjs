#!/usr/bin/env node
// Run several Codex agents in parallel, one git worktree and branch per task file.
//
//   node scripts/codex-fanout.mjs [options] tasks/batch-01/*.md
//
//   -j, --jobs N        parallel agents (default 3)
//   --base REF          branch point for every task (default: current HEAD)
//   --worktrees DIR     where worktrees go (default: ../<repo>-codex-worktrees)
//   --push              push each finished branch to origin
//   --dry-run           validate and print the plan and prompts; run nothing
//   --codex-arg ARG     extra argument for `codex exec` (repeatable)
//
// The Codex binary is $CODEX_BIN or `codex`. Runs are logged in .codex-runs/<stamp>/.
// `--ignore-user-config` keeps personal MCP servers and settings out of delegated runs;
// pass the model with `--codex-arg -m --codex-arg <model>`.
// The script, not Codex, commits: in Codex's workspace sandbox a worktree's git
// metadata (inside the main .git) is not writable.
import { spawn, spawnSync } from 'node:child_process';
import { createWriteStream, existsSync, mkdirSync, readFileSync, symlinkSync, writeFileSync } from 'node:fs';
import path from 'node:path';

const usage = 'usage: node scripts/codex-fanout.mjs [-j N] [--base REF] [--worktrees DIR] [--push] [--dry-run] [--codex-arg ARG] TASK.md...';

export function parseArgs(argv) {
  const options = { jobs: 3, base: null, worktrees: null, push: false, dryRun: false, codexArgs: [], tasks: [] };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    const value = () => {
      if (i + 1 >= argv.length) throw new Error(`${arg} needs a value`);
      return argv[++i];
    };
    if (arg === '-j' || arg === '--jobs') options.jobs = Number(value());
    else if (arg === '--base') options.base = value();
    else if (arg === '--worktrees') options.worktrees = value();
    else if (arg === '--push') options.push = true;
    else if (arg === '--dry-run') options.dryRun = true;
    else if (arg === '--codex-arg') options.codexArgs.push(value());
    else if (arg.startsWith('-')) throw new Error(`unknown option ${arg}\n${usage}`);
    else options.tasks.push(arg);
  }
  if (!Number.isInteger(options.jobs) || options.jobs < 1 || options.jobs > 12) throw new Error('--jobs must be 1..12');
  if (!options.tasks.length) throw new Error(usage);
  return options;
}

// Front matter is a deliberately small YAML subset: `key: value` and `key:` + `- item` lists.
export function parseTask(file, text) {
  const match = /^---\n([\s\S]*?)\n---\n([\s\S]*)$/.exec(text);
  if (!match) throw new Error(`${file}: missing front matter`);
  const meta = {};
  let list = null;
  for (const raw of match[1].split('\n')) {
    const line = raw.replace(/\s+$/, '');
    if (!line || line.startsWith('#')) continue;
    const item = /^\s+-\s+(.+)$/.exec(line);
    if (item && list) { meta[list].push(item[1].replace(/^['"]|['"]$/g, '')); continue; }
    const pair = /^([a-z_]+):\s*(.*)$/.exec(line);
    if (!pair) throw new Error(`${file}: cannot read front matter line "${line}"`);
    if (pair[2] === '') { meta[pair[1]] = []; list = pair[1]; }
    else { meta[pair[1]] = pair[2].replace(/^['"]|['"]$/g, ''); list = null; }
  }
  for (const key of ['id', 'title']) if (typeof meta[key] !== 'string' || !meta[key]) throw new Error(`${file}: "${key}" is required`);
  if (!/^[a-z0-9][a-z0-9-]{1,47}$/.test(meta.id)) throw new Error(`${file}: id must be lowercase letters, digits and dashes`);
  if (!Array.isArray(meta.scope) || !meta.scope.length) throw new Error(`${file}: "scope" must list the paths this task may change`);
  for (const entry of meta.scope) {
    if (path.isAbsolute(entry) || entry.split('/').includes('..')) throw new Error(`${file}: scope entry "${entry}" must stay inside the repository`);
  }
  return {
    file, id: meta.id, title: meta.title, branch: meta.branch || `codex/${meta.id}`,
    scope: meta.scope, checks: Array.isArray(meta.checks) ? meta.checks : [], body: match[2].trim(),
  };
}

// A scope entry ending in "/" covers a directory; anything else is an exact path.
export function inScope(file, scope) {
  return scope.some((entry) => (entry.endsWith('/') ? file.startsWith(entry) : file === entry));
}

export function overlaps(tasks) {
  const found = [];
  for (let a = 0; a < tasks.length; a++) {
    for (let b = a + 1; b < tasks.length; b++) {
      for (const x of tasks[a].scope) {
        for (const y of tasks[b].scope) {
          if (inScope(x, [y]) || inScope(y, [x]) || x === y) found.push([tasks[a].id, tasks[b].id, x, y]);
        }
      }
    }
  }
  return found;
}

export function buildPrompt(task, base) {
  const checks = task.checks.length ? task.checks.map((c) => `- \`${c}\``).join('\n') : '- (nenhuma verificação específica; rode as do AGENTS.md que couberem)';
  return `Você é um agente de desenvolvimento trabalhando na plataforma Doers, num worktree isolado criado a partir de \`${base}\`.

Antes de começar, leia AGENTS.md e CONTINUE-WITH-STEVE.md. As regras deles valem aqui, em especial:
- um agente é (organização, vínculo Supabase, perfil Hermes); nunca use a raiz como fallback de outro perfil;
- não leia, escreva nem imprima segredos, .env, bindings privados, bancos ou mídias reais;
- nada de envio externo de mensagens, deploy, restart de serviços ou acesso a produção.

Tarefa: ${task.title}

Escopo: altere SOMENTE estes caminhos (outras tarefas rodam em paralelo em outros arquivos):
${task.scope.map((s) => `- ${s}`).join('\n')}
Se precisar mudar algo fora do escopo, não mude: descreva no relatório final.

Verificações antes de terminar:
${checks}

NÃO faça commit nem push: o orquestrador faz o commit depois que você terminar.

Termine com um relatório curto em português com estas seções:
1. O que foi implementado (arquivos).
2. O que foi comprovado (comandos executados e resultado).
3. O que não foi comprovado ou ficou pendente, e por quê.

Especificação da tarefa:

${task.body}
`;
}

function git(cwd, args, check = true) {
  const result = spawnSync('git', args, { cwd, encoding: 'utf8' });
  if (check && result.status !== 0) throw new Error(`git ${args.join(' ')}: ${result.stderr.trim()}`);
  return result;
}

function runCodex(bin, args, logFile) {
  // The log is written as Codex runs, so a long task can be followed while it works.
  return new Promise((resolve) => {
    const log = createWriteStream(logFile);
    const child = spawn(bin, args, { stdio: ['ignore', 'pipe', 'pipe'] });
    child.stdout.pipe(log, { end: false });
    child.stderr.pipe(log, { end: false });
    let settled = false;
    const finish = (code) => { if (!settled) { settled = true; log.end(() => resolve(code ?? 1)); } };
    child.on('error', (error) => { log.write(String(error) + '\n'); finish(1); });
    child.on('close', finish);
  });
}

async function runTask(task, ctx) {
  const worktree = path.join(ctx.worktrees, task.id);
  const report = path.join(ctx.runs, `${task.id}.md`);
  const log = path.join(ctx.runs, `${task.id}.log`);
  const result = { id: task.id, branch: task.branch, worktree, status: 'failed', files: [], outside_scope: [], commit: null, pushed: false };
  try {
    git(ctx.repo, ['worktree', 'add', '-b', task.branch, worktree, ctx.base]);
    // Read-only reuse of installed tooling; node_modules is ignored by git.
    if (existsSync(path.join(ctx.repo, 'node_modules')) && !existsSync(path.join(worktree, 'node_modules'))) {
      symlinkSync(path.join(ctx.repo, 'node_modules'), path.join(worktree, 'node_modules'), 'dir');
    }
    const code = await runCodex(ctx.codexBin, ['exec', '--ignore-user-config', '--sandbox', 'workspace-write', '--cd', worktree, '--output-last-message', report,
      ...ctx.codexArgs, buildPrompt(task, ctx.base)], log);
    result.codex_exit = code;
    git(worktree, ['add', '-A', '--', '.', ':!node_modules']);
    const staged = git(worktree, ['diff', '--cached', '--name-only']).stdout.split('\n').filter(Boolean);
    result.files = staged;
    result.outside_scope = staged.filter((f) => !inScope(f, task.scope));
    if (code !== 0) result.status = 'codex_failed';
    else if (!staged.length) result.status = 'no_changes';
    else if (result.outside_scope.length) result.status = 'outside_scope';
    else result.status = 'ok';
    if (staged.length) {
      const summary = existsSync(report) ? readFileSync(report, 'utf8').trim().slice(0, 4000) : '(sem relatório do Codex)';
      git(worktree, ['-c', 'user.name=Codex (Doers fan-out)', '-c', 'user.email=codex-fanout@users.noreply.github.com',
        'commit', '-q', '-m', `${task.title}\n\nTask: ${task.id} (${task.file})\nStatus: ${result.status}\n\n${summary}`]);
      result.commit = git(worktree, ['rev-parse', 'HEAD']).stdout.trim();
    }
    if (ctx.push && result.status === 'ok') {
      result.pushed = git(worktree, ['push', '-u', 'origin', task.branch], false).status === 0;
      if (!result.pushed) result.status = 'push_failed';
    }
  } catch (error) {
    result.error = String(error.message || error);
  }
  return result;
}

export async function main(argv, env = process.env) {
  const options = parseArgs(argv);
  const repo = git(process.cwd(), ['rev-parse', '--show-toplevel']).stdout.trim();
  const base = options.base || git(repo, ['rev-parse', 'HEAD']).stdout.trim();
  git(repo, ['rev-parse', '--verify', `${base}^{commit}`]);
  const tasks = options.tasks.map((file) => parseTask(file, readFileSync(file, 'utf8')));
  const ids = new Set();
  for (const task of tasks) {
    if (ids.has(task.id)) throw new Error(`duplicate task id ${task.id}`);
    ids.add(task.id);
    if (git(repo, ['rev-parse', '--verify', '--quiet', `refs/heads/${task.branch}`], false).status === 0) {
      throw new Error(`branch ${task.branch} already exists; finish or delete it before running ${task.id} again`);
    }
  }
  const clash = overlaps(tasks);
  if (clash.length) {
    throw new Error('tasks with overlapping scope cannot run in parallel:\n' + clash.map(([a, b, x, y]) => `- ${a} (${x}) × ${b} (${y})`).join('\n'));
  }
  const worktrees = path.resolve(options.worktrees || path.join(path.dirname(repo), `${path.basename(repo)}-codex-worktrees`));
  if (options.dryRun) {
    for (const task of tasks) {
      console.log(`# ${task.id} → ${task.branch} (${path.join(worktrees, task.id)})\n\n${buildPrompt(task, base)}`);
    }
    return 0;
  }
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const runs = path.join(repo, '.codex-runs', stamp);
  mkdirSync(runs, { recursive: true });
  mkdirSync(worktrees, { recursive: true });
  const ctx = { repo, base, worktrees, runs, push: options.push, codexArgs: options.codexArgs, codexBin: env.CODEX_BIN || 'codex' };
  const queue = [...tasks];
  const results = [];
  await Promise.all(Array.from({ length: Math.min(options.jobs, tasks.length) }, async () => {
    while (queue.length) {
      const task = queue.shift();
      console.log(`▶ ${task.id} iniciado`);
      const result = await runTask(task, ctx);
      results.push(result);
      console.log(`■ ${task.id}: ${result.status}${result.error ? ` (${result.error})` : ''}`);
    }
  }));
  results.sort((a, b) => a.id.localeCompare(b.id));
  writeFileSync(path.join(runs, 'summary.json'), JSON.stringify({ base, results }, null, 2));
  console.log(`\nResumo em ${path.relative(repo, path.join(runs, 'summary.json'))}`);
  for (const r of results) {
    console.log(`- ${r.id} [${r.status}] ${r.branch} · ${r.files.length} arquivo(s)${r.outside_scope.length ? ` · fora do escopo: ${r.outside_scope.join(', ')}` : ''}${r.pushed ? ' · enviado' : ''}`);
  }
  return results.every((r) => r.status === 'ok') ? 0 : 1;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  main(process.argv.slice(2)).then((code) => process.exit(code), (error) => {
    console.error(String(error.message || error));
    process.exit(2);
  });
}
