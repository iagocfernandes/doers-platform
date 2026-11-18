// Uses the repository's pinned jsdom; DOERS_UI_DOM_MODULE may select the installed lockfile module.
import {spawnSync} from 'node:child_process';
const result=spawnSync(process.execPath,['--test','tests/panel-assistant.dom.test.mjs','tests/supabase-mcp.dom.test.mjs'],{cwd:new URL('..',import.meta.url),stdio:'inherit',env:process.env});
process.exitCode=result.status ?? 1;
