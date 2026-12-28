// Word, Excel and CSV files read in the browser. The files here are built by hand, the way a hostile one could be.
import test from 'node:test';
import assert from 'node:assert/strict';
import {deflateRawSync} from 'node:zlib';
import {JSDOM} from 'jsdom';

const {window}=new JSDOM('');globalThis.DOMParser=window.DOMParser;
const made=[],freed=[];URL.createObjectURL=blob=>{made.push(blob);return 'blob:'+made.length;};URL.revokeObjectURL=url=>freed.push(url);
const {describeFile,readWord,readWorkbook,showNumber,readCSV,gridMarkup,letters,openPackage,MAX_ROWS,MAX_COLUMNS}=await import('../dist/office-files.js');

function pack(parts,{lie=null}={}){
 const bodies=[],index=[];let at=0;
 for(const [name,content] of Object.entries(parts)){
  const label=Buffer.from(name),plain=Buffer.from(content),data=deflateRawSync(plain),local=Buffer.alloc(30),entry=Buffer.alloc(46);
  local.writeUInt32LE(0x04034b50,0);local.writeUInt16LE(8,8);local.writeUInt32LE(data.length,18);local.writeUInt16LE(label.length,26);
  entry.writeUInt32LE(0x02014b50,0);entry.writeUInt16LE(8,10);entry.writeUInt32LE(data.length,20);entry.writeUInt32LE(lie??plain.length,24);entry.writeUInt16LE(label.length,28);entry.writeUInt32LE(at,42);
  bodies.push(local,label,data);index.push(entry,label);at+=30+label.length+data.length;
 }
 const list=Buffer.concat(index),end=Buffer.alloc(22);end.writeUInt32LE(0x06054b50,0);end.writeUInt16LE(index.length/2,8);end.writeUInt16LE(index.length/2,10);end.writeUInt32LE(list.length,12);end.writeUInt32LE(at,16);
 const all=Buffer.concat([...bodies,list,end]);return all.buffer.slice(all.byteOffset,all.byteOffset+all.length);
}
const rels=items=>`<Relationships xmlns="r">${items.map(([id,type,target,mode])=>`<Relationship Id="${id}" Type="http://x/${type}" Target="${target}"${mode?` TargetMode="${mode}"`:''}/>`).join('')}</Relationships>`;
const W='xmlns:w="w" xmlns:r="r" xmlns:a="a" xmlns:wp="wp" xmlns:mc="mc"';
const word=(body,{links=[],more={}}={})=>pack({'_rels/.rels':rels([['r1','officeDocument','word/document.xml']]),'word/document.xml':`<w:document ${W}><w:body>${body}</w:body></w:document>`,'word/_rels/document.xml.rels':rels(links),...more});
const p=(text,look='')=>`<w:p>${look&&`<w:pPr>${look}</w:pPr>`}<w:r><w:t>${text}</w:t></w:r></w:p>`;

test('what a file is, in the words of a person',()=>{
 assert.deepEqual([['a.PDF','application/pdf',2048],['b.docx','',1572864],['c.xlsx','',10],['d.csv','text/csv',0],['foto','image/png',900],['e.zip','application/zip',5000]].map(([name,mime_type,size])=>{const {kind,detail}=describeFile({name,mime_type,size});return kind+': '+detail;}),
  ['pdf: PDF, 2 KB','word: Documento do Word, 1,5 MB','sheet: Planilha, 1 KB','csv: Planilha CSV','image: Imagem, 1 KB','other: Arquivo, 5 KB']);
});
test('a Word document keeps headings, emphasis, nested lists and merged cells',async()=>{
 const styles=`<w:styles ${W}><w:style w:styleId="T1"><w:name w:val="heading 1"/></w:style><w:style w:styleId="Meu"><w:name w:val="Meu título"/><w:basedOn w:val="T1"/></w:style></w:styles>`;
 const numbering=`<w:numbering ${W}><w:abstractNum w:abstractNumId="4"><w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/></w:lvl><w:lvl w:ilvl="1"><w:numFmt w:val="bullet"/></w:lvl></w:abstractNum><w:num w:numId="7"><w:abstractNumId w:val="4"/></w:num></w:numbering>`;
 const item=(text,level)=>p(text,`<w:numPr><w:ilvl w:val="${level}"/><w:numId w:val="7"/></w:numPr>`),cell=(text,look='')=>`<w:tc><w:tcPr>${look}</w:tcPr>${p(text)}</w:tc>`;
 const {html}=await readWord(word(p('Dezembro','<w:pStyle w:val="Meu"/>')+'<w:p><w:r><w:rPr><w:b/><w:i w:val="0"/></w:rPr><w:t>Forte</w:t></w:r><w:r><w:rPr><w:vanish/></w:rPr><w:t>oculto</w:t></w:r></w:p>'+
  item('Um',0)+item('Dentro',1)+item('Dois',0)+`<w:tbl><w:tr>${cell('A','<w:gridSpan w:val="2"/>')}${cell('B','<w:vMerge w:val="restart"/>')}</w:tr><w:tr>${cell('C')}${cell('D')}${cell('','<w:vMerge/>')}</w:tr></w:tbl>`,
  {links:[['s','styles','styles.xml'],['n','numbering','numbering.xml']],more:{'word/styles.xml':styles,'word/numbering.xml':numbering}}));
 assert.match(html,/^<h1>Dezembro<\/h1><p><strong>Forte<\/strong><\/p><ol><li>Um<ul><li>Dentro<\/li><\/ul><\/li><li>Dois<\/li><\/ol>/);
 assert.match(html,/<tr><td colspan="2"><p>A<\/p><\/td><td rowspan="2"><p>B<\/p><\/td><\/tr><tr><td><p>C<\/p><\/td><td><p>D<\/p><\/td><\/tr>/);
});
test('nothing in a Word document runs or is fetched',async()=>{
 const link=(id,text)=>`<w:p><w:hyperlink r:id="${id}"><w:r><w:t>${text}</w:t></w:r></w:hyperlink></w:p>`,image=id=>`<w:p><w:r><w:drawing><wp:docPr descr="&quot; onerror=&quot;x"/><a:blip r:embed="${id}"/></w:drawing></w:r></w:p>`;
 const opened=await readWord(word(p('&lt;img src=x onerror=alert(1)&gt;')+link('bom','site')+link('mau','clique')+link('aspas','aspas')+image('dentro')+image('fora')+image('svg'),{links:[
  ['bom','hyperlink','https://example.com/a','External'],['mau','hyperlink','javascript:alert(1)','External'],['aspas','hyperlink','https://x/&quot; onclick=&quot;y','External'],['dentro','image','media/a.png'],['fora','image','https://espia.example/a.png','External'],['svg','image','media/a.svg']],
  more:{'word/media/a.png':'png','word/media/a.svg':'<svg onload="x"/>'}}));
 const page=new JSDOM(opened.html).window.document;
 assert.deepEqual([...page.querySelectorAll('a')].map(item=>[item.textContent,item.protocol,item.rel]),[['site','https:','noopener noreferrer'],['aspas','https:','noopener noreferrer']]);
 assert.match(page.body.textContent,/<img src=x onerror=alert\(1\)>/);
 assert.deepEqual([...page.querySelectorAll('img')].map(item=>item.getAttribute('src')),['blob:1'],'only what is inside the file, and never SVG');
 assert.equal(page.querySelector('[onerror],[onclick],[onload],script'),null);
 opened.free();await new Promise(resolve=>setTimeout(resolve,5));assert.deepEqual(freed,['blob:1']);
});
test('a hostile package stops instead of filling the memory',async()=>{
 await assert.rejects(readWord(word('<!DOCTYPE x>')),/Não deu para ler/);
 await assert.rejects(readWord(pack({'word/document.xml':`<!DOCTYPE d [<!ENTITY a "a">]><w:document ${W}><w:body>${p('x')}</w:body></w:document>`})),/Não deu para ler/);
 const bomb=await openPackage(pack({'a.xml':Buffer.alloc(41*1024*1024)},{lie:10}));await assert.rejects(bomb.read('a.xml'),/Não deu para ler/,'the declared size is not believed');
 const parts=await openPackage(pack(Object.fromEntries([1,2,3,4].map(n=>[n+'.xml',Buffer.alloc(30*1024*1024)]))));for(const n of [1,2,3])await parts.read(n+'.xml');await assert.rejects(parts.read('4.xml'),/Não deu para ler/,'the whole file has a limit too');
 for(const bad of [new ArrayBuffer(0),new TextEncoder().encode('isto não é um arquivo do Word, só um texto').buffer])await assert.rejects(readWord(bad),/Não deu para ler/);
});
test('a small file that grows while it is read is stopped, in little time',async()=>{
 const started=performance.now(),size=async body=>{const {html,notes}=await readWord(word(body));return [html.length<6e6,/continua/.test(notes[0]||'')];};
 const nest=(deep,inside)=>deep?`<w:p><w:r><w:drawing><wps:txbx xmlns:wps="s"><w:txbxContent>${nest(deep-1,inside)}</w:txbxContent></wps:txbx></w:drawing></w:r></w:p>`:inside;
 const boxed=await readWord(word(nest(60,p('fundo'))));assert.ok(boxed.html.length<5000,'a box inside a box is read once');
 assert.match((await readWord(word(nest(2,p('texto na caixa'))))).html,/^<p><span class="fv-box"><span class="fv-box">texto na caixa<\/span><\/span><\/p>$/);
 assert.deepEqual(await size(`<w:tbl>${'<w:tr/>'.repeat(200000)}</w:tbl>`),[true,true],'empty rows');
 assert.deepEqual(await size(`<w:tbl><w:tr>${'<w:tc/>'.repeat(200000)}</w:tr></w:tbl>`),[true,true],'empty cells');
 assert.deepEqual(await size(`<w:p>${'<w:r><w:t>a</w:t></w:r>'.repeat(150000)}</w:p>`),[true,true],'pieces of one paragraph');
 assert.deepEqual(await size(p('a'.repeat(9e6))),[true,true],'one endless text');
 await assert.rejects(readWord(word('<w:p/>'.repeat(800001))),/grande demais/);
 assert.ok(performance.now()-started<40000);
});
test('what is repeated by reference has a limit too: links, descriptions and styles',async()=>{
 const started=performance.now(),far=(length,times)=>readWord(word(`<w:p>${'<w:hyperlink r:id="far"><w:r><w:t>a</w:t></w:r></w:hyperlink>'.repeat(times)}</w:p>`,{links:[['far','hyperlink','https://a.test/'+'b'.repeat(length),'External']]}));
 const linked=(await far(1500,8000)).html;assert.ok(linked.length>1e5&&linked.length<6e6,'links: '+linked.length);assert.equal((await far(100000,2)).html,'<p>aa</p>','a link that long is only text');
 const drawing=`<w:p><w:r><w:drawing><wp:docPr descr="${'d'.repeat(100000)}"/>${'<a:blip r:embed="pic"/>'.repeat(60000)}</w:drawing></w:r></w:p>`;
 const drawn=(await readWord(word(drawing,{links:[['pic','image','media/a.png']],more:{'word/media/a.png':'png'}}))).html;assert.ok(drawn.length>1e5&&drawn.length<3e6,'pictures: '+drawn.length);
 const styled=await readWord(word(p('a','<w:pStyle w:val="Big"/>').repeat(3000),{links:[['s','styles','styles.xml']],more:{'word/styles.xml':`<w:styles ${W}><w:style w:styleId="Big">${'<w:x/>'.repeat(300000)}<w:name w:val="heading 2"/></w:style></w:styles>`}}));
 assert.ok(styled.html.startsWith('<h2>a</h2><h2>'));
 const many=Array.from({length:3000},(_,index)=>index+1),listed=await readWord(word(many.map(id=>p('a',`<w:numPr><w:numId w:val="${id}"/></w:numPr>`)).join(''),{links:[['n','numbering','numbering.xml']],more:{'word/numbering.xml':`<w:numbering ${W}><w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/></w:lvl>${'<w:lvl w:ilvl="x"/>'.repeat(200000)}</w:abstractNum>${many.map(id=>`<w:num w:numId="${id}"><w:abstractNumId w:val="1"/></w:num>`).join('')}</w:numbering>`}}));
 assert.ok(listed.html.startsWith('<ol><li>a</li><li>a'));assert.equal((await readWord(word(p('a',`<w:numPr><w:numId w:val="${'1'.repeat(2e6)}"/></w:numPr>`)))).html,'<p>a</p>');assert.ok(performance.now()-started<40000);
});
test('a large sheet opens at its beginning instead of being refused',async()=>{
 const line=row=>`<row r="${row+1}">${Array.from({length:25},(_,column)=>`<c t="s"><v>${row*25+column}</v></c>`).join('')}</row>`,rows=Array.from({length:8000},(_,row)=>line(row)).join('');
 const strings=Array.from({length:200000},(_,index)=>`<si><t>t${index}</t></si>`).join('');
 const [sheet]=await readWorkbook(book(ONE,`<sheetData>${rows}</sheetData><mergeCells><mergeCell ref="A1:B1"/></mergeCells>`,{'xl/sharedStrings.xml':`<sst ${S}>${strings}</sst>`})),{rows:shown,notes}=await sheet.load();
 assert.equal(shown.length,MAX_ROWS);assert.equal(shown[499][24].text,'t12499');assert.equal(shown[0][0].wide,2,'what comes after the rows is still read');assert.match(notes.join(),/até 500 linhas/);
 const [late]=await readWorkbook(book(ONE,'<sheetData><row r="1"><c t="s"><v>199999</v></c></row></sheetData>',{'xl/sharedStrings.xml':`<sst ${S}>${strings}</sst>`})),far=await late.load();
 assert.equal(far.rows[0][0].text,'…');assert.match(far.notes.join(),/cortados/);
});
test('a very long document stops and says so',async()=>{
 const {html,notes}=await readWord(word(p('x').repeat(4100)));assert.equal(html.match(/<p>/g).length,4000);assert.match(notes[0],/continua/);
});

const S='xmlns="s" xmlns:r="r"';
const book=(sheets,data,extra={})=>pack({'_rels/.rels':rels([['r1','officeDocument','xl/workbook.xml']]),'xl/workbook.xml':`<workbook ${S}><sheets>${sheets}</sheets></workbook>`,
 'xl/_rels/workbook.xml.rels':rels([['a','worksheet','worksheets/s1.xml'],['b','worksheet','/xl/worksheets/s2.xml'],['t','sharedStrings','sharedStrings.xml'],['e','styles','styles.xml']]),
 'xl/sharedStrings.xml':`<sst ${S}><si><t>Cliente</t></si><si><r><t>Ana </t></r><r><t>&lt;b&gt;</t></r></si></sst>`,
 'xl/styles.xml':`<styleSheet ${S}><numFmts><numFmt numFmtId="170" formatCode="&quot;R$&quot; #,##0.00"/></numFmts><fonts><font/><font><b/></font></fonts><cellXfs><xf numFmtId="0" fontId="0"/><xf numFmtId="170" fontId="1"/><xf numFmtId="14" fontId="0"/></cellXfs></styleSheet>`,
 'xl/worksheets/s1.xml':`<worksheet ${S}>${data}</worksheet>`,'xl/worksheets/s2.xml':`<worksheet ${S}><sheetData/></worksheet>`,...extra});
const ONE='<sheet name="Vendas" r:id="a"/>';
test('a workbook shows its visible tabs with numbers, dates and formulas as people see them',async()=>{
 const sheets=await readWorkbook(book(ONE+'<sheet name="Segredo" state="hidden" r:id="b"/><sheet name="Vazia" r:id="b"/>',
  '<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row><row r="3"><c r="A3" s="1"><f>1+1</f><v>1234.5</v></c><c r="B3" s="2"><v>46380</v></c><c r="C3" t="b"><v>1</v></c><c r="D3" t="e"><v>#DIV/0!</v></c></row></sheetData><mergeCells><mergeCell ref="A1:B1"/><mergeCell ref="A3:XFD1048576"/></mergeCells>'));
 assert.deepEqual(sheets.map(sheet=>sheet.name),['Vendas','Vazia']);
 const {rows}=await sheets[0].load(),html=gridMarkup(rows,'Vendas');
 assert.deepEqual([rows[0][0].text,rows[0][0].wide,rows[0][2].text,rows[2][0].text,rows[2][0].bold],['Cliente',2,'Ana <b>','R$ 1.234,50',true]);
 assert.match(html,/Ana &lt;b&gt;/);assert.equal(rows[2][0].wide,MAX_COLUMNS,'a merge never leaves the grid');
 assert.match(gridMarkup((await sheets[1].load()).rows,'Vazia'),/Esta aba está vazia/);
});
test('large tabs are cut, and the person is told',async()=>{
 const [sheet]=await readWorkbook(book(ONE,`<sheetData>${Array.from({length:MAX_ROWS+5},(_,row)=>`<row r="${row+1}"><c r="A${row+1}"><v>${row}</v></c></row>`).join('')}</sheetData>`)),{rows,notes}=await sheet.load();
 assert.equal(rows.length,MAX_ROWS);assert.match(notes[0],/até 500 linhas/);
 const [far]=await readWorkbook(book(ONE,'<sheetData><row r="900000000"><c r="A900000000"><v>1</v></c></row></sheetData>'));assert.equal((await far.load()).rows.length,0,'a distant row does not create the ones before it');
});
test('one long text repeated in every cell does not fill the memory',async()=>{
 const cells=Array.from({length:MAX_ROWS},(_,row)=>`<row r="${row+1}">${'<c t="s"><v>0</v></c>'.repeat(MAX_COLUMNS)}</row>`).join('');
 const [sheet]=await readWorkbook(book(ONE,`<sheetData>${cells}</sheetData>`,{'xl/sharedStrings.xml':`<sst ${S}><si><t>${'x'.repeat(200000)}</t></si></sst>`})),{rows,notes}=await sheet.load();
 assert.ok(gridMarkup(rows,'x').length<4e6);assert.equal(rows[0][0].text.length,1001);assert.match(notes.join(),/Textos longos aparecem cortados/);
});
test('numbers follow the format of the cell',()=>{
 const cases=[[0.125,'0.0%','12,5%'],[-1234.5,'#,##0.00','-1.234,50'],[46380.6041666667,'dd/mm/yyyy hh:mm','24/12/2026 14:30'],[46380,'mmm/yy','12/2026'],[1.5,'[h]:mm','36:00'],[0.1+0.2,'','0,3'],[1500,'"US$" #,##0','US$ 1.500'],[46380,'[$-416]d/m/yyyy;@','24/12/2026'],[7,'General','7'],[12,'"dias" 0','dias 12'],
  [1234,'[$-416]#,##0.00','1.234,00'],[1234,'[$R$-416] #,##0.00','R$ 1.234,00'],[-1234,'#,##0.00;(#,##0.00)','(1.234,00)'],[-5,'0;[Red]-0','-5'],[-5,'0;[Red]0','5'],[2500000,'#,##0.0,,"M"','2,5M'],
  [0,'_-* #,##0.00_-;-* #,##0.00_-;_-* "-"??_-;_-@_-','-'],[-9.5,'_-"R$" * #,##0.00_-;-"R$" * #,##0.00_-','-R$ 9,50'],[12345678909,'000"."000"."000\\-00','123.456.789-09'],[7,'000','007'],[1.5,'0.##','1,5'],[1234.5,'0.00E+00','1,23e+3'],[3,'"a;b" 0','a;b 3']];
 for(const [amount,format,shown] of cases)assert.equal(showNumber(amount,format),shown,format);
 assert.equal(showNumber(44918,'dd/mm/yyyy',true),'24/12/2026','files made with the calendar of 1904');
 assert.match(showNumber(1,'0.'+'0'.repeat(120)),/^1,0{20}$/,'an impossible format does not break the sheet');
 assert.deepEqual([0,25,26,701,702].map(letters),['A','Z','AA','ZZ','AAA']);
});
test('a CSV file finds its own separator and respects quotes',()=>{
 const {rows}=readCSV('\ufeffNome;Valor\r\n"Silva; ""Filhos""";1.250,00\n"duas\nlinhas";x\n');
 assert.deepEqual(rows.map(cells=>cells.map(cell=>cell.text)),[['Nome','Valor'],['Silva; "Filhos"','1.250,00'],['duas\nlinhas','x']]);assert.equal(rows[1][1].right,true);
 assert.deepEqual(readCSV('a,b\n1,2').rows[1].map(cell=>cell.text),['1','2']);
 const long=readCSV('a\n'.repeat(MAX_ROWS+3));assert.equal(long.rows.length,MAX_ROWS);assert.match(long.notes[0],/Baixe para ver tudo/);
 assert.deepEqual(readCSV('a\n'.repeat(MAX_ROWS)).notes,[]);assert.deepEqual(readCSV('').rows,[]);
});
