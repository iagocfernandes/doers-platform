import {test} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {mountOfficeTimeControls} from '../dist/office-time-controls.js';

test('real DOM stays untouched and prior manual choices cannot disable automatic lighting',()=>{
 const dom=new JSDOM('<main id="surface"><button>Vista superior</button></main>',{url:'https://fixture.invalid',pretendToBeVisual:true});
 const oldDocument=Object.getOwnPropertyDescriptor(globalThis,'document');
 Object.defineProperty(globalThis,'document',{configurable:true,value:dom.window.document});
 let clock;
 try{
  for(const version of [1,2])dom.window.localStorage.setItem('doers-office-lighting-v'+version,JSON.stringify({version,mode:'night',hour:22}));
  const surface=dom.window.document.querySelector('#surface'),before=surface.innerHTML,events=[];
  clock=mountOfficeTimeControls(surface,{onChange:s=>events.push(s)});
  assert.equal(clock.snapshot().mode,'auto');assert.equal(events[0].mode,'auto');
  assert.equal(surface.innerHTML,before);assert.equal(surface.querySelectorAll('details,select,input,output').length,0);
  clock.setAvailable(false);clock.setAvailable(true);assert.equal(surface.innerHTML,before);
  assert.equal(JSON.parse(dom.window.localStorage.getItem('doers-office-lighting-v2')).mode,'night');
 }finally{clock?.destroy();dom.window.close();if(oldDocument)Object.defineProperty(globalThis,'document',oldDocument);else delete globalThis.document;}
});
