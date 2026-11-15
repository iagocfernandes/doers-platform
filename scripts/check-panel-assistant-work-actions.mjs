// Reviewable work proposals use the same authenticated mutation path as direct edits.
import {spawnSync} from 'node:child_process';
const result=spawnSync(process.execPath,['--test','tests/panel-assistant-actions.test.mjs','tests/panel-assistant-work-actions.dom.test.mjs'],{cwd:new URL('..',import.meta.url),stdio:'inherit',env:process.env});
process.exitCode=result.status??1;
