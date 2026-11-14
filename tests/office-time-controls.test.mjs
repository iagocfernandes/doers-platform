import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mountOfficeTimeControls} from '../dist/office-time-controls.js';
import * as pure from '../dist/office-time-controller.js';
import * as legacy from '../dist/office-day-night.js';

const memory = () => {
  const values = new Map();
  return {getItem:key=>values.get(key) || null,setItem:(key,value)=>values.set(key,value)};
};
// Minimal DOM doubles exercise real mount/render/event handlers; browser covers native controls.
class Element extends EventTarget {
  constructor(){super();this.value='14';this.hidden=false;this.children=new Map();}
  querySelector(selector){if(!this.children.has(selector))this.children.set(selector,new Element());return this.children.get(selector);}
  append(node){this.node=node;}
  remove(){this.removed=true;}
}
function withDOM(storage, run){
  const oldDocument=Object.getOwnPropertyDescriptor(globalThis,'document');
  const oldWindow=Object.getOwnPropertyDescriptor(globalThis,'window');
  const document=new EventTarget();document.hidden=false;document.createElement=()=>new Element();
  Object.defineProperty(globalThis,'document',{configurable:true,value:document});
  Object.defineProperty(globalThis,'window',{configurable:true,value:{localStorage:storage}});
  try{return run(new Element());}
  finally{
    if(oldDocument)Object.defineProperty(globalThis,'document',oldDocument);else delete globalThis.document;
    if(oldWindow)Object.defineProperty(globalThis,'window',oldWindow);else delete globalThis.window;
  }
}
function mount(surface){
  const events=[];
  const controls=mountOfficeTimeControls(surface,{onChange:state=>events.push(state)});
  return {controls,events,mode:surface.node.querySelector('.ol-time-mode'),range:surface.node.querySelector('.ol-time-hour'),readout:surface.node.querySelector('.ol-time-readout')};
}
for(const intermediate of ['night','day','auto'])test(`preview 18.5 → ${intermediate} → remount → preview preserves the saved hour`,()=>{
  const storage=memory();
  withDOM(storage,surface=>{
    let ui=mount(surface);
    try{
      ui.mode.value='preview';ui.mode.dispatchEvent(new Event('change'));
      ui.range.value='18.5';ui.range.dispatchEvent(new Event('input'));
      assert.equal(ui.controls.snapshot().hour,18.5);
      ui.mode.value=intermediate;ui.mode.dispatchEvent(new Event('change'));
      assert.deepEqual(JSON.parse(storage.getItem(pure.OFFICE_TIME_KEY)),{version:2,mode:intermediate,hour:18.5});
      ui.controls.destroy();ui=mount(surface);
      assert.equal(ui.mode.value,intermediate);
      assert.equal(ui.range.value,'18.5','restore saved preview, not effective hour or range default');
      ui.mode.value='preview';ui.mode.dispatchEvent(new Event('change'));
      assert.equal(ui.controls.snapshot().hour,18.5);assert.match(ui.readout.textContent,/18:30/);
      assert.deepEqual(JSON.parse(storage.getItem(pure.OFFICE_TIME_KEY)),{version:2,mode:'preview',hour:18.5});
      ui.range.value='7.25';ui.range.dispatchEvent(new Event('input'));
      assert.equal(ui.controls.snapshot().hour,7.25);
    }finally{ui.controls.destroy();}
  });
});
test('invalid or blocked storage still permits local preview changes and cleanup',()=>{
  const corrupt=memory();corrupt.setItem(pure.OFFICE_TIME_KEY,'bad json');
  for(const storage of [corrupt,{getItem(){throw Error('blocked');},setItem(){throw Error('blocked');}}]){
    withDOM(storage,surface=>{
      const ui=mount(surface);
      try{
        assert.equal(ui.mode.value,'auto');assert.equal(ui.range.value,'14');
        ui.mode.value='preview';ui.mode.dispatchEvent(new Event('change'));
        assert.equal(ui.controls.snapshot().hour,14);
        ui.range.value='18.5';ui.range.dispatchEvent(new Event('input'));assert.equal(ui.controls.snapshot().hour,18.5);
      }finally{ui.controls.destroy();}
    });
  }
});
test('original office-day-night exports retain the pure controller API and function identity',()=>{
  for(const key of Object.keys(pure))assert.equal(legacy[key],pure[key],key);
  assert.equal(typeof legacy.sampleOfficeLighting,'function');
  assert.equal(typeof legacy.blendOfficeLighting,'function');
});

test('Brasília is explicit in the controls, summary and automatic readout',()=>{
  withDOM(memory(),surface=>{
    const ui=mount(surface);
    try{
      assert.match(surface.node.innerHTML,/Automático \(Brasília\)/);
      assert.match(surface.node.innerHTML,/America\/Sao_Paulo/);
      assert.equal(surface.node.querySelector('.ol-time-summary').textContent,'Automático (Brasília)');
      assert.match(ui.readout.textContent,/\d{2}:\d{2} BRT · Brasília/);
      ui.mode.value='night';ui.mode.dispatchEvent(new Event('change'));
      assert.equal(ui.readout.textContent,'Noite · 22:00 · prévia');
    }finally{ui.controls.destroy();}
  });
});
