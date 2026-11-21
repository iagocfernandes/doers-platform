// Stable defaults keep agents recognizable even before an appearance is saved.
const shirts=['#4e8d88','#a080a8','#c08b57','#6e8cac','#859867','#b77d77','#7b85a9','#ae9a62','#67968b','#9d86a0'];
const skins=['#d5a17d','#c08b69','#e0b899','#a77658','#bd8d72'];
const hairs=['#403b34','#5d4838','#342e2a','#79604b','#453b34'];
const legacyOutfits=Object.freeze(['casual','suit','hoodie','polo','jacket','vest','overalls']);
const legacyHairstyles=Object.freeze(['short','long','bald','curly','bob','ponytail','mohawk']);
export const APPEARANCE_OUTFITS=Object.freeze([...legacyOutfits,'dress','blazer','cardigan','skirt','scrubs']);
export const APPEARANCE_HAIRSTYLES=Object.freeze([...legacyHairstyles,'bun','braids','waves']);
export const APPEARANCE_ACCESSORIES=Object.freeze(['none','glasses','sunglasses','headphones']);
export const APPEARANCE_HEADWEAR=Object.freeze(['none','cap','beanie']);
export const APPEARANCE_BEARDS=Object.freeze(['none','stubble','short','full']);
export const APPEARANCE_GENDERS=Object.freeze(['classic','feminine','masculine','neutral']);
export const APPEARANCE_MAKEUP=Object.freeze(['none','blush','lipstick','eyeliner']);
export const APPEARANCE_JEWELRY=Object.freeze(['none','studs','hoops','necklace']);
export const APPEARANCE_COLORS=Object.freeze(['skin','hair','shirt','pants']);
export const LEGACY_APPEARANCE_OPTIONS=Object.freeze({
  hairstyle:legacyHairstyles,accessory:APPEARANCE_ACCESSORIES,outfit:legacyOutfits,headwear:APPEARANCE_HEADWEAR,beard:APPEARANCE_BEARDS,
});
export const APPEARANCE_OPTIONS=Object.freeze({...LEGACY_APPEARANCE_OPTIONS,
  hairstyle:APPEARANCE_HAIRSTYLES,outfit:APPEARANCE_OUTFITS,gender:APPEARANCE_GENDERS,makeup:APPEARANCE_MAKEUP,jewelry:APPEARANCE_JEWELRY,
});
export const DEFAULT_AGENT_APPEARANCES=Object.freeze(shirts.map((shirt,i)=>Object.freeze({
  skin:skins[i%5],hair:hairs[i%5],shirt,pants:i%3===0?'#4e5757':'#565959',
  hairstyle:[1,4,9].includes(i)?'long':'short',accessory:i===0?'glasses':'none',outfit:'casual',headwear:'none',beard:'none',
  gender:'classic',makeup:'none',jewelry:'none',
})));
export function defaultAgentAppearance(index=0){
  const n=Number(index),i=Number.isFinite(n)?((Math.trunc(n)%10)+10)%10:0;
  return {...DEFAULT_AGENT_APPEARANCES[i]};
}
export function normalizeAgentAppearance(value,index=0){
  const defaults=defaultAgentAppearance(index), input=value&&typeof value==='object'&&!Array.isArray(value)?value:{};
  const result={};
  for(const key of APPEARANCE_COLORS) result[key]=typeof input[key]==='string'&&/^#[0-9a-fA-F]{6}$/.test(input[key])?input[key].toLowerCase():defaults[key];
  for(const [key,choices] of Object.entries(APPEARANCE_OPTIONS)) result[key]=choices.includes(input[key])?input[key]:defaults[key];
  return result;
}
export function randomAgentAppearance(previous,rng=Math.random,{legacy=false}={}){
  const pick=values=>{const n=Number(rng());return values[Math.max(0,Math.min(values.length-1,Math.floor((Number.isFinite(n)?n:0)*values.length)))];};
  const options=legacy?LEGACY_APPEARANCE_OPTIONS:APPEARANCE_OPTIONS;
  const colors={skin:pick(skins),hair:pick(hairs),shirt:pick(shirts),pants:pick(['#4e5757','#565959','#323d50','#6d6158','#293c38'])};
  const variants=Object.fromEntries(Object.entries(options).map(([key,choices])=>[key,pick(choices)]));
  const result={...colors,...variants};
  if(legacy)Object.assign(result,{gender:'classic',makeup:'none',jewelry:'none'});
  if(previous&&JSON.stringify(result)===JSON.stringify(normalizeAgentAppearance(previous)))result.outfit=options.outfit[(options.outfit.indexOf(result.outfit)+1)%options.outfit.length];
  return result;
}
// Returns self-contained SVG markup using only normalized, safe values.
export function renderAgentAppearancePreview(value,index=0,{seated=false}={}){
  const a=normalizeAgentAppearance(value,index);
  const sideLength=a.hairstyle==='long'?27:a.hairstyle==='bob'?22:7;
  let hair=a.hairstyle==='bald'?'':`<path fill="${a.hair}" d="M25 20h30v8H25zM25 27h3v${sideLength}h-3zm27 0h3v${sideLength}h-3z"/>`;
  if(a.headwear==='none'&&a.hairstyle==='curly')hair+=`<path fill="${a.hair}" d="m24 23 2-8 7-2 7 3 7-3 7 2 2 8-7 2-9-2-9 2z"/>`;
  if(a.headwear==='none'&&a.hairstyle==='mohawk')hair+=`<path fill="${a.hair}" d="M37 10h6v15h-6z"/>`;
  if(a.hairstyle==='bun'&&a.headwear==='none')hair+=`<circle cx="43" cy="15" r="8" fill="${a.hair}"/><path d="M38 14q4-5 8-2" fill="none" stroke="#fff" stroke-opacity=".22"/>`;
  const rearHair={
    ponytail:`<path fill="${a.hair}" d="M51 27h7v25h-7z"/>`,
    braids:`<path fill="${a.hair}" d="M23 27h7l-1 18-1 10-4 5-5-4 1-11zm27 0h7l3 18 1 11-5 4-4-5-1-10z"/><path fill="none" stroke="#fff" stroke-opacity=".28" stroke-width="1.3" d="m21 41 7 4m-8 1 7 5m-7 0 6 5m33-15-7 4m8 1-7 5m7 0-6 5"/><path stroke="${a.shirt}" stroke-width="2" d="m20 55 7 3m33-3-7 3"/>`,
    waves:`<path fill="${a.hair}" d="M24 22q-7 7-3 15t-2 11q-4 7 4 12l8-3q-7-7-3-12t1-13l4-10zm32 0q7 7 3 15t2 11q4 7-4 12l-8-3q7-7 3-12t-1-13l-4-10z"/><path fill="none" stroke="#fff" stroke-opacity=".22" d="M23 36q4 7 0 13-3 4 1 8m33-21q-4 7 0 13 3 4-1 8"/>`,
  }[a.hairstyle]||'';
  const bandTop=a.headwear==='beanie'?7:a.headwear==='cap'?13:({bun:4,mohawk:7,curly:10,bald:20}[a.hairstyle]??17);
  const glasses=['glasses','sunglasses'].includes(a.accessory)?`<g fill="${a.accessory==='sunglasses'?'#293b40':'none'}" stroke="#454744" stroke-width="2"><rect x="29" y="33" width="9" height="7" rx="1"/><rect x="42" y="33" width="9" height="7" rx="1"/><path d="M38 36h4"/></g>`:a.accessory==='headphones'?`<path fill="none" stroke="#454744" stroke-width="3" d="M22 34V${bandTop}h36v${34-bandTop}"/><path fill="#454744" d="M20 30h5v14h-5zm35 0h5v14h-5z"/>`:'';
  const outfits={
    casual:'',
    suit:'<path fill="#ebe9df" d="M34 51h12l-6 15z"/><path fill="#3d4549" d="M39 52h2l2 11-3 4-3-4z"/><path fill="none" stroke="#e6ded1" stroke-width="1.5" d="m27 52 8 11 5 4m13-15-8 11-5 4"/>',
    hoodie:'<path fill="none" stroke="#e6ded1" stroke-width="2" d="M28 52q12 10 24 0M36 55v7m8-7v7"/><path fill="none" stroke="#e6ded1" stroke-width="1.5" d="M31 66h18v5H31z"/>',
    polo:'<path fill="#ebe9df" d="m32 50 8 4-5 5-5-7m18-2-8 4 5 5 5-7"/><path stroke="#ebe9df" stroke-width="2" d="M40 54v10"/><circle cx="40" cy="59" r=".8" fill="#454744"/>',
    jacket:'<path fill="#ebe9df" d="M35 51h10v22H35z"/><path fill="none" stroke="#e6ded1" stroke-width="2" d="m32 51 5 10m11-10-5 10"/><path stroke="#454744" d="M40 61v12m-13-7h6m14 0h6"/>',
    vest:'<path fill="#ebe9df" d="M22 53h7l-3 16h-7zm29 0h7l3 16h-7zM33 50h14l-7 12z"/><path stroke="#d9d2c4" d="m33 51 7 12 7-12"/><g fill="#e6ded1"><circle cx="40" cy="65" r="1"/><circle cx="40" cy="69" r="1"/></g>',
    overalls:`<path fill="${a.pants}" d="M27 60h26v14H27zm3-10h4v13h-4zm16 0h4v13h-4z"/><path fill="none" stroke="#e6ded1" d="M34 63h12v6H34z"/><g fill="#e6ded1"><circle cx="32" cy="60" r="1.2"/><circle cx="48" cy="60" r="1.2"/></g>`,
    dress:`<path fill="${a.shirt}" d="M29 63h22l12 20H17z"/><path fill="none" stroke="#fff" stroke-opacity=".38" stroke-width="1.4" d="m32 51 8 5 8-5m-15 17-5 12m19-12 5 12"/><path fill="${a.pants}" d="M28 64h24l2 4H26z"/><rect x="38" y="64" width="4" height="4" rx=".7" fill="#e9ce8e"/>`,
    blazer:'<path fill="#ebe9df" d="M34 50h12l-6 17z"/><path fill="none" stroke="#dad5c9" stroke-width="1.5" d="m32 50-3 6 5 2-2 3 8 7m8-18 3 6-5 2 2 3-8 7"/><path fill="#ebe9df" d="m48 62 5-2 2 2v2h-7z"/><path stroke="#454744" d="M40 68v6"/><circle cx="43" cy="70" r="1.2" fill="#e9ce8e"/>',
    cardigan:'<path fill="#f3e8df" d="M32 50h16l-8 12z"/><path fill="none" stroke="#f3e8df" stroke-width="1.6" d="m30 50 10 13 10-13M40 63v11m-15-3h10m10 0h10"/><g fill="#f3e8df"><circle cx="43" cy="65" r=".9"/><circle cx="43" cy="68.5" r=".9"/><circle cx="43" cy="72" r=".9"/></g>',
    skirt:`<path fill="${a.pants}" d="M26 67h28l8 15H18z"/><path fill="none" stroke="#fff" stroke-opacity=".38" stroke-width="1.4" d="M26 69h28m-23 1-4 10m10-10-2 10m8-10 2 10m4-10 4 10"/>`,
    scrubs:'<path fill="none" stroke="#e2e9e6" stroke-width="1.5" d="m32 50 8 10 8-10m-16 15v7h-7v-7zm23 0v7h-7v-7z"/><path fill="#e2e9e6" d="M46 57h7v1.5h-7z"/>',
  };
  const beard=a.beard==='none'?'':`<path fill="${a.hair}" d="M28 40h3v9h-3zm21 0h3v9h-3zM30 49h20v${a.beard==='full'?9:a.beard==='short'?5:2}H30z"/>${a.beard==='stubble'?'':`<path fill="${a.hair}" d="M34 43h12v2H34z"/>`}`;
  const hat=a.headwear==='cap'?`<path fill="${a.shirt}" d="M23 17h34v9H23zm-3 9h37v3H20z"/>`:a.headwear==='beanie'?`<path fill="${a.shirt}" d="M24 13h32v12H24zm-2 11h36v5H22z"/>`:'';
  const flared=a.outfit==='dress'||a.outfit==='skirt';
  const legs=seated?`<path fill="#737a74" d="M20 64h40v18H20zM24 81h32v4H24z"/><path fill="${flared?a.skin:a.pants}" d="M25 72h15v9H30v9H20V78zm15 0h15l5 6v12H50v-9H40z"/><path fill="#454744" d="M18 89h13v5H18zm31 0h13v5H49z"/>`:flared?`<path fill="${a.skin}" d="M29 78h9v14h-9zm13 0h9v14h-9z"/><path fill="#454744" d="M27 90h11v4H27zm15 0h11v4H42z"/>`:`<path fill="${a.pants}" d="M27 71h12v23H27zm14 0h12v23H41z"/>`;
  const arms=seated?`<path fill="${a.shirt}" d="M25 54l-8 13 8 7 10-6-4-5-6 3 5-8zm30 0 8 13-8 7-10-6 4-5 6 3-5-8z"/><path fill="${a.skin}" d="M30 64h7v6h-7zm13 0h7v6h-7z"/>`:'';
  const torso={
    classic:'M25 51q15-8 30 0l5 23H20z',
    feminine:'M29 51q11-8 22 0l5 5-5 10 4 8H25l4-8-5-10z',
    masculine:'M23 51q17-8 34 0l5 5-6 18H24l-6-18z',
    neutral:'M26 51q14-8 28 0l4 5-4 18H26l-4-18z',
  }[a.gender];
  const head={
    feminine:'M26 24q14-4 28 0v13q-2 10-10 14h-8q-8-4-10-14z',
    masculine:'M25 24h30v20l-4 7H29l-4-7z',
    neutral:'M26 24h28v18l-6 9H32l-6-9z',
  }[a.gender];
  const face=head?`<path fill="${a.skin}" d="${head}"/>`:`<rect x="26" y="23" width="28" height="28" rx="1" fill="${a.skin}"/>`;
  const makeup={
    blush:'<g fill="#d66d7c" opacity=".8"><ellipse cx="31" cy="41" rx="3.8" ry="1.9"/><ellipse cx="49" cy="41" rx="3.8" ry="1.9"/></g>',
    lipstick:'<path fill="#9d435d" d="m35.5 45 3.1-1.8 1.4.6 1.4-.6 3.1 1.8q-4.5 4.5-9 0z"/><path d="M38.3 45.9h3.4" stroke="#e294a4" stroke-width=".6"/>',
    eyeliner:'<path fill="none" stroke="#362832" stroke-width="1.35" stroke-linecap="round" d="M31 33l1 1.5q2-1.2 4 .1m8 0q2-1.3 4-.1l1-1.5"/>',
  }[a.makeup]||'';
  const jewelry={
    studs:`<g fill="${a.skin}"><circle cx="25" cy="42" r="2.5"/><circle cx="55" cy="42" r="2.5"/></g><g fill="#f0ce83"><circle cx="24.5" cy="43" r="1.45"/><circle cx="55.5" cy="43" r="1.45"/></g>`,
    hoops:`<g fill="${a.skin}"><circle cx="25" cy="42" r="2.5"/><circle cx="55" cy="42" r="2.5"/></g><g fill="none" stroke="#e1b65c" stroke-width="1.55"><ellipse cx="24" cy="46" rx="2.1" ry="3.5"/><ellipse cx="56" cy="46" rx="2.1" ry="3.5"/></g>`,
    necklace:'<path fill="none" stroke="#e1b65c" stroke-width="1.4" d="M34 53q6 10 12 0"/><path fill="#f0ce83" d="m40 57 2 2.5-2 2.5-2-2.5z"/>',
  }[a.jewelry]||'';
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 100" aria-hidden="true">${legs}<path fill="${a.shirt}" d="${torso}"/>${outfits[a.outfit]}${arms}${rearHair}<rect x="34" y="45" width="12" height="12" fill="${a.skin}"/>${face}${hair}${beard}${makeup}<circle cx="34" cy="36" r="1.5" fill="#3b3833"/><circle cx="46" cy="36" r="1.5" fill="#3b3833"/>${hat}${glasses}${jewelry}</svg>`;
}
