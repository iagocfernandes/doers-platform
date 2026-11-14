import {test} from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {OFFICE_TIME_KEY, OFFICE_TIME_ZONE, officeHourAt, createOfficeTimeController, readOfficeTimePreference} from '../dist/office-time-controller.js';

const cases = [
  ['2026-11-14T10:30:30.500Z',7+30/60+30/3600+.5/3600],
  ['2026-11-15T01:15:00Z',22.25],
  ['2026-11-15T02:59:59Z',23+59/60+59/3600],
  ['2026-11-15T03:00:00Z',0],
  ['2026-11-15T03:00:01Z',1/3600],
  ['2026-01-01T01:30:00Z',22.5],
  ['2026-01-01T03:00:00Z',0],
  // Brasília historically observed DST: an offset hardcoded to -3 fails here.
  ['2018-12-15T02:00:00Z',0],
  ['2018-11-04T02:59:59Z',23+59/60+59/3600],
  ['2018-11-04T03:00:00Z',1],
];
test('Fixed UTC instants use Brasília IANA including midnight, year seam, seconds and historical DST',()=>{
  assert.equal(OFFICE_TIME_ZONE,'America/Sao_Paulo');
  for(const [iso,expected] of cases)assert(Math.abs(officeHourAt(new Date(iso))-expected)<1e-12,iso);
});

test('Actual independent Node processes in UTC, Tokyo and Los Angeles return identical Brasília hours',()=>{
  const moduleURL=new URL('../dist/office-time-controller.js',import.meta.url).href;
  const code=`import {officeHourAt} from ${JSON.stringify(moduleURL)}; console.log(JSON.stringify(${JSON.stringify(cases.map(([iso])=>iso))}.map(iso=>officeHourAt(new Date(iso)))));`;
  const results=['UTC','Asia/Tokyo','America/Los_Angeles'].map(TZ=>JSON.parse(execFileSync(process.execPath,['--input-type=module','-e',code],{env:{...process.env,TZ},encoding:'utf8'})));
  assert.deepEqual(results[0],results[1]);assert.deepEqual(results[0],results[2]);
  for(const [index,[iso,expected]] of cases.entries())assert(Math.abs(results[0][index]-expected)<1e-12,iso);
});

test('Pure configurable timezone seam accepts IANA without changing app default',()=>{
  const date=new Date('2026-11-14T10:30:00Z');
  assert.equal(officeHourAt(date,'UTC'),10.5);
  assert.equal(officeHourAt(date,'Asia/Tokyo'),19.5);
  const document=new EventTarget();document.hidden=false;
  const controller=createOfficeTimeController({document,now:()=>date,timeZone:'Asia/Tokyo',schedule:()=>1,cancel:()=>{}});
  assert.equal(controller.snapshot().hour,19.5);controller.destroy();
  assert.equal(officeHourAt(date),7.5);
  assert.throws(()=>officeHourAt(date,'invalid/timezone'),RangeError);
});

test('Legacy modes migrate to v2 without losing preview, ignoring any legacy timezone',()=>{
  for(const mode of ['auto','day','night','preview']){
    const values=new Map([['doers-office-lighting-v1',JSON.stringify({version:1,mode,hour:18.5,timeZone:'Asia/Tokyo'})]]);
    const storage={getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value)};
    const document=new EventTarget();document.hidden=false;
    const controller=createOfficeTimeController({storage,document,now:()=>new Date('2026-11-14T10:30:00Z'),schedule:()=>1,cancel:()=>{}});
    assert.equal(controller.snapshot().hour,{auto:7.5,day:14,night:22,preview:18.5}[mode]);
    assert.deepEqual(JSON.parse(values.get(OFFICE_TIME_KEY)),{version:2,mode,hour:18.5});
    controller.set('preview');assert.equal(controller.snapshot().hour,18.5);controller.destroy();
    values.set('doers-office-lighting-v1',JSON.stringify({version:1,mode:'auto',hour:14}));
    assert.deepEqual(readOfficeTimePreference(storage),{mode:'preview',hour:18.5},'v2 takes precedence');
  }
});
