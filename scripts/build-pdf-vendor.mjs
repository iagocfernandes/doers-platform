// Copia o leitor de PDF da versão travada no package-lock para dist/vendor/pdf. O painel só o carrega quando alguém abre um PDF.
import {copyFileSync, mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const from = name => fileURLToPath(new URL(`../node_modules/pdfjs-dist/${name}`, import.meta.url));
const to = name => fileURLToPath(new URL(`../dist/vendor/pdf/${name}`, import.meta.url));
mkdirSync(to(''), {recursive: true});
// A versão "legacy" também atende navegadores de um ou dois anos atrás.
copyFileSync(from('legacy/build/pdf.min.mjs'), to('pdf.js'));
copyFileSync(from('legacy/build/pdf.worker.min.mjs'), to('pdf.worker.js'));
// Imagens de documentos digitalizados (JBIG2 e JPEG 2000) e perfis de cor.
for (const name of ['jbig2.wasm', 'openjpeg.wasm', 'qcms_bg.wasm']) copyFileSync(from(`wasm/${name}`), to(name));
const licenses = ['LICENSE', 'wasm/LICENSE_JBIG2', 'wasm/LICENSE_PDFJS_JBIG2', 'wasm/LICENSE_OPENJPEG', 'wasm/LICENSE_PDFJS_OPENJPEG', 'wasm/LICENSE_QCMS', 'wasm/LICENSE_PDFJS_QCMS'];
writeFileSync(to('LICENSE.txt'), licenses.map(name => `${name}\n\n${readFileSync(from(name), 'utf8')}`).join('\n\n'));
