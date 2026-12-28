// Reads Word, Excel and CSV files in the browser, only to show them. Nothing in a file is ever executed or
// fetched: text is escaped, links open only http(s) and mail, and images come from inside the file itself.
import {escapeHTML as esc} from './ui.js';

/** What a file is, in the words a person uses, and how it can be shown here. */
const KINDS={pdf:['pdf','PDF','PDF'],docx:['word','DOC','Documento do Word'],xlsx:['sheet','XLS','Planilha'],csv:['csv','CSV','Planilha CSV'],pptx:['slides','PPT','Apresentação'],md:['text','TXT','Texto'],txt:['text','TXT','Texto'],json:['text','JSON','Dados']};
export function describeFile(file){
 const name=String(file?.name||file?.filename||'Arquivo'),mime=String(file?.mime_type||file?.content_type||'').split(';')[0].toLowerCase(),ending=/\.([a-z0-9]+)$/i.exec(name)?.[1].toLowerCase()||'',bytes=Number(file?.size_bytes??file?.size);
 const [kind,badge,label]=/^image\/(png|jpeg|gif|webp)$/.test(mime)?['image','IMG','Imagem']:/^audio\/(mpeg|wav|ogg|webm|mp4)$/.test(mime)?['audio','♪','Áudio']:KINDS[ending]||(/^text\/|^application\/json$/.test(mime)?KINDS.txt:['other',ending.slice(0,4).toUpperCase()||'?','Arquivo']);
 const size=!(bytes>0)?'':bytes<1048576?`${Math.max(1,Math.round(bytes/1024))} KB`:`${(bytes/1048576).toFixed(1).replace('.',',')} MB`;
 return {name,kind,badge,label,size,detail:[label,size].filter(Boolean).join(', ')};
}

const MAX_PART=40*1024*1024,MAX_TOTAL=100*1024*1024,MAX_PARTS=4000,MAX_BLOCKS=4000,MAX_DEPTH=12,MAX_TAGS=800000,MAX_STEPS=200000,MAX_SHEETS=200,MAX_CELL=1000,MAX_SHEET_TEXT=2e6,MAX_STRINGS=150000,MAX_LINK=2000,MAX_ALT=300;
export const MAX_ROWS=500,MAX_COLUMNS=50;
const BROKEN='Não deu para ler este arquivo. Baixe para abrir no seu computador.';
const LARGE='Este arquivo é grande demais para abrir aqui. Baixe para ver no seu computador.';
const PICTURES={png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',gif:'image/gif',webp:'image/webp'};

async function inflate(data,limit){
 const reader=new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader(),parts=[];let size=0;
 for(;;){
  const {done,value}=await reader.read();if(done)break;
  size+=value.length;if(size>limit){void reader.cancel().catch(()=>{});throw Error(BROKEN);}
  parts.push(value);
 }
 const out=new Uint8Array(size);let at=0;for(const part of parts){out.set(part,at);at+=part.length;}
 return out;
}
/** Opens the package by its own index and unpacks only what is asked for, within a limit that the file cannot declare away. */
export async function openPackage(buffer){
 const bytes=new Uint8Array(buffer),view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength),names=new Map();
 let end=bytes.length-22;while(end>=0&&end>bytes.length-65558&&view.getUint32(end,true)!==0x06054b50)end--;
 if(end<0||view.getUint32(end,true)!==0x06054b50)throw Error(BROKEN);
 let at=view.getUint32(end+16,true),spent=0;const count=view.getUint16(end+10,true);if(count>MAX_PARTS)throw Error(BROKEN);
 for(let index=0;index<count;index++){
  if(at+46>bytes.length||view.getUint32(at,true)!==0x02014b50)throw Error(BROKEN);
  const length=view.getUint16(at+28,true),name=new TextDecoder().decode(bytes.subarray(at+46,at+46+length));
  names.set(name,{method:view.getUint16(at+10,true),size:view.getUint32(at+20,true),offset:view.getUint32(at+42,true)});
  at+=46+length+view.getUint16(at+30,true)+view.getUint16(at+32,true);
 }
 async function read(name){
  const part=names.get(name);if(!part)return null;
  if(part.offset+30>bytes.length||view.getUint32(part.offset,true)!==0x04034b50)throw Error(BROKEN);
  const start=part.offset+30+view.getUint16(part.offset+26,true)+view.getUint16(part.offset+28,true),data=bytes.subarray(start,start+part.size);
  if(part.method!==0&&part.method!==8)throw Error(BROKEN);
  const out=part.method?await inflate(data,Math.min(MAX_PART,MAX_TOTAL-spent)):data;
  spent+=out.length;if(spent>MAX_TOTAL)throw Error(BROKEN);
  return out;
 }
 async function xml(name,shorten=text=>text){
  const data=await read(name);if(!data)return null;
  const text=shorten(new TextDecoder().decode(data));if(/<!DOCTYPE/i.test(text))throw Error(BROKEN);
  for(let at=-1,tags=0;(at=text.indexOf('<',at+1))>=0;)if(++tags>MAX_TAGS)throw Error(LARGE);
  const page=new DOMParser().parseFromString(text,'application/xml');if(page.getElementsByTagName('parsererror').length)throw Error(BROKEN);
  return page;
 }
 /** What a part points to, by identifier. */
 async function links(name){
  const cut=name.lastIndexOf('/')+1,folder=name.slice(0,cut),page=await xml(`${folder}_rels/${name.slice(cut)}.rels`);
  return new Map(kids(page?.documentElement,'Relationship').map(item=>{
   const given=item.getAttribute('Target')||'',target=given.length>MAX_LINK?'':given,outside=item.getAttribute('TargetMode')==='External';
   return [item.getAttribute('Id'),{outside,type:(item.getAttribute('Type')||'').split('/').pop(),target:outside?target:resolve(folder,target)}];
  }));
 }
 return {read,xml,links};
}
/** Leaves out what comes after the first items of a long part, before it is read: a large sheet opens at its beginning. */
const first=(tag,most,box)=>text=>{
 const mark=new RegExp(`<(?:[\\w.-]+:)?${tag}[\\s/>]`,'g'),end=text.lastIndexOf('<',text.lastIndexOf(box+'>'));let found;
 for(let count=0;(found=mark.exec(text))&&found.index<end;)if(++count>most)return text.slice(0,found.index)+text.slice(end);
 return text;
};
const resolve=(folder,target)=>{const out=[];for(const part of (target.startsWith('/')?target:folder+target).split('/')){if(part==='..')out.pop();else if(part&&part!=='.')out.push(part);}return out.join('/');};
const all=(node,name)=>node?[...node.getElementsByTagNameNS('*',name)]:[];
const kids=(node,name)=>node?[...node.children].filter(child=>!name||child.localName===name):[];
/** Everything under a drawing, except what belongs to a text box inside it. */
const near=(node,name)=>{const found=[],open=[...node.children].reverse();while(open.length){const item=open.pop();if(item.localName===name)found.push(item);if(item.localName!=='txbxContent')for(let child=item.lastElementChild;child;child=child.previousElementSibling)open.push(child);}return found;};
/** Asked once for each key: many paragraphs may point to the same long style. */
const once=work=>{const known=new Map();return key=>{if(!known.has(key))known.set(key,work(key));return known.get(key);};};
const kid=(node,name)=>kids(node,name)[0]||null;
const attribute=(node,name)=>{for(const item of node?.attributes||[])if(item.localName===name)return item.value;return null;};
const value=(node,name)=>attribute(kid(node,name),'val');
const on=(node,name)=>{const item=kid(node,name);return !!item&&!['0','false','none','off'].includes(attribute(item,'val')??'1');};

/** A Word document as reading text: headings, lists, tables, links and images, without the exact page layout. */
export async function readWord(buffer){
 const file=await openPackage(buffer),main=[...(await file.links('')).values()].find(item=>item.type==='officeDocument')?.target||'word/document.xml';
 const page=await file.xml(main),body=all(page,'body')[0];if(!body)throw Error(BROKEN);
 const links=await file.links(main),part=type=>[...links.values()].find(item=>item.type===type&&!item.outside)?.target;
 const [stylePage,listPage]=await Promise.all(['styles','numbering'].map(type=>part(type)?file.xml(part(type)):null));
 const styles=new Map(kids(stylePage?.documentElement,'style').map(style=>[attribute(style,'styleId'),style])),pictures=new Map();
 const traits=once(id=>{const style=styles.get(id),list=kid(kid(style,'pPr'),'numPr');return {name:(value(style,'name')||'').toLowerCase(),above:value(style,'basedOn'),number:value(list,'numId'),level:value(list,'ilvl')};});
 const named=(id,deep=0)=>{if(!styles.has(id)||deep>MAX_DEPTH)return '';const {name,above}=traits(id);return /^(heading \d|title|subtitle)$/.test(name)?name:named(above,deep+1);};
 const lists=new Map(kids(listPage?.documentElement,'abstractNum').map(item=>[attribute(item,'abstractNumId'),kids(item,'lvl')])),numbers=new Map(kids(listPage?.documentElement,'num').map(item=>[attribute(item,'numId'),lists.get(value(item,'abstractNumId'))||[]]));
 const shape=once(key=>{const [number,level]=JSON.parse(key);return value((numbers.get(number)||[]).find(item=>attribute(item,'ilvl')===level),'numFmt')||'bullet';});
 const listed=paragraph=>{
  const own=kid(kid(paragraph,'pPr'),'numPr'),from=own?{number:value(own,'numId'),level:value(own,'ilvl')}:traits(value(kid(paragraph,'pPr'),'pStyle')),number=from.number;
  if(!number||number==='0')return null;
  const level=Math.min(8,Number(from.level)||0);
  return {level,tag:['bullet','none'].includes(shape(JSON.stringify([number,String(level)])))?'ul':'ol'};
 };
 async function picture(node,alt){
  const link=links.get(attribute(node,'embed')||''),type=PICTURES[(link?.target||'').split('.').pop().toLowerCase()];if(!link||link.outside||!type)return '';
  if(!pictures.has(link.target))pictures.set(link.target,file.read(link.target).then(data=>data?URL.createObjectURL(new Blob([data],{type})):''));
  const url=await pictures.get(link.target);return url?`<img src="${esc(url)}" alt="${esc(alt)}">`:'';
 }
 // One budget for the whole document, spent by every piece read: a file cannot make the reading grow without end.
 let left=MAX_BLOCKS,steps=MAX_STEPS,charts=false;
 const spend=cost=>{steps-=cost;if(steps<=0)left=0;return steps>0;};
 async function inline(node,deep=0){
  let out='';if(deep>MAX_DEPTH)return out;
  for(const item of node.children){
   if(!spend(1))break;
   const name=item.localName;
   if(name==='t'){const text=item.textContent.slice(0,steps*10);out+=esc(text);spend(text.length/10);}
   else if(name==='tab')out+=' ';
   else if(name==='br'||name==='cr')out+=attribute(item,'type')==='page'?'':'<br>';
   else if(name==='noBreakHyphen')out+='-';
   else if(name==='r'){
    let text=await inline(item,deep+1);const look=kid(item,'rPr');if(!text||on(look,'vanish'))continue;
    for(const [flag,tag] of [['b','strong'],['i','em'],['u','u'],['strike','s']])if(on(look,flag))text=`<${tag}>${text}</${tag}>`;
    const place=value(look,'vertAlign');out+=place==='superscript'?`<sup>${text}</sup>`:place==='subscript'?`<sub>${text}</sub>`:text;
   }else if(name==='hyperlink'){
    const text=await inline(item,deep+1),link=links.get(attribute(item,'id')||''),safe=link?.outside&&/^(https?:\/\/|mailto:)/i.test(link.target);
    if(safe)spend(link.target.length/10);
    out+=safe?`<a href="${esc(link.target)}" target="_blank" rel="noopener noreferrer">${text}</a>`:text;
   }else if(name==='drawing'){
    const alt=(attribute(near(item,'docPr')[0],'descr')||'').slice(0,MAX_ALT);
    for(const image of near(item,'blip')){if(!spend(50))break;out+=await picture(image,alt);}
    if(near(item,'chart').length)charts=true;
    for(const box of near(item,'txbxContent'))for(const line of kids(box,'p')){if(!spend(20))break;const text=await inline(line,deep+1);if(text)out+=`<span class="fv-box">${text}</span>`;}
   }else if(name==='AlternateContent'){const choice=kid(item,'Choice')||kid(item,'Fallback');if(choice)out+=await inline(choice,deep+1);}
   else if(['ins','smartTag','sdt','sdtContent','fldSimple','customXml'].includes(name))out+=await inline(item,deep+1);
  }
  return out;
 }
 async function table(node,deep){
  const rows=[],open=new Map();
  for(const line of kids(node,'tr')){
   if(!spend(20))break;
   const cells=[];let column=0;
   for(const cell of kids(line,'tc')){
    if(!spend(20))break;
    const look=kid(cell,'tcPr'),wide=Math.min(60,Math.max(1,Number(value(look,'gridSpan'))||1)),merge=kid(look,'vMerge'),above=open.get(column);
    if(merge&&attribute(merge,'val')!=='restart'&&above)above.tall++;
    else{const made={wide,tall:1,html:await blocks(cell,deep+1)};cells.push(made);if(merge)open.set(column,made);else open.delete(column);}
    column+=wide;
   }
   rows.push(cells);
  }
  return `<div class="fv-table" tabindex="0" role="region" aria-label="Tabela"><table>${rows.map(cells=>`<tr>${cells.map(cell=>`<td${cell.wide>1?` colspan="${cell.wide}"`:''}${cell.tall>1?` rowspan="${cell.tall}"`:''}>${cell.html}</td>`).join('')}</tr>`).join('')}</table></div>`;
 }
 async function blocks(root,deep=0){
  let out='';const stack=[];if(deep>MAX_DEPTH)return out;
  const leave=level=>{while(stack.length>level)out+=`</li></${stack.pop()}>`;};
  for(const item of root.children){
   if(left<=0)break;
   if(item.localName==='p'){
    left--;
    const text=await inline(item),look=kid(item,'pPr'),name=named(value(look,'pStyle')),row=name?null:listed(item);
    if(row&&text){
     leave(row.level+1);
     if(stack.length===row.level+1&&stack.at(-1)!==row.tag)leave(row.level);
     if(stack.length===row.level+1)out+='</li><li>';else while(stack.length<=row.level){stack.push(row.tag);out+=`<${row.tag}><li>`;}
     out+=text;continue;
    }
    leave(0);if(!text)continue;
    const heading=name==='title'?1:name==='subtitle'?0:Number(name.slice(8))||0,side=value(look,'jc'),align=side==='center'?' class="is-center"':['right','end'].includes(side)?' class="is-right"':'';
    out+=heading?`<h${Math.min(4,heading)}${align}>${text}</h${Math.min(4,heading)}>`:`<p${name==='subtitle'?' class="is-sub"':align}>${text}</p>`;
   }else if(item.localName==='tbl'){leave(0);left--;out+=await table(item,deep);}
   else if(['sdt','sdtContent','ins','customXml'].includes(item.localName)){leave(0);out+=await blocks(item,deep+1);}
  }
  leave(0);return out;
 }
 const free=()=>{for(const url of pictures.values())void url.then(made=>made&&URL.revokeObjectURL(made),()=>{});};
 try{
  const html=await blocks(body);
  return {html,notes:[...(left<=0?['O documento continua. Baixe para ler até o fim.']:[]),...(charts?['Os gráficos só aparecem no arquivo baixado.']:[])],free};
 }catch(error){free();throw error;}
}

const BUILT_IN={1:'0',2:'0.00',3:'#,##0',4:'#,##0.00',9:'0%',10:'0.00%',11:'0.00E+00',14:'dd/mm/yyyy',15:'d-mmm-yy',16:'d-mmm',17:'mmm-yy',18:'h:mm',19:'h:mm:ss',20:'h:mm',21:'h:mm:ss',22:'dd/mm/yyyy h:mm',37:'#,##0',38:'#,##0',39:'#,##0.00',40:'#,##0.00',45:'mm:ss',46:'[h]:mm:ss',47:'mm:ss'};
const usual=amount=>(Number.isInteger(amount)?String(amount):String(Number(amount.toPrecision(11)))).replace('.',',');
const counters=new Map();
function counted(amount,least,few,many,grouped){
 const key=[least,few,many,grouped].join();if(!counters.has(key))counters.set(key,new Intl.NumberFormat('pt-BR',{minimumIntegerDigits:least,minimumFractionDigits:few,maximumFractionDigits:many,useGrouping:grouped}));
 return counters.get(key).format(amount);
}
/** A number the way the spreadsheet shows it, in Brazilian form. */
export function showNumber(amount,format='',since1904=false){
 // Up to four parts: positive, negative, zero and text. The format of a real file has at most 255 characters.
 const parts=format.slice(0,255).replace(/"[^"]*"|\\./g,text=>text.replaceAll(';','\u0002')).split(';');let part=parts[0],size=Math.abs(amount),sign=amount<0?'-':'';
 if(amount<0&&parts.length>1){part=parts[1];sign='';}else if(amount===0&&parts.length>2)part=parts[2];
 const code=part.replaceAll('\u0002',';').replace(/"[^"]*"|\\(.)|\[\$([^\]-]*)[^\]]*\]|\[(?!h+\]|m+\]|s+\])[^\]]*\]|_.|\*./gi,(all,letter,money)=>all[0]==='"'?all:letter!==undefined?(letter==='"'?'':`"${letter}"`):money?`"${money}"`:'');
 // The same length, with what is only text covered, so that a letter inside quotes is never taken for a rule.
 const mask=code.replace(/"[^"]*"?/g,text=>'\u0001'.repeat(text.length)),bare=mask.replaceAll('\u0001',''),words=text=>text.replaceAll('"','');
 if(/[ymdhs]/i.test(bare)&&!/general/i.test(bare)&&!/[0#]/.test(bare.replace(/s\.0+/gi,''))){
  const when=new Date(Math.round((amount+(since1904?1462:0)-25569)*86400)*1000);if(amount<0||Number.isNaN(when.valueOf()))return String(amount);
  if(/\[h+\]/i.test(bare)){const total=Math.round(amount*1440);return `${Math.floor(total/60)}:${String(total%60).padStart(2,'0')}`;}
  const day=/[yd]/i.test(bare)||/mmm/i.test(bare),hour=/[hs]/i.test(bare),two=value=>String(value).padStart(2,'0');
  const date=!day?'':/d/i.test(bare)?`${two(when.getUTCDate())}/${two(when.getUTCMonth()+1)}${/y/i.test(bare)?'/'+when.getUTCFullYear():''}`:`${two(when.getUTCMonth()+1)}/${when.getUTCFullYear()}`;
  return [date,hour?`${two(when.getUTCHours())}:${two(when.getUTCMinutes())}${/s/i.test(bare)?':'+two(when.getUTCSeconds()):''}`:''].filter(Boolean).join(' ');
 }
 if(!code&&parts.length<2||/general|@/i.test(bare))return sign+usual(size);
 const tail=/[0#?](,*)[^0#?]*$/.exec(mask);if(!tail||amount===0&&!/[0#]/.test(mask))return sign+words(code).replaceAll('?','').trim();
 const first=mask.search(/[0#?]/),last=tail.index+1,middle=mask.slice(first,last),around=text=>(sign+words(code.slice(0,first))+text+words(code.slice(last+tail[1].length))).trim();
 if(/%/.test(bare))size*=100;size/=1000**tail[1].length;
 const [whole,cents='']=middle.split('.'),many=Math.min(20,cents.replace(/[^0#?]/g,'').length);
 if(/\//.test(middle))return sign+usual(size);
 if(/e[+-]/i.test(middle))return around(size.toExponential(Math.min(20,(/\.([0#?]*)/.exec(middle)?.[1]||'').length)).replace('.',','));
 if(/[^0#?,.]/.test(middle)){
  // Marks between the digits, as in a CPF or a telephone.
  const digits=[...BigInt(Math.round(Math.min(size,1e20))).toString()];let out='';
  for(let at=last-1;at>=first;at--)out=/[0#?]/.test(mask[at])?(digits.pop()??(mask[at]==='0'?'0':''))+out:code[at]==='"'?out:code[at]+out;
  return around(digits.join('')+out);
 }
 return around(counted(size,Math.min(20,Math.max(1,whole.replace(/[^0]/g,'').length)),Math.min(many,cents.replace(/[^0]/g,'').length),many,whole.includes(',')));
}
const place=reference=>{const [,letters='',row='']=/^([A-Z]{1,3})(\d+)$/.exec(reference||'')||[];return letters?{row:Number(row)-1,column:[...letters].reduce((sum,letter)=>sum*26+letter.charCodeAt(0)-64,0)-1}:null;};
export const letters=index=>{let out='';for(let rest=index+1;rest>0;rest=Math.floor((rest-1)/26))out=String.fromCharCode(65+(rest-1)%26)+out;return out;};
const written=node=>all(node,'t').filter(item=>item.parentNode.localName!=='rPh').map(item=>item.textContent).join('');

/** Each visible tab of a workbook as rows of cells: {text, right, bold, wide, tall}. */
export async function readWorkbook(buffer){
 const file=await openPackage(buffer),main=[...(await file.links('')).values()].find(item=>item.type==='officeDocument')?.target||'xl/workbook.xml',book=await file.xml(main);if(!book)throw Error(BROKEN);
 const links=await file.links(main),part=type=>[...links.values()].find(item=>item.type===type&&!item.outside)?.target;
 const [textPage,stylePage]=await Promise.all([['sharedStrings',first('si',MAX_STRINGS,'sst')],['styles']].map(([type,shorten])=>part(type)?file.xml(part(type),shorten):null));
 const texts=kids(textPage?.documentElement,'si').map(written),formats=new Map(all(stylePage,'numFmt').map(item=>[item.getAttribute('numFmtId'),item.getAttribute('formatCode')||'']));
 const fonts=kids(all(stylePage,'fonts')[0],'font').map(font=>on(font,'b')),looks=kids(all(stylePage,'cellXfs')[0],'xf').map(look=>({format:formats.get(look.getAttribute('numFmtId'))??BUILT_IN[look.getAttribute('numFmtId')]??'',bold:!!fonts[Number(look.getAttribute('fontId'))]}));
 const since1904=['1','true'].includes(attribute(all(book,'workbookPr')[0],'date1904')||''),sheets=[];
 for(const sheet of all(book,'sheet')){
  if(sheets.length>=MAX_SHEETS)break;
  if((sheet.getAttribute('state')||'visible')!=='visible')continue;
  const link=links.get(attribute(sheet,'id')||'');if(link?.type!=='worksheet')continue;
  sheets.push({name:(sheet.getAttribute('name')||'Planilha').slice(0,100),load:async()=>{
   const page=await file.xml(link.target,first('row',MAX_ROWS+1,'sheetData')),rows=[],notes=[];let next=0,more=false,long=false,room=MAX_SHEET_TEXT;
   for(const line of kids(all(page,'sheetData')[0],'row')){
    const row=Number(line.getAttribute('r'))-1;next=row>=0?row:next;
    if(next>=MAX_ROWS){more=true;break;}
    let column=0;const cells=rows[next]||=[];
    for(const cell of kids(line,'c')){
     column=place(cell.getAttribute('r'))?.column??column;if(column>=MAX_COLUMNS){more=true;break;}
     const kind=cell.getAttribute('t')||'n',raw=kid(cell,'v')?.textContent??'',look=looks[Number(cell.getAttribute('s'))||0]||{format:'',bold:false};
     let text=kind==='s'?texts[Number(raw)]??(Number(raw)>=MAX_STRINGS?(long=true,'…'):''):kind==='inlineStr'?written(cell):kind==='b'?raw==='1'?'Verdadeiro':'Falso':kind==='n'&&raw!==''&&Number.isFinite(Number(raw))?showNumber(Number(raw),look.format,since1904):raw;
     // The same long text can be repeated in every cell without weighing on the file.
     const most=Math.min(MAX_CELL,room);if(text.length>most){text=text.slice(0,most)+'…';long=true;}room-=Math.min(text.length,most);
     cells[column++]={text,right:kind==='n',bold:look.bold};
    }
    next++;
   }
   for(const merged of kids(all(page,'mergeCells')[0],'mergeCell').slice(0,1000)){
    const [from,to]=(merged.getAttribute('ref')||'').split(':').map(place);if(!from||!to||from.row>=rows.length||from.column>=MAX_COLUMNS||to.row<from.row||to.column<from.column)continue;
    const last={row:Math.min(to.row,rows.length-1),column:Math.min(to.column,MAX_COLUMNS-1)};
    for(let row=from.row;row<=last.row;row++)for(let column=from.column;column<=last.column;column++)if(row!==from.row||column!==from.column)(rows[row]||=[])[column]={under:true};
    const head=(rows[from.row]||=[]);head[from.column]={text:'',...head[from.column],wide:last.column-from.column+1,tall:last.row-from.row+1};
   }
   if(more)notes.push(`Aqui aparecem até ${MAX_ROWS} linhas e ${MAX_COLUMNS} colunas. Baixe para ver tudo.`);
   if(long)notes.push('Textos longos aparecem cortados. Baixe para ler inteiros.');
   if([...(await file.links(link.target)).values()].some(item=>item.type==='drawing'))notes.push('Gráficos e imagens só aparecem no arquivo baixado.');
   return {rows,notes};
  }});
 }
 if(!sheets.length)throw Error(BROKEN);
 return sheets;
}

/** Comma, semicolon or tab, whichever the first line uses the most outside quotes. */
export function readCSV(text){
 const first=text.replace(/"[^"]*"/g,'').split(/\r?\n/).find(line=>line.trim())||'',mark=[';','\t',','].map(sign=>[first.split(sign).length,sign]).sort((a,b)=>b[0]-a[0])[0][1];
 const rows=[[]];let cell='',quoted=false,more=false;
 const close=()=>{if(rows.at(-1).length<MAX_COLUMNS)rows.at(-1).push({text:cell,right:/^-?(R\$ ?)?[\d.,]+%?$/.test(cell.trim())&&/\d/.test(cell)});else if(cell)more=true;cell='';};
 for(let at=text.charCodeAt(0)===0xfeff?1:0;at<text.length;at++){
  const sign=text[at];
  if(quoted){if(sign!=='"')cell+=sign;else if(text[at+1]==='"'){cell+='"';at++;}else quoted=false;}
  else if(sign==='"'&&!cell)quoted=true;
  else if(sign===mark)close();
  else if(sign==='\n'||sign==='\r'){if(sign==='\r'&&text[at+1]==='\n')at++;close();if(rows.length>=MAX_ROWS){more=more||!!text.slice(at+1).trim();rows.push([]);break;}rows.push([]);}
  else cell+=sign;
 }
 if(cell||rows.at(-1).length)close();
 if(!rows.at(-1).length)rows.pop();
 return {rows,notes:more?[`Aqui aparecem até ${MAX_ROWS} linhas e ${MAX_COLUMNS} colunas. Baixe para ver tudo.`]:[]};
}

/** The grid people know: letters on top, numbers on the side. */
export function gridMarkup(rows,label){
 const width=Math.max(0,...Array.from(rows,cells=>cells?.length||0));if(!width)return '<p class="oa-file-notice">Esta aba está vazia.</p>';
 const columns=Array.from({length:width},(_,index)=>index);
 return `<div class="fv-grid" tabindex="0" role="region" aria-label="${esc(label)}"><table><thead><tr><th aria-hidden="true"></th>${columns.map(index=>`<th scope="col">${letters(index)}</th>`).join('')}</tr></thead><tbody>${Array.from(rows,(cells,row)=>`<tr><th scope="row">${row+1}</th>${columns.map(column=>{const cell=cells?.[column];if(cell?.under)return '';return `<td${cell?.wide>1?` colspan="${cell.wide}"`:''}${cell?.tall>1?` rowspan="${cell.tall}"`:''}${cell?.right||cell?.bold?` class="${[cell.right&&'is-number',cell.bold&&'is-bold'].filter(Boolean).join(' ')}"`:''}>${esc(cell?.text||'')}</td>`;}).join('')}</tr>`).join('')}</tbody></table></div>`;
}
