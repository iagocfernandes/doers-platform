// Roda `node --check` em todos os dist/*.js e nos arquivos de src/ e dist/vendor/ listados abaixo.
import { spawnSync } from 'node:child_process';
import { readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const files = [
  ...readdirSync(new URL('../dist/', import.meta.url))
    .filter((name) => name.endsWith('.js'))
    .sort()
    .map((name) => `dist/${name}`),
  'src/task-page-editor.js',
  'dist/vendor/task-page-editor.js',
];
const failed = files.filter(
  (file) => spawnSync(process.execPath, ['--check', file], { cwd: root, stdio: 'inherit' }).status !== 0,
);
if (failed.length) {
  console.error(`node --check falhou em ${failed.length} arquivo(s): ${failed.join(', ')}`);
  process.exit(1);
}
console.log(`node --check: ${files.length} arquivos sem erro.`);
