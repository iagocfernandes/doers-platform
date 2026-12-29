// What fills the area beside the list must win the cascade, in the order the page loads its styles.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from 'jsdom';

const read=name=>readFileSync(new URL('../dist/'+name,import.meta.url),'utf8');
const sheets=[...read('index.html').matchAll(/href="\/?([\w-]+\.css)/g)].map(found=>found[1]);
const {window}=new JSDOM(sheets.map(name=>`<style>${read(name)}</style>`).join('')+'<div id="stage"></div>');
/** Classes, attributes and tags are all these selectors use; `:is` and `:not` count what is inside once. */
const weight=selector=>{
 let score=0;const flat=selector.replace(/:(?:is|not)\(((?:[^()]|\([^()]*\))*)\)/g,(_,inside)=>{score+=Math.max(...inside.split(',').map(weight));return '';}).replace(/::[\w-]+/g,'');
 return score+1000*(flat.match(/\.[\w-]+|\[[^\]]*\]|:[\w-]+/g)||[]).length+(flat.match(/(?:^|[\s>+~])[a-z][\w-]*/g)||[]).length;
};
const parts=text=>{const out=[''];let depth=0;for(const sign of text){if(sign==='('||sign==='[')depth++;if(sign===')'||sign===']')depth--;if(sign===','&&!depth)out.push('');else out.at(-1).length||sign.trim()?out[out.length-1]+=sign:0;}return out;};
/** The display of `node` on a wide desktop, where only the `min-width` rules of the page hold. */
function display(node){
 let best=[-1,''];
 const walk=rules=>{for(const rule of rules){
  if(rule.selectorText){
   const value=rule.style.getPropertyValue('display');if(!value)continue;
   for(const selector of parts(rule.selectorText)){let on=false;try{on=node.matches(selector);}catch{/* Not for this one. */}
    if(on){const score=weight(selector)+(rule.style.getPropertyPriority('display')?1e9:0);if(score>=best[0])best=[score,value];}}
  }else if(rule.media&&/^\(min-width: ?\d+px\)$/.test(rule.media.mediaText))walk(rule.cssRules);
 }};
 for(const sheet of window.document.styleSheets)walk(sheet.cssRules);
 return best[1];
}
function area(classes){
 const stage=window.document.querySelector('#stage');
 stage.innerHTML=`<div class="cv-page"><div class="cv-chat"><div class="oa-hub oa-page ${classes}"><div class="oa-workspace"><section class="cv-list"></section><div class="oa-main"></div><section class="oa-file-document wb-pane"><div class="cv-grip"></div></section></div></div></div></div>`;
 return selector=>display(stage.querySelector(selector));
}

test('beside the conversation, both show',()=>{
 for(const place of ['','is-docked','is-list-away']){const shown=area('has-file-document '+place);assert.equal(shown('.oa-main'),'flex',place);assert.equal(shown('.oa-file-document'),'flex',place);}
});
test('enlarged, the conversation leaves its column to what is open',()=>{
 for(const place of ['','is-docked','is-list-away','is-docked is-list-away']){
  const shown=area('has-file-document is-file-focused '+place);
  assert.equal(shown('.oa-main'),'none',place);assert.equal(shown('.cv-grip'),'none',place);assert.equal(shown('.oa-file-document'),'flex',place);
 }
});
