// Stable defaults keep agents recognizable even before an appearance is saved.
const shirts=['#4e8d88','#a080a8','#c08b57','#6e8cac','#859867','#b77d77','#7b85a9','#ae9a62','#67968b','#9d86a0'];
const skins=['#d5a17d','#c08b69','#e0b899','#a77658','#bd8d72'];
const hairs=['#403b34','#5d4838','#342e2a','#79604b','#453b34'];
const legacyOutfits=Object.freeze(['casual','suit','hoodie','polo','jacket','vest','overalls']);
const legacyHairstyles=Object.freeze(['short','long','bald','curly','bob','ponytail','mohawk']);
const styleOutfits=Object.freeze([...legacyOutfits,'dress','blazer','cardigan','skirt','scrubs']);
export const APPEARANCE_OUTFITS=Object.freeze([...styleOutfits,'streetwear','sport','denim','linen','turtleneck','blouse','knit']);
export const APPEARANCE_HAIRSTYLES=Object.freeze([...legacyHairstyles,'bun','braids','waves']);
export const APPEARANCE_ACCESSORIES=Object.freeze(['none','glasses','sunglasses','headphones']);
export const APPEARANCE_HEADWEAR=Object.freeze(['none','cap','beanie']);
export const APPEARANCE_BEARDS=Object.freeze(['none','stubble','short','full']);
export const APPEARANCE_GENDERS=Object.freeze(['classic','feminine']);
export const APPEARANCE_GENDER_ALIASES=Object.freeze(['masculine','neutral']);
export const APPEARANCE_MAKEUP=Object.freeze(['none','blush','lipstick','eyeliner']);
export const APPEARANCE_JEWELRY=Object.freeze(['none','studs','hoops','necklace']);
export const STYLE_APPEARANCE_COLORS=Object.freeze(['skin','hair','shirt','pants']);
export const APPEARANCE_COLORS=Object.freeze([...STYLE_APPEARANCE_COLORS,'shoe_color']);
export const LEGACY_APPEARANCE_OPTIONS=Object.freeze({
  hairstyle:legacyHairstyles,accessory:APPEARANCE_ACCESSORIES,outfit:legacyOutfits,headwear:APPEARANCE_HEADWEAR,beard:APPEARANCE_BEARDS,
});
export const STYLE_APPEARANCE_OPTIONS=Object.freeze({...LEGACY_APPEARANCE_OPTIONS,
  hairstyle:APPEARANCE_HAIRSTYLES,outfit:styleOutfits,gender:APPEARANCE_GENDERS,makeup:APPEARANCE_MAKEUP,jewelry:APPEARANCE_JEWELRY,
});
export const APPEARANCE_OPTIONS=Object.freeze({...STYLE_APPEARANCE_OPTIONS,
  outfit:APPEARANCE_OUTFITS,
  sleeves:Object.freeze(['original','short','long','rolled','sleeveless']),
  arm_accessory:Object.freeze(['none','watch','bracelet','tattoo']),
  bottom:Object.freeze(['original','jeans','chinos','shorts','cargo','leggings']),
  footwear:Object.freeze(['original','sneakers','high_tops','loafers','boots']),
});
export const DEFAULT_AGENT_APPEARANCES=Object.freeze(shirts.map((shirt,i)=>Object.freeze({
  skin:skins[i%5],hair:hairs[i%5],shirt,pants:i%3===0?'#4e5757':'#565959',shoe_color:'#454744',
  hairstyle:[1,4,9].includes(i)?'long':'short',accessory:i===0?'glasses':'none',outfit:'casual',headwear:'none',beard:'none',
  gender:'classic',makeup:'none',jewelry:'none',sleeves:'original',arm_accessory:'none',bottom:'original',footwear:'original',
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
export function wardrobeChoices(key,gender){
  if(key==='beard'&&gender==='feminine')return ['none'];
  if(key==='makeup'&&gender!=='feminine')return ['none'];
  const shared=['casual','hoodie','polo','jacket','overalls','blazer','cardigan','scrubs','streetwear','sport','denim','linen','turtleneck','knit'];
  if(key==='outfit')return [...shared,...(gender==='feminine'?['dress','skirt','blouse']:['suit','vest'])];
  return APPEARANCE_OPTIONS[key];
}
export function randomAgentAppearance(previous,rng=Math.random,{legacy=false,wardrobe=true,gender}={}){
  const pick=values=>{const n=Number(rng());return values[Math.max(0,Math.min(values.length-1,Math.floor((Number.isFinite(n)?n:0)*values.length)))];};
  const options=legacy?LEGACY_APPEARANCE_OPTIONS:wardrobe?APPEARANCE_OPTIONS:STYLE_APPEARANCE_OPTIONS;
  const shape=legacy?'classic':gender||pick(APPEARANCE_GENDERS);
  const choicesFor=(key,choices)=>legacy?choices:choices.filter(value=>wardrobeChoices(key,shape).includes(value));
  const colors={skin:pick(skins),hair:pick(hairs),shirt:pick(shirts),pants:pick(['#4e5757','#565959','#323d50','#6d6158','#293c38'])};
  if(!legacy&&wardrobe)colors.shoe_color=pick(['#454744','#e5dfd1','#141a20','#795641','#7b85a9']);
  const variants=Object.fromEntries(Object.entries(options).map(([key,choices])=>[key,key==='gender'?shape:pick(choicesFor(key,choices))]));
  const result=normalizeAgentAppearance({...colors,...variants});
  if(previous&&JSON.stringify(result)===JSON.stringify(normalizeAgentAppearance(previous))){
    const outfits=choicesFor('outfit',options.outfit);
    result.outfit=outfits[(outfits.indexOf(result.outfit)+1)%outfits.length];
  }
  return result;
}
function previewArms(a,seated){
  const original=seated?`<path fill="${a.shirt}" d="M25 54l-8 13 8 7 10-6-4-5-6 3 5-8zm30 0 8 13-8 7-10-6 4-5 6 3-5-8z"/><path fill="${a.skin}" d="M30 64h7v6h-7zm13 0h7v6h-7z"/>`:'';
  const sleeves={
    short:seated?'M25 54l-6 8 6 4 5-8zm30 0 6 8-6 4-5-8z':'M25 52h-4l-4 10 7 2zm30 0h4l4 10-7 2z',
    long:seated?'M25 54l-8 13 8 7 6-4-3-6-3 2 5-8zm30 0 8 13-8 7-6-4 3-6 3 2-5-8z':'M25 52h-4l-4 25 7 1zm30 0h4l4 25-7 1z',
    rolled:seated?'M25 54l-8 13 5 4 5-4-2-1 5-8zm30 0 8 13-5 4-5-4 2-1-5-8z':'M25 52h-4l-4 17 7 2zm30 0h4l4 17-7 2z',
    sleeveless:'',
  };
  const cuffs=seated?'m18 67 4 4m40-4-4 4':'m17 69 7 1m39-1-7 1';
  const wrists=seated?'m29 65 2 5m20-5-2 5':'m17 76 7 .7m32 0 7-.7';
  const accessory={
    watch:`<path stroke="#282d34" stroke-width="3" d="${wrists}"/><circle cx="${seated?29:21}" cy="${seated?67:76}" r="2" fill="#ced6d9" stroke="#30353a"/>`,
    bracelet:`<path stroke="#d9ae63" stroke-width="1.8" d="${wrists}"/>`,
    tattoo:`<path fill="#39444a" d="${seated?'m24 67 3 1 1 3-3-1z':'m56 72 3-2 2 3-2-1-1 3z'}"/>`,
  }[a.arm_accessory]||'';
  if(a.sleeves==='original'&&(seated||!accessory))return original+accessory;
  const shape=seated?'M25 54l-8 13 8 7 12-5-2-6-10 3 5-8zm30 0 8 13-8 7-12-5 2-6 10 3-5-8z':'M21 52h4l-1 30-7-1V65zm38 0h-4l1 30 7-1V65z';
  const sleeve=sleeves[a.sleeves==='original'?'short':a.sleeves];
  return `<path fill="${a.skin}" d="${shape}"/>${sleeve?`<path fill="${a.shirt}" d="${sleeve}"/>`:''}${a.sleeves==='rolled'?`<path stroke="#f0ece3" stroke-opacity=".7" stroke-width="2" d="${cuffs}"/>`:''}${accessory}`;
}
function previewLegwear(a,seated,flared){
  const bare=(flared&&a.bottom==='original')||a.bottom==='shorts';
  const legsColor=bare?a.skin:a.pants;
  const legs=seated?`<path fill="#737a74" d="M20 64h40v18H20zM24 81h32v4H24z"/><path fill="${legsColor}" d="M25 72h15v9H30v9H20V78zm15 0h15l5 6v12H50v-9H40z"/>`
    :flared&&a.bottom==='original'?`<path fill="${legsColor}" d="M29 78h9v14h-9zm13 0h9v14h-9z"/>`
    :`<path fill="${legsColor}" d="${a.bottom==='leggings'?'M29 71h10l-1 23h-8zm12 0h10l-1 23h-8z':'M27 71h12v23H27zm14 0h12v23H41z'}"/>`;
  const bottomDetails={
    jeans:seated?'m21 79 8 1m22 0 8-1m-38 5 6 1m26 0 6-1':'M29 74v15m22-15v15M30 74l6 3m14-3-6 3m-15 12h8m6 0h8',
    chinos:seated?'M25 81v7m30-7v7':'M33 76v14m14-14v14',
    cargo:seated?'M21 80h7v5h-7zm31 0h7v5h-7z':'M27 78h8v6h-8zm18 0h8v6h-8z',
    leggings:seated?'M20 88h10m20 0h10':'M30 84h8m4 0h8',
  }[a.bottom];
  const shorts=a.bottom==='shorts'?`<path fill="${a.pants}" d="${seated?'M25 72h15v9H30v2H20v-5zm15 0h15l5 6v5H50v-2H40z':'M27 71h12v13H27zm14 0h12v13H41z'}"/>`:'';
  const detail=bottomDetails?`<path fill="none" stroke="#fff" stroke-opacity=".46" d="${bottomDetails}"/>`:'';
  const defaultShoes=seated?'M18 89h13v5H18zm31 0h13v5H49z':'M27 90h11v4H27zm15 0h11v4H42z';
  const left=seated?18:25,right=seated?49:42;
  const shapes={
    sneakers:'M0 92l3-4h8l3 4v2H0z',
    high_tops:'M0 91l3-3v-4h10v10H0z',
    loafers:'M0 91l3-3h8l2 3v3H0z',
    boots:'M0 90l3-2v-5h10v11H0z',
  };
  const trims={sneakers:'M1 93h12m-8-4h5',high_tops:'M1 93h11m-7-7h5m-5 2h5',loafers:'M4 90h7',boots:'M1 93h11m-7-8h5'};
  const shoes=a.footwear==='original'?(seated||flared||a.shoe_color!=='#454744'?`<path fill="${a.shoe_color}" d="${defaultShoes}"/>`:'')
    :[left,right].map(x=>`<g transform="translate(${x} 0)"><path fill="${a.shoe_color}" d="${shapes[a.footwear]}"/><path fill="none" stroke="#ebe9df" stroke-opacity=".75" d="${trims[a.footwear]}"/></g>`).join('');
  return legs+shorts+detail+shoes;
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
    streetwear:'<path fill="#e6ded1" fill-opacity=".72" d="M24 58h32v4H24zm-2 7h36v2H22z"/><path fill="#383d44" d="M28 71h24v3H28z"/>',
    sport:'<path fill="#f4f1e9" d="M25 52h5l-2 22h-6zm25 0h5l3 22h-6z"/><path fill="none" stroke="#f4f1e9" stroke-width="1.6" d="m36 59 3 3 6-6"/>',
    denim:'<path fill="none" stroke="#f0e0c5" stroke-opacity=".72" d="M40 53v21m-13-14h9v7l-4 2-5-2zm17 0h9v7l-5 2-4-2zM24 71h32"/><path fill="#e9d1a4" d="M39.3 61h1.4v2h-1.4zm0 5h1.4v2h-1.4z"/>',
    linen:'<path fill="none" stroke="#fff" stroke-opacity=".54" stroke-width="1.2" d="m32 51 3 8 5-5 5 5 3-8M40 57v17m-7-14v10m14-10v10"/><path fill="#ebe9df" d="M39 60h2v1h-2zm0 5h2v1h-2zm0 5h2v1h-2z"/>',
    turtleneck:`<path fill="${a.shirt}" d="M32 46h16v11H32z"/><path fill="none" stroke="#fff" stroke-opacity=".45" d="M33 55h14m-13 0v-8m4 8v-8m4 8v-8m4 8v-8"/>`,
    blouse:'<path fill="#f4eae4" fill-opacity=".83" d="m32 51 8 5 8-5-1 7-5-2-2 4-2-4-5 2z"/><path fill="none" stroke="#f4eae4" stroke-opacity=".76" d="m37 60-3 12m9-12 3 12"/><path fill="#f4eae4" d="M39 62h2v2h-2zm0 5h2v2h-2z"/>',
    knit:'<path fill="none" stroke="#fff" stroke-opacity=".43" stroke-width="1.2" d="M31 52q9 7 18 0m-21 8 4 2 4-2 4 2 4-2 4 2 4-2m-24 4 4 2 4-2 4 2 4-2 4 2 4-2m-24 4 4 2 4-2 4 2 4-2 4 2 4-2"/>',
  };
  const beard=a.beard==='none'?'':`<path fill="${a.hair}" d="M28 40h3v9h-3zm21 0h3v9h-3zM30 49h20v${a.beard==='full'?9:a.beard==='short'?5:2}H30z"/>${a.beard==='stubble'?'':`<path fill="${a.hair}" d="M34 43h12v2H34z"/>`}`;
  const hat=a.headwear==='cap'?`<path fill="${a.shirt}" d="M23 17h34v9H23zm-3 9h37v3H20z"/>`:a.headwear==='beanie'?`<path fill="${a.shirt}" d="M24 13h32v12H24zm-2 11h36v5H22z"/>`:'';
  const flared=a.outfit==='dress'||a.outfit==='skirt';
  const legs=previewLegwear(a,seated,flared),arms=previewArms(a,seated);
  const feminine=a.gender==='feminine';
  const torso=feminine?'M29 51q11-8 22 0l5 5-5 10 4 8H25l4-8-5-10z':'M25 51q15-8 30 0l5 23H20z';
  const face=feminine?`<path fill="${a.skin}" d="M26 24q14-4 28 0v13q-2 10-10 14h-8q-8-4-10-14z"/>`:`<rect x="26" y="23" width="28" height="28" rx="1" fill="${a.skin}"/>`;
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
  const collar=a.outfit==='turtleneck'?outfits[a.outfit]:'';
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 100" aria-hidden="true">${legs}<path fill="${a.shirt}" d="${torso}"/>${collar?'':outfits[a.outfit]}${arms}${rearHair}<rect x="34" y="45" width="12" height="12" fill="${a.skin}"/>${collar}${face}${hair}${beard}${makeup}<circle cx="34" cy="36" r="1.5" fill="#3b3833"/><circle cx="46" cy="36" r="1.5" fill="#3b3833"/>${hat}${glasses}${jewelry}</svg>`;
}
