import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM} from 'jsdom';

const source=await readFile(new URL('../dist/live.js',import.meta.url),'utf8');
const esc=value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const start=source.indexOf('const overdue=');
const end=source.indexOf('const heading=',start);
const helpers=new Function('esc','fmt',`let data={routines:{timezone:'America/Sao_Paulo'}};${source.slice(start,end)}return {stateLabel,routineBadge,profileMatches,routineHistory};`)(esc,value=>value||'Não informado');

test('terminal and inconsistent schedules never appear active',()=>{
 for(const [state,label] of [['cancelled','Cancelada'],['completed','Concluída'],['inconsistent','Estado inconsistente'],['error','Erro no agendamento']]){
  const doc=new JSDOM(helpers.routineBadge({state,enabled:true})).window.document;
  assert.match(doc.body.textContent,new RegExp(label));
  assert.equal(doc.querySelector('.badge-green'),null);
 }
 assert.equal(helpers.stateLabel({state:'unexpected',enabled:true}),'Estado não confirmado');
});

test('profile readback accepts only the selected profile',()=>{
 assert.equal(helpers.profileMatches({profile_id:'expert'},'default'),false);
 assert.equal(helpers.profileMatches({},'expert'),false);
 assert.equal(helpers.profileMatches({profile_id:'expert'},'expert'),true);
 assert.equal(helpers.profileMatches({},'default'),true);
});

test('native send status does not claim receipt or use a success badge',()=>{
 const html=helpers.routineHistory({history:{coverage:'available',incidents_coverage:'unavailable',executions:[{status:'completed',status_label:'Concluída',delivery_status:'delivered',delivery_label:'Entregue'}]}});
 const doc=new JSDOM(html).window.document;
 assert.match(doc.body.textContent,/Envio registrado pelo Hermes/);
 assert.match(doc.body.textContent,/não confirma recebimento ou leitura/);
 assert.equal([...doc.querySelectorAll('.badge-green')].some(x=>x.textContent.includes('Envio')),false);
 assert.doesNotMatch(doc.body.textContent,/Entregue/);
});

test('partial skill inventory reports unknown activation and filters by native identifier',()=>{
 const a=source.indexOf('function renderProcesses('),b=source.indexOf('function hasPendingActions()',a);
 const dom=new JSDOM('<main></main>'),target=dom.window.document.querySelector('main');
 const make=new Function('content','esc','heading','fmt','readableBody','processUsage',`let data={processes:{coverage:'partial',coverage_label:'Cobertura parcial',processes:[{id:'a',name:'Nome',source_identifier:'special/code',category:'Geral',description:'',sections:[]}]},routines:null};let processQuery='',processCategory='all',selectedProcess='';${source.slice(a,b)}return {renderProcesses,query:v=>{processQuery=v;renderProcessList(content)}};`);
 const panel=make(target,esc,(a,b)=>`<h2>${a}</h2><p>${b}</p>`,x=>x||'—',()=>'',()=>'<p>Sem rotinas</p>');
 panel.renderProcesses();
 assert.match(target.textContent,/Inventário de Skills parcial/);
 assert.match(target.textContent,/Ativação não informada/);
 panel.query('special/code');
 assert.equal(target.querySelectorAll('[data-process]').length,1);
 panel.query('inexistente');
 assert.match(target.textContent,/ausência de resultados não confirma/);
});

test('skills remain readable when the routine source is unavailable',async()=>{
 const a=source.indexOf('async function load(){'),b=source.indexOf('const recoveryKey=',a);
 const make=new Function(`let requestId=0,contextId=0,authScreen='',user={},organizationId='org',agentId='agent',agents=[{id:'agent'}],data=null,error=null,loading=false,routineActions,memoryActions;
 const status={textContent:''},count={textContent:''},refresh={disabled:false},document={querySelector:()=>({textContent:''})};
 const hasPendingActions=()=>false,isCommunications=()=>false,isSaas=()=>true,page=()=> 'processes',agentIdentity=()=>({profileId:'default'}),agentURL=x=>x,render=()=>{},failure=()=> 'indisponível',updateRoutineSnapshot=()=>{},loseSession=()=>{};
 const get=async url=>{if(url==='routines')throw new Error('offline');if(url==='processes')return {profile_id:'default',processes:[{id:'skill'}]};return {profile_id:'default'}};
 ${source.slice(a,b)}return {load,result:()=>({data,error})};`);
 const panel=make();await panel.load();
 assert.equal(panel.result().error,null);
 assert.equal(panel.result().data.routines,null);
 assert.equal(panel.result().data.processes.processes[0].id,'skill');
});
