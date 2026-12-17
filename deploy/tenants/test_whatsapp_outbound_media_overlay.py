"""Exercise the managed bridge handler with a local Baileys stand-in."""
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from whatsapp_outbound_media_overlay import MEDIA_GUARD, MEDIA_ROUTE, REACTION_ROUTE


class MediaOverlayTests(unittest.TestCase):
    def test_native_and_document_payloads_require_the_origin_media_ticket(self):
        program = """
import assert from 'node:assert/strict';
import {AsyncLocalStorage} from 'node:async_hooks';
let handlers, sent = [], ticketValid = true;
const app = {post(path, ...callbacks) { assert.equal(path, '/doers/media'); handlers = callbacks; }};
const express = {raw: options => {assert.equal(options.limit,20*1024*1024); return options;}};
const doersRequest = new AsyncLocalStorage(), doersManaged = () => true;
const sock = {}, connectionState = 'connected', trackSentMessageId = () => {};
const token = 't'.repeat(40), origin = '120363000000000@g.us';
async function doersAuthorize(chat, kind) {
  assert.equal(kind, 'media');
  assert.equal(doersRequest.getStore().ticket, token);
  if (!ticketValid || chat !== origin) throw Error('denied');
}
async function sendWithTimeout(chatId, payload) {
""" + MEDIA_GUARD + """
  sent.push(payload); return {key:{id:'receipt'}};
}
""" + MEDIA_ROUTE.removesuffix(REACTION_ROUTE) + """
async function send(name, mime, kind, overrides = {}) {
  const values = {'X-Doers-Chat':origin, 'X-Doers-Ticket':token, 'X-Doers-Media-Kind':kind,
    'X-Doers-Mime':mime, 'X-Doers-Filename':encodeURIComponent(name), ...overrides};
  const req = {body:Buffer.from([0,255,11]), is:type => type === 'application/octet-stream', get:k=>values[k]};
  const res = {code:200, status(n){this.code=n; return this;}, json(result){this.result=result;return this;}};
  let accepted=false; handlers[0](req,res,()=>{accepted=true;});
  if (accepted) await handlers[2](req,res);
  return res;
}
for (const [name,mime,kind,result] of [
    ['relatório.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','document','document'],
    ['arquivo.novo','application/octet-stream','document','document'],['foto.png','image/png','image','image'],
    ['áudio.ogg','audio/ogg','audio','audio'],['filme.mp4','video/mp4','video','video'],
    ['imagem.tiff','image/tiff','image','document']]) {
  const res = await send(name, mime, kind);
  assert.deepEqual(res.result, {success:true,messageId:'receipt'});
  const payload=sent.at(-1);
  assert.deepEqual(payload[result], Buffer.from([0,255,11]));
  assert.equal(payload.mimetype,mime);
  if(result==='document') assert.equal(payload.fileName,name);
}
const count=sent.length;
assert.equal((await send('../inválido','text/plain','document')).code,400);
assert.equal((await send('a','text/plain','document',{'X-Doers-Ticket':''})).code,403);
assert.equal((await send('a','text/plain','document',{'X-Doers-Chat':'outro'})).code,502);
ticketValid=false;
assert.equal((await send('a','text/plain','document')).code,502);
assert.equal(sent.length,count);
"""
        result = subprocess.run(['node', '--input-type=module', '-'], input=program,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
