// Stable defaults keep agents recognizable even before an appearance is saved.
const shirts=['#4e8d88','#a080a8','#c08b57','#6e8cac','#859867','#b77d77','#7b85a9','#ae9a62','#67968b','#9d86a0'];
const skins=['#d5a17d','#c08b69','#e0b899','#a77658','#bd8d72'];
const hairs=['#403b34','#5d4838','#342e2a','#79604b','#453b34'];
export const APPEARANCE_OUTFITS=Object.freeze(['casual','suit','hoodie','polo','jacket','vest','overalls']);
export const APPEARANCE_HAIRSTYLES=Object.freeze(['short','long','bald','curly','bob','ponytail','mohawk']);
export const APPEARANCE_ACCESSORIES=Object.freeze(['none','glasses','sunglasses','headphones']);
export const APPEARANCE_HEADWEAR=Object.freeze(['none','cap','beanie']);
export const APPEARANCE_BEARDS=Object.freeze(['none','stubble','short','full']);
export const DEFAULT_AGENT_APPEARANCES=Object.freeze(shirts.map((shirt,i)=>Object.freeze({
  skin:skins[i%5],hair:hairs[i%5],shirt,pants:i%3===0?'#4e5757':'#565959',
  hairstyle:[1,4,9].includes(i)?'long':'short',accessory:i===0?'glasses':'none',outfit:'casual',headwear:'none',beard:'none',
})));
export function defaultAgentAppearance(index=0){
  const n=Number(index),i=Number.isFinite(n)?((Math.trunc(n)%10)+10)%10:0;
  return {...DEFAULT_AGENT_APPEARANCES[i]};
}
export function normalizeAgentAppearance(value,index=0){
  const defaults=defaultAgentAppearance(index), input=value&&typeof value==='object'&&!Array.isArray(value)?value:{};
  const result={};
  for(const key of ['skin','hair','shirt','pants']) result[key]=typeof input[key]==='string'&&/^#[0-9a-fA-F]{6}$/.test(input[key])?input[key].toLowerCase():defaults[key];
  result.hairstyle=APPEARANCE_HAIRSTYLES.includes(input.hairstyle)?input.hairstyle:defaults.hairstyle;
  result.accessory=APPEARANCE_ACCESSORIES.includes(input.accessory)?input.accessory:defaults.accessory;
  result.outfit=APPEARANCE_OUTFITS.includes(input.outfit)?input.outfit:defaults.outfit;
  result.headwear=APPEARANCE_HEADWEAR.includes(input.headwear)?input.headwear:defaults.headwear;
  result.beard=APPEARANCE_BEARDS.includes(input.beard)?input.beard:defaults.beard;
  return result;
}
export function randomAgentAppearance(previous,rng=Math.random){
  const pick=values=>{const n=Number(rng());return values[Math.max(0,Math.min(values.length-1,Math.floor((Number.isFinite(n)?n:0)*values.length)))];};
  const result={skin:pick(skins),hair:pick(hairs),shirt:pick(shirts),pants:pick(['#4e5757','#565959','#323d50','#6d6158','#293c38']),hairstyle:pick(APPEARANCE_HAIRSTYLES),accessory:pick(APPEARANCE_ACCESSORIES),outfit:pick(APPEARANCE_OUTFITS),headwear:pick(APPEARANCE_HEADWEAR),beard:pick(APPEARANCE_BEARDS)};
  if(previous&&JSON.stringify(result)===JSON.stringify(normalizeAgentAppearance(previous)))result.outfit=APPEARANCE_OUTFITS[(APPEARANCE_OUTFITS.indexOf(result.outfit)+1)%APPEARANCE_OUTFITS.length];
  return result;
}
// Returns self-contained SVG markup using only normalized, safe values.
export function renderAgentAppearancePreview(value,index=0,{seated=false}={}){
  const a=normalizeAgentAppearance(value,index);
  const sideLength=a.hairstyle==='long'?27:a.hairstyle==='bob'?22:7;
  let hair=a.hairstyle==='bald'?'':`<path fill="${a.hair}" d="M25 20h30v8H25zM25 27h3v${sideLength}h-3zm27 0h3v${sideLength}h-3z"/>`;
  if(a.headwear==='none'&&a.hairstyle==='curly')hair+=`<path fill="${a.hair}" d="m24 23 2-8 7-2 7 3 7-3 7 2 2 8-7 2-9-2-9 2z"/>`;
  if(a.headwear==='none'&&a.hairstyle==='mohawk')hair+=`<path fill="${a.hair}" d="M37 10h6v15h-6z"/>`;
  const rearHair=a.hairstyle==='ponytail'?`<path fill="${a.hair}" d="M51 27h7v25h-7z"/>`:'';
  const bandTop=a.headwear==='beanie'||a.hairstyle==='mohawk'&&a.headwear==='none'?7:a.headwear==='cap'?13:a.hairstyle==='curly'?10:a.hairstyle==='bald'?20:17;
  const glasses=['glasses','sunglasses'].includes(a.accessory)?`<g fill="${a.accessory==='sunglasses'?'#293b40':'none'}" stroke="#454744" stroke-width="2"><rect x="29" y="33" width="9" height="7" rx="1"/><rect x="42" y="33" width="9" height="7" rx="1"/><path d="M38 36h4"/></g>`:a.accessory==='headphones'?`<path fill="none" stroke="#454744" stroke-width="3" d="M22 34V${bandTop}h36v${34-bandTop}"/><path fill="#454744" d="M20 30h5v14h-5zm35 0h5v14h-5z"/>`:'';
  const outfits={
    casual:'',
    suit:'<path fill="#ebe9df" d="M34 51h12l-6 15z"/><path fill="#3d4549" d="M39 52h2l2 11-3 4-3-4z"/><path fill="none" stroke="#e6ded1" stroke-width="1.5" d="m27 52 8 11 5 4m13-15-8 11-5 4"/>',
    hoodie:'<path fill="none" stroke="#e6ded1" stroke-width="2" d="M28 52q12 10 24 0M36 55v7m8-7v7"/><path fill="none" stroke="#e6ded1" stroke-width="1.5" d="M31 66h18v5H31z"/>',
    polo:'<path fill="#ebe9df" d="m32 50 8 4-5 5-5-7m18-2-8 4 5 5 5-7"/><path stroke="#ebe9df" stroke-width="2" d="M40 54v10"/><circle cx="40" cy="59" r=".8" fill="#454744"/>',
    jacket:'<path fill="#ebe9df" d="M35 51h10v22H35z"/><path fill="none" stroke="#e6ded1" stroke-width="2" d="m32 51 5 10m11-10-5 10"/><path stroke="#454744" d="M40 61v12m-13-7h6m14 0h6"/>',
    vest:'<path fill="#ebe9df" d="M22 53h7l-3 16h-7zm29 0h7l3 16h-7zM33 50h14l-7 12z"/><path stroke="#d9d2c4" d="m33 51 7 12 7-12"/><g fill="#e6ded1"><circle cx="40" cy="65" r="1"/><circle cx="40" cy="69" r="1"/></g>',
    overalls:`<path fill="${a.pants}" d="M27 60h26v14H27zm3-10h4v13h-4zm16 0h4v13h-4z"/><path fill="none" stroke="#e6ded1" d="M34 63h12v6H34z"/><g fill="#e6ded1"><circle cx="32" cy="60" r="1.2"/><circle cx="48" cy="60" r="1.2"/></g>`,
  };
  const beard=a.beard==='none'?'':`<path fill="${a.hair}" d="M28 40h3v9h-3zm21 0h3v9h-3zM30 49h20v${a.beard==='full'?9:a.beard==='short'?5:2}H30z"/>${a.beard==='stubble'?'':`<path fill="${a.hair}" d="M34 43h12v2H34z"/>`}`;
  const hat=a.headwear==='cap'?`<path fill="${a.shirt}" d="M23 17h34v9H23zm-3 9h37v3H20z"/>`:a.headwear==='beanie'?`<path fill="${a.shirt}" d="M24 13h32v12H24zm-2 11h36v5H22z"/>`:'';
  const legs=seated?`<path fill="#737a74" d="M20 64h40v18H20zM24 81h32v4H24z"/><path fill="${a.pants}" d="M25 72h15v9H30v9H20V78zm15 0h15l5 6v12H50v-9H40z"/><path fill="#454744" d="M18 89h13v5H18zm31 0h13v5H49z"/>`:`<path fill="${a.pants}" d="M27 71h12v23H27zm14 0h12v23H41z"/>`;
  const arms=seated?`<path fill="${a.shirt}" d="M25 54l-8 13 8 7 10-6-4-5-6 3 5-8zm30 0 8 13-8 7-10-6 4-5 6 3-5-8z"/><path fill="${a.skin}" d="M30 64h7v6h-7zm13 0h7v6h-7z"/>`:'';
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 100" aria-hidden="true">${legs}<path fill="${a.shirt}" d="M25 51q15-8 30 0l5 23H20z"/>${outfits[a.outfit]}${arms}${rearHair}<rect x="34" y="45" width="12" height="12" fill="${a.skin}"/><rect x="26" y="23" width="28" height="28" rx="1" fill="${a.skin}"/>${hair}${beard}<circle cx="34" cy="36" r="1.5" fill="#3b3833"/><circle cx="46" cy="36" r="1.5" fill="#3b3833"/>${hat}${glasses}</svg>`;
}
