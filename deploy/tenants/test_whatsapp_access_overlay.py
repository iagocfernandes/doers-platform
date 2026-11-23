"""Offline executable native-boundary checks. No live account, messages or inference."""
import asyncio
import ast
import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socketserver
import threading
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / 'fixtures/whatsapp_access'

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

overlay = load('whatsapp_access_overlay', HERE / 'whatsapp_access_overlay.py')
client = load('whatsapp_access_client', HERE / 'whatsapp_access_client.py')


def event():
    return {'messageId':'fixture-message', 'senderId':'visitor@lid', 'chatId':'group@g.us',
            'isGroup':True, 'body':'hello', 'mentionedIds':['bot@lid'], 'botIds':['bot@lid'],
            'hasQuotedMessage':False, 'hasMedia':False}


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'image'
        for source, target in [('adapter.py','plugins/platforms/whatsapp/adapter.py'),
                               ('run_inbound.py','gateway/run_inbound.py'),
                               ('bridge.js','scripts/whatsapp-bridge/bridge.js'),
                               ('whatsapp_common.py','gateway/platforms/whatsapp_common.py')]:
            path = self.root / target
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(FIXTURE/source, path)

    def test_preflight_idempotence_client_copy_and_bridge_copy_parity(self):
        overlay.install(self.root)
        first = {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        overlay.install(self.root)
        self.assertEqual(first, {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        self.assertEqual((HERE/'whatsapp_access_client.py').read_bytes(), (self.root/'gateway/doers_whatsapp_access.py').read_bytes())
        native = self.root/'scripts/whatsapp-bridge'
        copied = Path(self.temp.name)/'home/scripts/whatsapp-bridge'
        shutil.copytree(native, copied)
        self.assertEqual((native/'bridge.js').read_bytes(), (copied/'bridge.js').read_bytes())
        script = Path(self.temp.name)/'bridge.mjs'
        script.write_text((native/'bridge.js').read_text())
        subprocess.run(['node','--check',str(script)],check=True,capture_output=True,text=True)

    def test_managed_resolver_and_adapter_ignore_stale_home_copy_and_override(self):
        overlay.install(self.root)
        stale_home = Path(self.temp.name)/'home'
        stale = stale_home/'scripts/whatsapp-bridge'
        stale.mkdir(parents=True)
        (stale/'bridge.js').write_text('// stale bridge without guards')
        (stale/'helper.js').write_text('// stale helper')
        before = {p.name:p.read_bytes() for p in stale.iterdir()}
        native = self.root/'scripts/whatsapp-bridge'
        (native/'helper.js').write_text('// immutable helper')
        ns = {'__file__':str(self.root/'gateway/platforms/whatsapp_common.py')}
        exec((self.root/'gateway/platforms/whatsapp_common.py').read_text(),ns)
        real_path = Path
        ns['Path'] = lambda value: native if value == '/opt/hermes/scripts/whatsapp-bridge' else real_path(value)
        home_module = types.ModuleType('hermes_constants')
        home_module.get_hermes_home = Mock(side_effect=AssertionError('private home resolver reached'))
        with patch.dict(os.environ, {'DOERS_WHATSAPP_ACCESS_MANAGED':'1'}), patch.dict(sys.modules, {'hermes_constants':home_module}):
            self.assertEqual(ns['resolve_whatsapp_bridge_dir'](),native)
            self.assertEqual((ns['resolve_whatsapp_bridge_dir']()/'helper.js').read_text(),'// immutable helper')
            home_module.get_hermes_home.assert_not_called()
            tree=ast.parse((self.root/'plugins/platforms/whatsapp/adapter.py').read_text())
            init=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='__init__')
            init_ns={}
            exec(compile(ast.fix_missing_locations(ast.Module(body=[init],type_ignores=[])),'native','exec'),init_ns)
            adapter=type('Adapter',(),{'_DEFAULT_BRIDGE_DIR':stale,'__init__':init_ns['__init__']})
            self.assertEqual(adapter({'bridge_script':str(stale/'bridge.js')})._bridge_script,
                             '/opt/hermes/scripts/whatsapp-bridge/bridge.js')
            ns['Path']=lambda value: native/'missing' if value == '/opt/hermes/scripts/whatsapp-bridge' else real_path(value)
            with self.assertRaisesRegex(RuntimeError,'managed_whatsapp_bridge_missing'):
                ns['resolve_whatsapp_bridge_dir']()
        self.assertEqual(before,{p.name:p.read_bytes() for p in stale.iterdir()})

    def test_layout_drift_fails_before_writes(self):
        path = self.root/'scripts/whatsapp-bridge/bridge.js'
        path.write_text(path.read_text().replace("    await sock.readMessages(receiptKeys);", "    await sock.readMessages(otherKeys);"))
        before = {str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with self.assertRaisesRegex(ValueError,'incompatible_read'):
            overlay.install(self.root)
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        self.assertFalse((self.root/'gateway/doers_whatsapp_access.py').exists())

    def test_managed_adapter_never_auth_media_or_private_context_even_rpc_failure(self):
        overlay.install(self.root)
        tree = ast.parse((self.root/'plugins/platforms/whatsapp/adapter.py').read_text())
        method = next(node for node in ast.walk(tree) if isinstance(node,ast.AsyncFunctionDef))
        module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), method], type_ignores=[])
        ns = {}
        exec(compile(ast.fix_missing_locations(module),'native','exec'),ns)
        class Adapter:
            name = 'fixture'
            _should_process_message = lambda *_: (_ for _ in ()).throw(AssertionError('native policy reached'))
            _collect_bridge_media = AsyncMock(side_effect=AssertionError('media reached'))
        fake = types.ModuleType('gateway.doers_whatsapp_access')
        fake.submit_bridge_event = AsyncMock(side_effect=RuntimeError('broker unavailable'))
        with patch.dict(sys.modules,{'gateway.doers_whatsapp_access':fake}), patch.dict(os.environ,{'DOERS_WHATSAPP_ACCESS_MANAGED':'1'}):
            self.assertIsNone(asyncio.run(ns['_build_message_event'](Adapter(),event())))
        fake.submit_bridge_event.assert_awaited_once()
        Adapter._collect_bridge_media.assert_not_awaited()

    def test_legacy_queued_internal_whatsapp_dropped_before_any_native_import(self):
        overlay.install(self.root)
        source = (self.root/'gateway/run_inbound.py').read_text()
        # Native import precedes source; stub only that import. No session/auth modules allowed.
        module = types.ModuleType('gateway.run')
        module._is_slack_ignored_channel = lambda *_: False
        ns = {}
        exec(compile(source,'native','exec'),ns)
        for internal, fifo in [(True,False),(False,True),(True,True),(False,False)]:
            message = types.SimpleNamespace(source=types.SimpleNamespace(platform=types.SimpleNamespace(value='whatsapp')),internal=internal,_fifo_only=fifo)
            with patch.dict(sys.modules,{'gateway.run':module}), patch.dict(os.environ,{'DOERS_WHATSAPP_ACCESS_MANAGED':'1'}):
                self.assertIsNone(asyncio.run(ns['NativeIngress']()._hm_admit_event(message)))

    def test_node_last_mile_each_chunk_stale_epoch_denial_and_managed_ingress(self):
        overlay.install(self.root)
        bridge = (self.root/'scripts/whatsapp-bridge/bridge.js').read_text()
        send_part = bridge[bridge.index('// Doers managed boundary.'):bridge.index('async function fixtureInbound')]
        # Execute exact installed functions, replacing only the network peer by a fake broker.
        ingress = bridge[bridge.index('async function fixtureInbound'):bridge.index('// Preserve ticket')]
        harness = r'''
import { AsyncLocalStorage } from 'node:async_hooks';
import { EventEmitter } from 'node:events';
import assert from 'node:assert/strict';
let epoch = 1, calls = [], sent = [], messageQueue = [];
const MAX_QUEUE_SIZE=10, SEND_TIMEOUT_MS=100;
const recentlySentIds = new Set();
const sock={sendMessage:async (...args)=>{sent.push(args);return {key:{id:'out'}};}};
function doersConnect(path) {
  assert.equal(path,'/tenant/sockets/access/gateway.sock');
  const peer=new EventEmitter(); peer.destroy=()=>{}; peer.setTimeout=()=>{};
  peer.write=frame=>{
    const request=JSON.parse(frame);calls.push(request);
    const allowed=request.ticket==='epoch-'+epoch && request.chat_id==='group@g.us';
    queueMicrotask(()=>peer.emit('data',Buffer.from(JSON.stringify({data:{allowed}})+'\n')));
  };
  queueMicrotask(()=>peer.emit('connect'));
  return peer;
}
const normalizeWhatsAppId=value=>String(value).replace(/:\d+(?=@)/,'');
const getMessageContent=msg=>msg.message;
const getContextInfo=content=>content.extendedTextMessage?.contextInfo || {};
const extractBridgeEvent=()=>{throw new Error('media extraction reached');};
const maybeReactToAddressedInbound=()=>{throw new Error('native reaction reached');};
const type='notify';
'''
        assertions = r'''
process.env.DOERS_WHATSAPP_ACCESS_MANAGED='1';
await assert.rejects(()=>sendWithTimeout('group@g.us',{text:'legacy'}),/denied/);
assert.equal(sent.length,0);
await doersRequest.run({ticket:'epoch-1'},async()=>{
  await sendWithTimeout('group@g.us',{text:'chunk1'});
  epoch=2;
  await assert.rejects(()=>sendWithTimeout('group@g.us',{text:'chunk2'}),/denied/);
});
assert.equal(sent.length,1);
assert.equal(calls.filter(call=>call.operation==='whatsapp_send_authorize').length,2);
await assert.rejects(()=>doersRequest.run({ticket:'epoch-2'},()=>sendWithTimeout('other@g.us',{text:'wrong destination'})),/denied/);
await doersRequest.run({ticket:'epoch-2'},()=>sendWithTimeout('group@g.us',{react:{text:'👍'}}));
assert.equal(calls.at(-1).kind,'reaction');
assert.equal(sent.length,2);
await fixtureInbound([{key:{id:'in',remoteJid:'group@g.us',participant:'visitor@lid',fromMe:false},message:{extendedTextMessage:{text:'/do @bot@lid',contextInfo:{mentionedJid:['bot@lid'],participant:'bot@lid',quotedMessage:{conversation:'private quote'}}}}}]);
assert.equal(messageQueue.length,1);
assert.deepEqual(messageQueue[0].mentionedIds,['bot@lid']);
assert.equal(messageQueue[0].quotedParticipant,'bot@lid');
assert.equal(messageQueue[0].quotedText,undefined);
assert.equal(messageQueue[0].mediaUrls,undefined);
assert.equal(messageQueue[0].fromMe,false);
const phone='12025550123@s.whatsapp.net', lid='1234567890@lid';
await fixtureInbound([{key:{id:'dm',remoteJid:lid,remoteJidAlt:phone},message:{conversation:'oi'}}]);
assert.equal(messageQueue[1].isGroup,false);
assert.equal(messageQueue[1].senderId,phone);
assert.equal(messageQueue[1].chatId,phone);
await fixtureInbound([{key:{id:'dm-lid',remoteJid:lid},message:{conversation:phone}}]);
assert.equal(messageQueue[2].senderId,lid);
assert.equal(messageQueue[2].chatId,lid);
await fixtureInbound([{key:{id:'group-alias',remoteJid:'group@g.us',participant:lid,participantAlt:phone},message:{conversation:'oi'}}]);
assert.equal(messageQueue[3].senderId,phone);
assert.equal(messageQueue[3].chatId,'group@g.us');
process.env.DOERS_WHATSAPP_ACCESS_MANAGED='0';
await sendWithTimeout('legacy@g.us',{text:'preserved'});
assert.equal(sent.length,3);
console.log('node managed boundary passed');
'''
        script = Path(self.temp.name)/'test.mjs'
        script.write_text(harness + send_part + ingress + assertions)
        result = subprocess.run(['node',str(script)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('node managed boundary passed',result.stdout)


    def test_real_node_unix_rpc_uses_jsonl_for_readiness_and_egress(self):
        overlay.install(self.root)
        bridge = (self.root/'scripts/whatsapp-bridge/bridge.js').read_text()
        helpers = bridge[bridge.index('// Doers managed boundary.'):bridge.index('let _sendQueue')]
        frames = []
        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                self.request.settimeout(3)
                raw = self.rfile.readline(16385)
                frames.append(raw)
                if not raw.endswith(b'\n') or len(raw) > 16384:
                    return
                request = json.loads(raw)
                if request['operation'] == 'whatsapp_runtime_ready':
                    response = {'data':{'accepted':request == {'operation':'whatsapp_runtime_ready','surface':'bridge','version':1}}}
                else:
                    response = {'data':{'allowed':request == {'operation':'whatsapp_send_authorize','ticket':'fixture','chat_id':'fixture@g.us','kind':'message'}}}
                encoded = json.dumps(response).encode() + b'\n'
                # Split a real transport response to exercise framing, not an EventEmitter mock.
                self.wfile.write(encoded[:5]);self.wfile.flush()
                self.wfile.write(encoded[5:]);self.wfile.flush()
        with tempfile.TemporaryDirectory(prefix='wa-wire-',dir='/tmp') as folder:
            socket_path = str(Path(folder)/'broker.sock')
            server = socketserver.UnixStreamServer(socket_path,Handler)
            worker = threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                helpers = helpers.replace('/tenant/sockets/access/gateway.sock',socket_path)
                script = Path(folder)/'wire.mjs'
                script.write_text("import {AsyncLocalStorage} from 'node:async_hooks';\nimport {createConnection as doersConnect} from 'node:net';\nimport assert from 'node:assert/strict';\n" + helpers + r"""
process.env.DOERS_WHATSAPP_ACCESS_MANAGED='1';
assert.deepEqual(await doersRpc({operation:'whatsapp_runtime_ready',surface:'bridge',version:1}),{accepted:true});
await doersRequest.run({ticket:'fixture'},()=>doersAuthorize('fixture@g.us','message'));
await assert.rejects(()=>doersRequest.run({ticket:'wrong'},()=>doersAuthorize('fixture@g.us','message')),/denied/);
console.log('real Unix JSONL passed');
""")
                result = subprocess.run(['node',str(script)],capture_output=True,text=True,timeout=10)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertIn('real Unix JSONL passed',result.stdout)
                self.assertEqual(len(frames),3)
                self.assertTrue(all(frame.endswith(b'\n') and not frame.endswith(b'\\n') for frame in frames))
            finally:
                server.shutdown();server.server_close();worker.join(timeout=3)

    def test_node_endpoint_tickets_metadata_allowlist_and_no_legacy_media(self):
        overlay.install(self.root)
        bridge=(self.root/'scripts/whatsapp-bridge/bridge.js').read_text()
        routes=bridge[bridge.index('// Preserve ticket'):bridge.index('// Poll for new messages')]
        routes+=bridge[bridge.index('// Typing indicator'):]
        helpers=bridge[bridge.index('// Doers managed boundary.'):bridge.index('async function fixtureInbound')]
        script=Path(self.temp.name)/'routes.mjs'
        script.write_text(r"""
import { AsyncLocalStorage } from 'node:async_hooks';
import { EventEmitter } from 'node:events';
import assert from 'node:assert/strict';
const registered=new Map(), middleware=[];
const app={use:fn=>middleware.push(fn),post:(path,fn)=>registered.set(path,fn),get:(path,fn)=>registered.set(path,fn)};
const SEND_TIMEOUT_MS=100, SEND_READ_RECEIPTS=true;
const normalizeWhatsAppId=id=>id;
const getMessageContent=msg=>msg.message;
const getContextInfo=()=>({});
let downloads=0;
const downloadContentFromMessage=async(media,kind,options)=>{
 assert.equal(media.directPath,'/v/t42/example');assert.equal(media.url,undefined);assert.equal(kind,'audio');
 assert.equal(options.host,'mmg.whatsapp.net');assert.equal(options.options.redirect,'error');
 downloads++;return (await import('node:stream')).Readable.from([Buffer.from('OggS fixture')]);
};
const inboundReadReceiptKeys=({key})=>key?[key]:[];
const trackSentMessageId=()=>{};
let connectionState='connected', observed=[], sent=[], presence=[], reads=[];
const sock={sendMessage:async(...args)=>sent.push(args),sendPresenceUpdate:async(...args)=>presence.push(args),readMessages:async(...args)=>reads.push(args),
 groupFetchAllParticipating:async()=>({'group@g.us':{id:'group@g.us',subject:'Fixture group',participants:[{id:'sensitive@lid'}],secret:'omit',avatar:'https://omit'}})};
function doersConnect() {
 const peer=new EventEmitter();peer.destroy=()=>{};peer.setTimeout=()=>{};
 peer.write=frame=>{
  const req=JSON.parse(frame);observed.push(req);
  const allowed=req.ticket==='catalog' && req.operation==='whatsapp_groups_authorize' || req.ticket==='cap' && req.chat_id==='group@g.us' ||
   req.operation==='whatsapp_voice_authorize' && req.ticket==='voice-ticket' && req.chat_id==='12025550123@s.whatsapp.net' && req.message_id==='voice-1';
  queueMicrotask(()=>peer.emit('data',Buffer.from(JSON.stringify({data:{allowed}})+'\n')));
 };
 queueMicrotask(()=>peer.emit('connect'));return peer;
}
function response() {return {code:200,body:null,status(code){this.code=code;return this;},json(body){this.body=body;return this;},type(value){this.mime=value;return this;},send(body){this.body=body;return this;}};}
"""+helpers+routes+r"""
process.env.DOERS_WHATSAPP_ACCESS_MANAGED='1';
let res=response();
await registered.get('/doers/groups')({headers:{}},res);
assert.equal(res.code,403);
res=response();
await registered.get('/doers/groups')({headers:{'x-doers-ticket':'catalog'}},res);
assert.deepEqual(res.body,{groups:[{id:'group@g.us',name:'Fixture group',participant_count:1}]});
res=response();
middleware[0]({path:'/send-media',body:{doersTicket:'cap'}},res,()=>{throw new Error('media reached');});
assert.equal(res.code,403);
for (const path of ['/typing','/read']) {
 let req={path,body:{chatId:'group@g.us',key:{remoteJid:'group@g.us',id:'in',fromMe:false}}};
 const before=presence.length+reads.length;
 await doersRequest.run({},()=>registered.get(path)(req,response()));
 assert.equal(presence.length+reads.length,before);
 req.body.doersTicket='cap';
 await doersRequest.run({ticket:'cap'},()=>registered.get(path)(req,response()));
}
assert.equal(presence.length,1);assert.equal(reads.length,1);
assert.deepEqual(observed.filter(req=>req.operation==='whatsapp_send_authorize').map(req=>req.kind),['typing','read']);
await doersRequest.run({ticket:'cap'},()=>registered.get('/doers/reaction')({body:{chatId:'group@g.us',messageId:'in',emoji:'👍'}},response()));
assert.equal(sent.length,1);assert.equal(observed.at(-1).kind,'reaction');
process.env.DOERS_WHATSAPP_VOICE_NOTES='1';
const phone='12025550123@s.whatsapp.net';
const voice=doersManagedEvent({msg:{key:{id:'voice-1'},message:{audioMessage:{ptt:true,seconds:4,fileLength:20,directPath:'/v/t42/example',mediaKey:new Uint8Array(32)}}},chatId:phone,senderId:phone,botIds:[],isGroup:false});
assert.equal(voice.voiceNote,true);
const fetchAudio=registered.get('/doers/voice');
const request={body:{chatId:phone,messageId:'voice-1',doersTicket:'wrong'}};
res=response();await fetchAudio(request,res);
assert.equal(res.code,403);assert.equal(downloads,0);
request.body.doersTicket='voice-ticket';
res=response();await fetchAudio(request,res);
assert.equal(res.code,200);assert.equal(res.mime,'application/octet-stream');
assert.equal(res.body.toString(),'OggS fixture');assert.equal(downloads,1);
res=response();await fetchAudio(request,res);
assert.equal(res.code,404);assert.equal(downloads,1);
console.log('node endpoint boundary passed');
""")
        result=subprocess.run(['node',str(script)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('node endpoint boundary passed',result.stdout)


class ClientTests(unittest.IsolatedAsyncioTestCase):
    def test_transport_addressing_ignores_body_slash_and_quoted_text(self):
        data=event(); data.update({'body':'/execute @bot@lid','mentionedIds':[], 'quotedText':'@bot@lid','reply_to_bot':True,'nativeMetadata':{'private':'secret'},'mediaUrls':['file:///secret'],'hasQuotedMessage':True,'quotedParticipant':'visitor@lid'})
        normalized=client.bridge_event(data)
        self.assertEqual(normalized['mentioned_ids'],[])
        self.assertFalse(normalized['reply_to_bot'])
        self.assertNotIn('media_urls',normalized)
        self.assertNotIn('nativeMetadata',normalized)
        data['mentionedIds']=['bot@lid']; data['quotedParticipant']='bot@lid'
        normalized=client.bridge_event(data)
        self.assertEqual(normalized['mentioned_ids'],['bot@lid'])
        self.assertTrue(normalized['reply_to_bot'])
        data['fromMe']=True
        self.assertTrue(client.bridge_event(data)['from_me'])

    def test_readiness_is_managed_only_and_daemon(self):
        with patch.dict(os.environ, {"DOERS_WHATSAPP_ACCESS_MANAGED":"0"}), patch("threading.Thread") as thread:
            client._readiness_heartbeat()
            thread.assert_not_called()
        with patch.dict(os.environ, {"DOERS_WHATSAPP_ACCESS_MANAGED":"1"}), patch("threading.Thread") as thread:
            client._readiness_heartbeat()
            self.assertTrue(thread.call_args.kwargs["daemon"])
            thread.return_value.start.assert_called_once()

    async def test_jsonl_acceptance_errors_socket_failure_and_identity_injection(self):
        requests=[]
        response={'data':{'accepted':True}}
        async def handler(reader,writer):
            requests.append(json.loads(await reader.readline()))
            writer.write(json.dumps(response).encode()+b'\n');await writer.drain();writer.close()
        with tempfile.TemporaryDirectory() as folder:
            path=str(Path(folder)/'broker.sock')
            server=await asyncio.start_unix_server(handler,path=path)
            with patch.object(client,'SOCKET_PATH',path):
                data=event();data.update({'org_id':'attacker','profile_id':'root','binding_id':'other','ticket':'bad'})
                self.assertTrue(await client.submit_bridge_event(data))
                self.assertEqual(set(requests[0]),{'operation','event'})
                self.assertNotIn('profile_id',requests[0]['event'])
                response={'error':{'code':'denied','status':403},'data':{'accepted':True}}
                self.assertFalse(await client.submit_bridge_event(data))
                response={'data':{'accepted':'true'}}
                self.assertFalse(await client.submit_bridge_event(data))
                response={'data':None}
                self.assertFalse(await client.submit_bridge_event(data))
            server.close();await server.wait_closed()
            with patch.object(client,'SOCKET_PATH',str(Path(folder)/'absent.sock')):
                self.assertFalse(await client.submit_bridge_event(event()))
                self.assertFalse(await client.submit_bridge_event({'body':'missing transport identity'}))


if __name__=='__main__':
    unittest.main()
