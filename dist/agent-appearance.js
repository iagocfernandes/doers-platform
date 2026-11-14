// Stable defaults keep agents recognizable even before an appearance is saved.
const shirts=['#4e8d88','#a080a8','#c08b57','#6e8cac','#859867','#b77d77','#7b85a9','#ae9a62','#67968b','#9d86a0'];
const skins=['#d5a17d','#c08b69','#e0b899','#a77658','#bd8d72'];
const hairs=['#403b34','#5d4838','#342e2a','#79604b','#453b34'];
export const APPEARANCE_OUTFITS=Object.freeze(['casual','suit','hoodie']);
export const DEFAULT_AGENT_APPEARANCES=Object.freeze(shirts.map((shirt,i)=>Object.freeze({
  skin:skins[i%5],hair:hairs[i%5],shirt,pants:i%3===0?'#4e5757':'#565959',
  hairstyle:[1,4,9].includes(i)?'long':'short',accessory:i===0?'glasses':'none',outfit:'casual',
})));
export function defaultAgentAppearance(index=0){
  const n=Number(index),i=Number.isFinite(n)?((Math.trunc(n)%10)+10)%10:0;
  return {...DEFAULT_AGENT_APPEARANCES[i]};
}
export function normalizeAgentAppearance(value,index=0){
  const defaults=defaultAgentAppearance(index), input=value&&typeof value==='object'&&!Array.isArray(value)?value:{};
  const result={};
  for(const key of ['skin','hair','shirt','pants']) result[key]=typeof input[key]==='string'&&/^#[0-9a-fA-F]{6}$/.test(input[key])?input[key].toLowerCase():defaults[key];
  result.hairstyle=['short','long','bald'].includes(input.hairstyle)?input.hairstyle:defaults.hairstyle;
  result.accessory=['none','glasses'].includes(input.accessory)?input.accessory:defaults.accessory;
  result.outfit=APPEARANCE_OUTFITS.includes(input.outfit)?input.outfit:defaults.outfit;
  return result;
}
export function randomAgentAppearance(previous,rng=Math.random){
  const pick=values=>{const n=Number(rng());return values[Math.max(0,Math.min(values.length-1,Math.floor((Number.isFinite(n)?n:0)*values.length)))];};
  const result={skin:pick(skins),hair:pick(hairs),shirt:pick(shirts),pants:pick(['#4e5757','#565959','#323d50','#6d6158','#293c38']),hairstyle:pick(['short','long','bald']),accessory:pick(['none','glasses']),outfit:pick(APPEARANCE_OUTFITS)};
  if(previous&&JSON.stringify(result)===JSON.stringify(normalizeAgentAppearance(previous)))result.outfit=APPEARANCE_OUTFITS[(APPEARANCE_OUTFITS.indexOf(result.outfit)+1)%APPEARANCE_OUTFITS.length];
  return result;
}
// Returns self-contained SVG markup using only normalized, safe values.
export function renderAgentAppearancePreview(value,index=0){
  const a=normalizeAgentAppearance(value,index);
  const hair=a.hairstyle==='bald'?'':`<path fill="${a.hair}" d="M25 34V26a15 15 0 0 1 30 0v8h-4v-5H29v5z"/>${a.hairstyle==='long'?`<path fill="${a.hair}" d="M25 31h5v23h-5zm25 0h5v23h-5z"/>`:''}`;
  const glasses=a.accessory==='glasses'?'<g fill="none" stroke="#454744" stroke-width="2"><rect x="29" y="33" width="9" height="7" rx="2"/><rect x="42" y="33" width="9" height="7" rx="2"/><path d="M38 36h4"/></g>':'';
  const outfit=a.outfit==='suit'?'<path fill="#ebe9df" d="M34 51h12l-6 15z"/><path fill="#3d4549" d="M39 52h2l2 11-3 4-3-4z"/><path fill="none" stroke="#e6ded1" stroke-width="1.5" d="m27 52 8 11 5 4m13-15-8 11-5 4"/>':a.outfit==='hoodie'?'<path fill="none" stroke="#e6ded1" stroke-width="2" d="M28 52q12 10 24 0M36 55v7m8-7v7"/><path fill="none" stroke="#e6ded1" stroke-width="1.5" d="M31 66h18v5H31z"/>':'';
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 100" aria-hidden="true"><path fill="${a.pants}" d="M27 71h12v23H27zm14 0h12v23H41z"/><path fill="${a.shirt}" d="M25 51q15-8 30 0l5 23H20z"/><rect x="34" y="45" width="12" height="12" fill="${a.skin}"/><rect x="26" y="23" width="28" height="28" rx="9" fill="${a.skin}"/>${hair}${outfit}<circle cx="34" cy="36" r="1.5" fill="#3b3833"/><circle cx="46" cy="36" r="1.5" fill="#3b3833"/>${glasses}</svg>`;
}
