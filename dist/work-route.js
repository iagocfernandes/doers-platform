/** The addresses of the Work area. '#work' is the home page of the company; the list of tasks, the bases and the pages have their own,
 *  so that a link in a conversation opens the right item. A page may name one of its blocks. */
const ID='[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}';
const SHAPE=new RegExp(`^#work(?:/(?:(tasks|databases)(?:/(${ID}))?|pages(?:/(${ID})(?:/(${ID}))?)?))?$`);

/** {kind: 'home' | 'tasks' | 'databases' | 'database' | 'page', id, block}, or null for an address of another area. */
export function workRoute(hash){
 const found=SHAPE.exec(hash);
 if(!found)return null;
 const [,area,item,page,block]=found;
 if(area==='tasks')return {kind:'tasks',id:item||null};
 if(area==='databases')return item?{kind:'database',id:item}:{kind:'databases'};
 return page?{kind:'page',id:page,block:block||null}:{kind:'home'};
}

/** The address that stays in the bar: a task and a block open once, and leaving them is not undone by drawing the area again. */
export function workAddress({kind,id}={}){
 if(kind==='tasks')return '#work/tasks';
 if(kind==='databases')return '#work/databases';
 return kind==='database'&&id?'#work/databases/'+id:kind==='page'&&id?'#work/pages/'+id:'#work';
}
