import assert from 'node:assert/strict';
import {test} from 'node:test';
import {JSDOM} from 'jsdom';
import {openOfficeComputer} from '../dist/office-computer.js';

const HANDLE = 'a'.repeat(43);
const flush = () => new Promise(resolve => setImmediate(resolve));
const frame = () => new Blob(['frame'], {type:'image/png'});
const deferred = () => Promise.withResolvers();

function setup(t, {canControl = true, canBatch = false, respond, read = async () => frame()} = {}) {
  const window = new JSDOM('<main><button>Abrir</button></main>', {
    url:'https://fixture.invalid', pretendToBeVisual:true,
  }).window;
  const {document} = window;
  let hidden = false;
  Object.defineProperty(document, 'hidden', {get:() => hidden});
  window.HTMLDialogElement.prototype.showModal = function() { this.open = true; };
  window.HTMLDialogElement.prototype.close = function() { this.open = false; };
  window.HTMLImageElement.prototype.decode = async () => {};
  const host = document.querySelector('main');
  const origin = host.querySelector('button');
  const calls = [];
  const viewer = openOfficeComputer(host, origin, read, {
    canControl, canBatch,
    async control(action, body, options) {
      calls.push({action, ...body, signal:options.signal});
      return respond?.(action, body) ?? (
        action === 'acquire' ? {control_id:HANDLE, expires_in:30} : {ok:true, expires_in:30}
      );
    },
  });
  t.after(() => { viewer.close(); window.close(); });
  const dialog = host.querySelector('dialog');
  const screen = dialog.querySelector('.ol-computer-screen');
  const toggle = dialog.querySelector('.ol-computer-control');
  const mode = dialog.querySelector('.ol-computer-mode');
  const img = screen.querySelector('img');
  Object.defineProperties(img, {naturalWidth:{value:100}, naturalHeight:{value:100}});
  img.getBoundingClientRect = screen.getBoundingClientRect = () => ({left:100, top:50, width:400, height:200});
  return {
    window, document, dialog, origin, screen, toggle, mode, viewer, calls,
    key(target, key, options = {}) {
      return target.dispatchEvent(new window.KeyboardEvent('keydown', {key, bubbles:true, cancelable:true, ...options}));
    },
    click(x, y, button = 0) {
      for (const type of ['pointerdown','pointerup']) {
        screen.dispatchEvent(new window.PointerEvent(type, {
          clientX:x, clientY:y, button, pointerId:1, isPrimary:true, pointerType:'mouse', cancelable:true,
        }));
      }
    },
    hide(value) {
      hidden = value;
      document.dispatchEvent(new window.Event('visibilitychange'));
    },
  };
}

test('viewing is read-only until an explicit grant, then input targets the actual image and focused desktop', async t => {
  const {toggle, viewer, calls, screen, mode, origin, document, key, click} = setup(t, {canControl:false});
  await flush();
  assert.equal(toggle.hidden, true);
  click(300, 150);
  key(screen, 'x');
  assert.deepEqual(calls, []);
  assert.equal(mode.textContent, 'Somente leitura');

  viewer.setControlAvailable(true);
  assert.equal(toggle.disabled, false);
  assert.equal(toggle.textContent, 'Assumir controle');
  toggle.click();
  await flush();
  assert.match(calls[0].request_id, /^[a-f\d]{8}-[a-f\d]{4}-4/);
  assert.equal(document.activeElement, screen);
  assert.equal(mode.textContent, 'Você está no controle');
  assert.equal(toggle.textContent, 'Devolver ao Steve');

  click(125, 150); // Letterbox: the remote pixels start at x=200.
  click(250, 200, 2);
  key(toggle, 'x');
  key(screen, 'é');
  key(screen, 'a', {ctrlKey:true});
  await flush();
  assert.deepEqual(calls.slice(1).map(({seq, event}) => ({seq,event})), [
    {seq:1,event:{type:'click',x:2500,y:7500,button:'right'}},
    {seq:2,event:{type:'key',key:'é',modifiers:[]}},
    {seq:3,event:{type:'key',key:'a',modifiers:['Control']}},
  ]);
  assert.equal(key(screen, 'Escape', {ctrlKey:true, altKey:true}), false);
  await flush();
  assert.equal(calls.at(-1).action, 'release');
  assert.equal(mode.textContent, 'Somente leitura');
  assert.equal(document.activeElement, toggle);
  viewer.close();
  assert.equal(document.activeElement, origin);
});

test('closing during acquisition releases a late grant exactly once', async t => {
  const grant = deferred();
  const {toggle, viewer, calls} = setup(t, {respond:action => action === 'acquire' ? grant.promise : undefined});
  await flush();
  toggle.click();
  viewer.close();
  assert.equal(calls.length, 1);
  grant.resolve({control_id:HANDLE, expires_in:30});
  await flush();
  assert.deepEqual(calls.map(call => call.action), ['acquire','release']);
});

test('pasting buffers ordered input in bounded requests when supported', async t => {
  const {dialog, window, toggle, calls} = setup(t, {canBatch:true});
  await flush();
  toggle.click();
  await flush();
  const input = dialog.querySelector('textarea');
  input.value = '0123456789'.repeat(5);
  input.dispatchEvent(new window.Event('input'));
  await flush();
  const sent = calls.filter(call => call.action === 'input');
  assert.deepEqual(sent.map(({seq, event}) => [seq, event.events.length]), [[1, 32], [2, 18]]);
  assert.equal(sent.flatMap(call => call.event.events.map(event => event.key)).join(''), '0123456789'.repeat(5));
});

test('an input refresh is preserved when the previous image is in flight', async t => {
  t.mock.timers.enable({apis:['setTimeout']});
  let clock = 1000;
  t.mock.method(performance, 'now', () => clock);
  const pendingFrame = deferred();
  let reads = 0;
  const {toggle, screen, key} = setup(t, {
    read:async () => ++reads === 2 ? pendingFrame.promise : frame(),
  });
  await flush();
  toggle.click();
  await flush();
  t.mock.timers.tick(0);
  assert.equal(reads, 2);
  key(screen, 'a');
  await flush();
  clock += 120;
  pendingFrame.resolve(frame());
  await flush();
  t.mock.timers.tick(0);
  assert.equal(reads, 3);
});

test('hiding the tab releases immediately and cancels queued input across a late input acknowledgment', async t => {
  const delivery = deferred();
  const {toggle, viewer, calls, screen, mode, key, hide} = setup(t, {
    respond:action => action === 'input' ? delivery.promise : undefined,
  });
  await flush();
  toggle.click();
  await flush();
  key(screen, 'a');
  key(screen, 'b');
  hide(true);
  assert.deepEqual(calls.map(call => call.action), ['acquire','input','release']);
  assert.equal(calls[1].signal.aborted, true);
  delivery.resolve({ok:true});
  hide(false);
  await flush();
  assert.equal(mode.textContent, 'Somente leitura');
  assert.equal(toggle.disabled, false);
  assert.equal(calls.length, 3);

  toggle.click();
  await flush();
  viewer.setControlAvailable(false);
  await flush();
  assert.equal(toggle.hidden, true);
  assert.equal(calls.at(-1).action, 'release');
});

test('losing the desktop connection returns the grant and asks for a new one', async t => {
  let disconnected = false;
  const failedFrame = deferred();
  const {dialog, toggle, mode, calls} = setup(t, {
    read:async () => {
      if (disconnected) {
        failedFrame.resolve();
        throw new TypeError();
      }
      return frame();
    },
  });
  await flush();
  toggle.click();
  disconnected = true;
  await failedFrame.promise;
  await flush();
  assert.deepEqual(calls.map(call => call.action), ['acquire','release']);
  assert.equal(toggle.disabled, true);
  assert.equal(dialog.querySelector('img').hidden, true);
  assert.match(mode.textContent, /Conexão com a tela perdida/);
  disconnected = false;
  dialog.querySelector('.ol-computer-state button').click();
  await flush();
  assert.equal(toggle.disabled, false);
  assert.equal(toggle.textContent, 'Assumir controle');
  assert.equal(calls.length, 2);
});

test('a lost heartbeat disarms the keyboard and returns to read-only', async t => {
  t.mock.timers.enable({apis:['setTimeout']});
  const lost = Object.assign(new Error(), {code:'computer_control_lost'});
  const {toggle, calls, screen, mode, key} = setup(t, {
    respond:action => action === 'heartbeat' ? Promise.reject(lost) : undefined,
  });
  await flush();
  toggle.click();
  await flush();
  t.mock.timers.tick(5000);
  await flush();
  assert.deepEqual(calls.map(call => call.action), ['acquire','heartbeat','release']);
  assert.equal(toggle.textContent, 'Assumir controle');
  assert.match(mode.textContent, /controle expirou ou mudou/);
  key(screen, 'x');
  assert.equal(calls.length, 3);
});
