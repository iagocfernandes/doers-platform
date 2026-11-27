import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM} from 'jsdom';

const source=await readFile(new URL('../dist/live.js',import.meta.url),'utf8');
const start=source.indexOf('const historyCoverage=');
const end=source.indexOf('const heading=',start);
const esc=value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const detail=(label,value)=>`<div class="live-detail"><dt>${label}</dt><dd>${esc(value??'Não informado')}</dd></div>`;
const renderer=new Function('esc','fmt','detail',`let data={routines:{timezone:'America/Sao_Paulo'}};${source.slice(start,end)}return routineHistory;`)(esc,value=>`data:${value}`,detail);
const render=value=>new JSDOM(renderer(value)).window.document;

test('routine history renders bounded public execution and incident evidence in the configured timezone',()=>{
 const doc=render({incidents_coverage:'available',incidents_truncated:true,incidents:[{state:'detected',state_label:'Detectado',failure_type:'timeout',first_seen_at:'first',last_seen_at:'last',content:'PRIVATE'}],history:{coverage:'available',truncated:true,
  executions:[{claimed_at:'claimed',started_at:'started',finished_at:'finished',status:'completed',status_label:'Concluída',delivery_status:'delivered',delivery_label:'Entregue',content:'PRIVATE'}],
  }});
 assert.equal(doc.querySelectorAll('.live-history-list li').length,2);
 assert.match(doc.body.textContent,/Assumida/);
 assert.match(doc.body.textContent,/data:claimed/);
 assert.match(doc.body.textContent,/America\/Sao_Paulo/);
 assert.match(doc.body.textContent,/parte mais recente/);
 assert.match(doc.body.textContent,/incidentes pode estar incompleta/);
 assert.equal(doc.body.textContent.includes('PRIVATE'),false);
 assert.equal(doc.querySelector('.badge-green')?.textContent,'Concluída');
});

test('unavailable history stays distinct from a confirmed empty history and incident coverage is independent',()=>{
 let doc=render({incidents_coverage:'available',incidents:[],history:{coverage:'unavailable',executions:[]}});
 assert.match(doc.body.textContent,/Histórico de execuções indisponível/);
 assert.match(doc.body.textContent,/Nenhum incidente registrado/);
 assert.equal(doc.body.textContent.includes('Nenhuma execução registrada'),false);
 doc=render({incidents_coverage:'unavailable',incidents:[],history:{coverage:'available',executions:[]}});
 assert.match(doc.body.textContent,/Nenhuma execução registrada/);
 assert.match(doc.body.textContent,/Histórico de incidentes indisponível/);
});
