import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {mountOrganizationSettings} from '../dist/organization-settings.js';
import {isOrganizationLogo,prepareOrganizationLogo,renderOrganizationMark} from '../dist/organization-logo.js';

const dom = new JSDOM('<main></main>', {url: 'https://panel.test'});
globalThis.document = dom.window.document;
const host = document.querySelector('main');
const org = {id: 'id-1', name: 'Antigo', role: 'owner'};
const calls = [];
let saved;
const dispose = mountOrganizationSettings(host, {organization: org,
  request: async (url, options) => {calls.push({url, options}); return {organization: {...org, name: options.body.name}}},
  onSaved: result => {saved = result}});
const input = host.querySelector('input[type=text]');
input.value = '  Novo  ';
host.querySelector('.organization-name-settings').dispatchEvent(new dom.window.Event('submit', {bubbles: true, cancelable: true}));
await new Promise(resolve => setTimeout(resolve, 0));
assert.equal(calls[0].url, '/api/organizations/id-1');
assert.deepEqual(calls[0].options.body, {name: 'Novo', expected_name: 'Antigo'});
assert.equal(saved.name, 'Novo');
assert.equal(host.querySelector('.organization-name-settings [role=status]').textContent, 'Nome salvo.');
dispose();
assert.equal(host.children.length, 0);
mountOrganizationSettings(host, {organization: {...org, role: 'viewer'}, request: () => {throw new Error('denied')}});
assert.equal(host.children.length, 0);

const png = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLttAAAAABJRU5ErkJggg==';
assert(isOrganizationLogo(png));
for (const hostile of ['https://tracker.example/image.png','data:image/svg+xml,<svg onload="x()"/>',png+'" onload="x()']) {
  assert(!isOrganizationLogo(hostile));
  assert(!renderOrganizationMark({name:'Doers',logo_data_url:hostile}).includes(hostile));
}
assert.match(renderOrganizationMark({name:'Doers',logo_data_url:png}),/workspace-logo/);
assert.match(renderOrganizationMark({name:'Doers'}),/workspace-mascot/);
assert.equal(renderOrganizationMark({name:'Acme'}),'A');
await assert.rejects(prepareOrganizationLogo(new dom.window.File(['<svg/>'],'x.svg',{type:'image/svg+xml'})),/PNG, JPG ou WebP/);
await assert.rejects(prepareOrganizationLogo({type:'image/png',size:5*1024*1024+1}),/5 MB/);

// Exercise file reading/preparation and saving independently from canvas support in jsdom.
class FakeImage {
  naturalWidth=320;naturalHeight=160;
  set src(value){queueMicrotask(()=>this.onload())}
}
dom.window.Image=FakeImage;
let draw;
dom.window.HTMLCanvasElement.prototype.getContext=function(){return {drawImage(...args){draw=args.slice(1)}}};
dom.window.HTMLCanvasElement.prototype.toDataURL=()=>png;
assert.equal(await prepareOrganizationLogo(new dom.window.File(['photo'],'photo.jpg',{type:'image/jpeg'})),png);
assert.deepEqual(draw,[0,32,128,64],'fit the whole photo without stretching or cropping');

const submit = selector => host.querySelector(selector).dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));
const tick = () => new Promise(resolve=>setTimeout(resolve,10));
let fail = false, version = '11111111-1111-4111-8111-111111111111';
const logoCalls=[];
let photoSaved;
const cleanup=mountOrganizationSettings(host,{organization:{...org,logo_data_url:png,logo_version:version},
  request:async(url,options)=>{
    logoCalls.push({url,options});if(fail)throw Error('Conexão indisponível. Tente novamente.');
    return {organization:{...org,logo_data_url:options.body.logo_data_url,logo_version:'22222222-2222-4222-8222-222222222222'}};
  },onSaved:value=>{photoSaved=value}});
const statusPhoto=()=>host.querySelector('[data-photo-status]').textContent;
host.querySelector('[data-photo-remove]').click();
assert.equal(host.querySelector('[data-photo-save]').disabled,false);
host.querySelector('[data-photo-cancel]').click();
assert.equal(host.querySelector('.organization-photo-preview img').src,png);
assert.equal(logoCalls.length,0,'remove and cancel only change the draft');
host.querySelector('[data-photo-remove]').click();fail=true;submit('.organization-photo-settings');await tick();
assert.match(statusPhoto(),/indisponível/);assert.equal(host.querySelector('[data-photo-save]').disabled,false);
fail=false;submit('.organization-photo-settings');await tick();
assert.equal(logoCalls[1].url,'/api/organizations/id-1/logo');
assert.deepEqual(logoCalls[1].options.body,{logo_data_url:null,expected_logo_version:version});
assert.equal(photoSaved.logo_data_url,null);assert.match(statusPhoto(),/Foto removida/);
const fileInput=host.querySelector('input[type=file]');
Object.defineProperty(fileInput,'files',{configurable:true,value:[new dom.window.File(['photo'],'photo.jpg',{type:'image/jpeg'})]});
fileInput.dispatchEvent(new dom.window.Event('change',{bubbles:true}));
await tick();await tick();assert.match(statusPhoto(),/Confira a prévia/);
submit('.organization-photo-settings');await tick();
assert.deepEqual(logoCalls[2].options.body,{logo_data_url:png,expected_logo_version:'22222222-2222-4222-8222-222222222222'});
assert.equal(photoSaved.logo_data_url,png);assert.equal(statusPhoto(),'Foto salva.');cleanup();

let resolveRequest, lateSaved=false;
const cleanupLate=mountOrganizationSettings(host,{organization:{...org,logo_data_url:png},
  request:()=>new Promise(resolve=>{resolveRequest=resolve}),onSaved:()=>{lateSaved=true}});
host.querySelector('[data-photo-remove]').click();submit('.organization-photo-settings');cleanupLate();
resolveRequest({organization:{...org,logo_data_url:null,logo_version:version}});await tick();
assert.equal(lateSaved,false,'a response after switching organizations cannot update the new context');
assert.equal(host.children.length,0);
console.log('organization settings DOM: name, photo preview/save/remove/cancel/retry, safe PNG rendering and stale responses OK');
