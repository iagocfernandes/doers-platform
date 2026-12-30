"""Prova dos canais do Steve em um Hermes real: WhatsApp, Slack e contas conectadas (MCP).

Sobe o gateway com a configuração na mesma forma da do Steve. A ponte do WhatsApp é a de verdade,
em Node, com o ajuste de reações; só o servidor do WhatsApp, o do Slack, o das contas e o modelo
são falsos. As contas já chegam com o login guardado no formato da 0.23.1, uma delas vencida.

    PYTHONPATH="$PWD:$HERMES" "$HERMES/.venv/bin/python" scripts/native-channels-smoke.py "$HERMES"

Precisa do Node, dos extras `slack` e `mcp` do Hermes e de `npm ci` em scripts/whatsapp-bridge.
Trabalha em uma cópia do código; o Hermes apontado não muda.
"""
import asyncio
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from aiohttp import WSMsgType, web

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / 'deploy/hermes_patches/whatsapp-reacoes'
BOT, BOT_LID, OTHER = '15550001111@s.whatsapp.net', '99990001111@lid', '15550109999@s.whatsapp.net'
GROUP, PLAIN = '120363000000000001@g.us', '120363000000000002@g.us'  # Só o primeiro tem a reação ligada.
CHANNEL, CLOSED, PERSON, STRANGER = 'C0FICTICIO1', 'C0FICTICIO2', 'U0PESSOA01', 'U0ESTRANHO'

# Mantém a biblioteca real para tudo, menos para a conexão com o WhatsApp.
BAILEYS = r'''
export * from '../baileys-real/lib/index.js';
import { EventEmitter } from 'node:events';
import { appendFileSync, readdirSync, readFileSync, unlinkSync } from 'node:fs';
const box = process.env.HERMES_HOME + '/../whatsapp-ficticio';
export const fetchLatestBaileysVersion = async () => ({ version: [2, 3000, 1], isLatest: true });
export const fetchLatestWaWebVersion = fetchLatestBaileysVersion;
export function makeWASocket() {
  const ev = new EventEmitter();
  let count = 0;
  setTimeout(() => ev.emit('connection.update', { connection: 'open' }), 200);
  setInterval(() => {
    for (const name of readdirSync(box).filter(n => n.endsWith('.json')).sort()) {
      const messages = JSON.parse(readFileSync(`${box}/${name}`, 'utf8'));
      unlinkSync(`${box}/${name}`);
      ev.emit('messages.upsert', { type: 'notify', messages });
    }
  }, 100);
  const known = {
    ev, ws: new EventEmitter(), user: { id: '15550001111:1@s.whatsapp.net', lid: '99990001111:1@lid', name: 'Steve' },
    sendMessage: async (chatId, payload) => {
      appendFileSync(`${box}/enviadas.jsonl`, JSON.stringify({ chatId, ...payload }) + '\n');
      return { key: { id: `SAIDA${++count}`, remoteJid: chatId, fromMe: true }, message: { conversation: payload.text || '' } };
    },
    groupMetadata: async id => ({ id, subject: 'Grupo fictício', participants: [{ id: '15550001111@s.whatsapp.net' }, { id: '15550109999@s.whatsapp.net' }] }),
  };
  return new Proxy(known, { get: (target, name) => name in target ? target[name] : name === 'then' ? undefined : async () => undefined });
}
'''
# O Hermes só usa o Node que ele mesmo instala, e a biblioteca do Slack só fala com slack.com.
LAUNCH = r'''
import runpy, sys
import hermes_constants
from slack_sdk.web.async_client import AsyncWebClient
node, source, slack, *arguments = sys.argv[1:]
find = hermes_constants.find_node_executable
hermes_constants.find_node_executable = lambda command: node if command == 'node' else find(command)
original = AsyncWebClient.__init__
def pointed(self, *args, **kwargs):
    original(self, *args, **(kwargs | {'base_url': slack}))
AsyncWebClient.__init__ = pointed
sys.argv = [source + '/hermes', *arguments]
runpy.run_path(sys.argv[0], run_name='__main__')
'''
# Tira a fila de envio da ponte e mede: a segunda mensagem espera a primeira e ainda cabe no próprio limite.
QUEUE = r'''
import { readFileSync } from 'node:fs';
const text = readFileSync(process.argv[2], 'utf8');
const pick = name => { const at = text.indexOf(`function ${name}(`); return text.slice(at, text.indexOf('\n}\n', at) + 2); };
const chain = text.match(/^let \w*[qQ]ueue\w* = Promise\.resolve\(\);$/m)[0];
process.on('unhandledRejection', () => {});
const send = new Function('SEND_TIMEOUT_MS', 'sock', `${chain}\n${pick('enqueueSend')}\n${pick('sendWithTimeout')}\nreturn sendWithTimeout;`)(
  300, { sendMessage: () => new Promise(done => setTimeout(() => done('ok'), 200)) });
const results = await Promise.allSettled([send('a', {}), send('b', {})]);
console.log(results.map(r => r.status).join(','));
'''


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), ROOT / f'scripts/{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Outside:
    """O lado de fora: Slack e três contas MCP com login, tudo em um servidor local."""

    def __init__(self):
        self.posts, self.refreshes, self.used, self.refused, self.sockets = [], [], [], [], []
        # Acesso aceito agora por conta; a de nome `vencida` só volta com a renovação.
        self.access = {'valida': 'acesso-valida', 'vencida': 'acesso-novo', 'filtrada': 'acesso-filtrada'}
        self.refresh = {'vencida': 'renova-1'}
        self.loop, ready = asyncio.new_event_loop(), threading.Event()

        async def start():
            app = web.Application()
            app.router.add_route('*', '/api/{method}', self.slack)
            app.router.add_get('/ws', self.socket)
            app.router.add_route('*', '/mcp/{name}', self.mcp)
            app.router.add_post('/token/{name}', self.token)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, '127.0.0.1', 0)
            await site.start()
            self.port = site._server.sockets[0].getsockname()[1]
            ready.set()

        def run():
            asyncio.set_event_loop(self.loop)
            self.loop.run_until_complete(start())
            self.loop.run_forever()
        threading.Thread(target=run, daemon=True).start()
        assert ready.wait(10), 'servidor falso não subiu'
        self.url = f'http://127.0.0.1:{self.port}'

    async def slack(self, request):
        method = request.match_info['method']
        data = dict(await request.post()) if request.content_type != 'application/json' else await request.json()
        if method == 'apps.connections.open':
            return web.json_response({'ok': True, 'url': f'ws://127.0.0.1:{self.port}/ws'})
        if method == 'auth.test':
            return web.json_response({'ok': True, 'url': 'https://ficticio.slack.com/', 'team': 'Fictícia', 'team_id': 'T0FICTICIO',
                                      'user': 'steve', 'user_id': 'U0STEVE001', 'bot_id': 'B0STEVE001'})
        if method.startswith('chat.') and 'delete' not in method:
            self.posts.append(dict(data, method=method))
        return web.json_response({'ok': True, 'ts': f'{time.time():.6f}', 'channel': data.get('channel'), 'messages': [], 'members': [],
                                  'user': {'id': data.get('user'), 'name': 'pessoa', 'profile': {'display_name': 'Pessoa'}},
                                  'message': {'ts': '1.1', 'text': ''}, 'response_metadata': {'next_cursor': ''}})

    async def socket(self, request):
        stream = web.WebSocketResponse()
        await stream.prepare(request)
        await stream.send_json({'type': 'hello', 'num_connections': 1, 'connection_info': {'app_id': 'A0FICTICIO'}})
        self.sockets.append(stream)
        async for message in stream:
            if message.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                break
        self.sockets.remove(stream)
        return stream

    def say(self, text, channel=CHANNEL, user=PERSON, kind='channel', event='message'):
        stamp = f'{time.time():.6f}'
        payload = {'type': 'event_callback', 'team_id': 'T0FICTICIO', 'api_app_id': 'A0FICTICIO', 'event_id': 'Ev' + uuid4().hex[:10],
                   'event_time': int(time.time()), 'authorizations': [{'team_id': 'T0FICTICIO', 'user_id': 'U0STEVE001', 'is_bot': True}],
                   'event': {'type': event, 'channel': channel, 'user': user, 'text': text, 'ts': stamp, 'event_ts': stamp,
                             'team': 'T0FICTICIO', 'channel_type': kind}}
        envelope = {'type': 'events_api', 'envelope_id': str(uuid4()), 'accepts_response_payload': False, 'payload': payload}
        asyncio.run_coroutine_threadsafe(self.sockets[-1].send_json(envelope), self.loop).result(5)
        return stamp

    async def token(self, request):
        name, data = request.match_info['name'], await request.post()
        self.refreshes.append((name, data.get('grant_type'), data.get('refresh_token') == self.refresh.get(name)))
        if data.get('grant_type') != 'refresh_token' or data.get('refresh_token') != self.refresh.get(name):
            return web.json_response({'error': 'invalid_grant'}, status=400)
        self.refresh[name] = 'renova-2'  # A renovação vale uma vez só, como nos serviços reais.
        return web.json_response({'access_token': self.access[name], 'token_type': 'Bearer', 'expires_in': 3600, 'refresh_token': 'renova-2'})

    async def mcp(self, request):
        name = request.match_info['name']
        if request.headers.get('Authorization') != 'Bearer ' + self.access[name]:
            self.refused.append(name)
            return web.Response(status=401, headers={'WWW-Authenticate': 'Bearer'})
        if request.method != 'POST':
            return web.Response(status=405)
        body = await request.json()
        method, params = body.get('method'), body.get('params') or {}
        if 'id' not in body:
            return web.Response(status=202)
        if method == 'initialize':
            result = {'protocolVersion': params['protocolVersion'], 'capabilities': {'tools': {}}, 'serverInfo': {'name': name, 'version': '1'}}
        elif method == 'tools/list':
            result = {'tools': [{'name': tool, 'description': f'{tool} em {name}', 'inputSchema': {
                'type': 'object', 'properties': {'texto': {'type': 'string'}}}} for tool in ('buscar', 'apagar')]}
        elif method == 'tools/call':
            self.used.append((name, params['name'], params.get('arguments')))
            result = {'content': [{'type': 'text', 'text': f'dado-ficticio-{name}'}], 'isError': False}
        elif method == 'ping':
            result = {}
        else:
            return web.json_response({'jsonrpc': '2.0', 'id': body['id'], 'error': {'code': -32601, 'message': 'não há'}})
        return web.json_response({'jsonrpc': '2.0', 'id': body['id'], 'result': result})

    def logins(self, folder):
        """Os três arquivos que a 0.23.1 grava por conta em mcp-tokens."""
        folder.mkdir(mode=0o700)
        for name, access in self.access.items():
            expired = name == 'vencida'
            files = {'.json': {'access_token': 'acesso-antigo' if expired else access, 'token_type': 'Bearer', 'expires_in': 3600,
                               'refresh_token': self.refresh.get(name, 'renova-x'), 'hermes_issuer': self.url,
                               'expires_at': time.time() + (-600 if expired else 86400)},
                     '.client.json': {'client_id': 'cliente-ficticio', 'redirect_uris': ['http://127.0.0.1:8765/callback'],
                                      'token_endpoint_auth_method': 'none', 'grant_types': ['authorization_code', 'refresh_token'],
                                      'response_types': ['code'], 'client_name': 'Hermes Agent'},
                     '.meta.json': {'issuer': self.url, 'authorization_endpoint': self.url + '/authorize',
                                    'token_endpoint': f'{self.url}/token/{name}', 'response_types_supported': ['code'],
                                    'grant_types_supported': ['authorization_code', 'refresh_token'],
                                    'code_challenge_methods_supported': ['S256']}}
            for suffix, value in files.items():
                (folder / (name + suffix)).write_text(json.dumps(value))
                (folder / (name + suffix)).chmod(0o600)


def copy_source(source, target):
    """Cópia do Hermes com o ajuste do Steve e a conexão do WhatsApp trocada pela falsa."""
    heavy = {str(source / name) for name in ('.venv', 'tests', 'tests-js', 'website', 'apps', 'web', 'ui-tui', 'evals', 'node_modules', '.git')}
    shutil.copytree(source, target, symlinks=True, ignore=lambda folder, names: [n for n in names if f'{folder}/{n}' in heavy or n == '__pycache__'])
    bridge = target / 'scripts/whatsapp-bridge'
    subprocess.run(['patch', '-s', '-p1', '-d', str(target), '-i', str(PATCH / 'bridge.patch')], check=True)
    shutil.copy(PATCH / 'addressed_reactions.js', bridge)
    library = bridge / 'node_modules/@whiskeysockets'
    assert (library / 'baileys').is_dir(), 'rode npm ci em scripts/whatsapp-bridge'
    (library / 'baileys').rename(library / 'baileys-real')
    (library / 'baileys').mkdir()
    (library / 'baileys/package.json').write_text('{"name":"@whiskeysockets/baileys","version":"0.0.0","type":"module","main":"index.js"}')
    (library / 'baileys/index.js').write_text(BAILEYS)
    (bridge / 'node_modules/.hermes-pkg-hash').write_text(hashlib.sha256((bridge / 'package.json').read_bytes()).hexdigest()[:16])
    return bridge


def main():
    source, plugin = Path(sys.argv[1]).resolve(), load('native-doers-plugin-smoke')
    base, node = plugin.helpers(), shutil.which('node')
    assert node, 'falta o Node'
    model, outside, done = base.Server(('127.0.0.1', 0), plugin.Model), Outside(), []
    threading.Thread(target=model.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix='doers-canais-', dir='/tmp', ignore_cleanup_errors=True) as temporary:
        root = Path(temporary).resolve()
        home, box, code, port, bridge_port = root / 'hermes', root / 'whatsapp-ficticio', root / 'codigo', base.free_port(), base.free_port()
        session = home / 'platforms/whatsapp/session'
        for folder in (home, box, root / 'casa', session, home / 'whatsapp'):
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        protected = (source / 'scripts/whatsapp-bridge/bridge_auth.js').is_file()  # A partir da 1.0, a ponte só atende quem tem a senha da sessão.
        if protected:  # No servidor, a troca de versão deixa `source` como atalho para a pasta da versão.
            code.symlink_to('codigo-novo')
        bridge = copy_source(source, root / 'codigo-novo' if protected else code)

        queue = root / 'fila.mjs'
        queue.write_text(QUEUE)
        measured = [subprocess.run([node, str(queue), str(folder / 'scripts/whatsapp-bridge/bridge.js')], capture_output=True, text=True,
                                   timeout=20).stdout.strip() for folder in (source, code)]
        assert measured == ['fulfilled,rejected', 'fulfilled,fulfilled'], measured
        done.append('ajuste: encaixa, e a fila de envio não derruba mais a mensagem que só estava esperando')

        (session / 'creds.json').write_text(json.dumps({'registered': True, 'me': {'id': '15550001111:1@s.whatsapp.net'}}))
        (session / 'creds.json').chmod(0o600)
        (home / 'whatsapp/addressed-reactions.json').write_text(json.dumps({'version': 1, 'profileHome': str(home), 'groupIds': [GROUP]}))
        outside.logins(home / 'mcp-tokens')
        remote = lambda name, **extra: {'url': f'{outside.url}/mcp/{name}', 'auth': 'oauth', 'enabled': True} | extra  # noqa: E731
        config = {
            'model': {'provider': 'custom', 'default': 'modelo-ficticio', 'api_key': 'chave-ficticia', 'base_url': f'http://127.0.0.1:{model.server_port}/v1'},
            'gateway': {'multiplex_profiles': True},
            'whatsapp': {'enabled': True, 'require_mention': True, 'group_policy': 'open', 'mention_patterns': [], 'forward_owner_messages': True,
                         'observe_unmentioned_groups': True, 'gateway_restart_notification': False, 'bridge_port': bridge_port},
            'slack': {'enabled': True, 'require_mention': True, 'thread_require_mention': True, 'strict_mention': False, 'reactions': False,
                      'allowed_channels': CHANNEL, 'free_response_channels': '', 'unauthorized_dm_behavior': 'ignore'},
            'platform_toolsets': {'whatsapp': ['hermes-whatsapp'], 'slack': ['hermes-slack']},
            'mcp_servers': {'valida': remote('valida'), 'vencida': remote('vencida'),
                            'filtrada': remote('filtrada', tools={'include': ['buscar'], 'resources': False, 'prompts': False})}}
        try:  # O painel só edita YAML em blocos, como o do Steve.
            from backend.whatsapp_native_policy import yaml_module
            text = yaml_module().safe_dump(config, sort_keys=False)
        except ImportError:
            text = json.dumps(config)
        (home / 'config.yaml').write_text(text)
        (home / '.env').write_text(f'API_SERVER_KEY={secrets.token_urlsafe(32)}\nWHATSAPP_ENABLED=true\nWHATSAPP_MODE=bot\nWHATSAPP_ALLOW_ALL_USERS=true\n'
                                   f'WHATSAPP_DM_POLICY=pairing\nSLACK_BOT_TOKEN=xoxb-ficticio\nSLACK_APP_TOKEN=xapp-ficticio\nSLACK_ALLOWED_USERS={PERSON}\n')
        (home / '.env').chmod(0o600)
        (home / 'SOUL.md').write_text('Agente fictício')
        (root / 'iniciar.py').write_text(LAUNCH)
        past = time.time() - 60  # A leitura da política exige arquivos mais antigos que o gateway.
        for path in (home / 'config.yaml', home / '.env'):
            os.utime(path, (past, past))
        clean = {k: v for k, v in os.environ.items() if k in ('PATH', 'LANG', 'LD_LIBRARY_PATH')}
        clean |= dict(HOME=str(root / 'casa'), HERMES_HOME=str(home), HERMES_DISABLE_LAZY_INSTALLS='1', PYTHONDONTWRITEBYTECODE='1', TMPDIR=str(root),
                      PYTHONPATH=str(code), TZ='America/Sao_Paulo', API_SERVER_HOST='127.0.0.1', API_SERVER_PORT=str(port), NO_PROXY='127.0.0.1,localhost')
        command = [sys.executable, str(root / 'iniciar.py'), node, str(code), outside.url + '/api/']
        log = open(root / 'gateway.log', 'wb')
        running = []

        def start():
            running[:] = [subprocess.Popen([*command, 'gateway', 'run'], cwd=code, env=clean, stdin=subprocess.DEVNULL, stdout=log,
                                           stderr=subprocess.STDOUT, start_new_session=True)]

            def connected():
                assert running[0].poll() is None, 'O gateway encerrou ao iniciar'
                try:
                    state = json.loads((home / 'gateway_state.json').read_text())
                except (OSError, ValueError):
                    return False
                return state.get('pid') == running[0].pid and state.get('gateway_state') == 'running' and all(
                    state['platforms'].get(name, {}).get('state') == 'connected' for name in ('whatsapp', 'slack', 'api_server'))
            base.until(connected, 90, 'os três canais conectados')
            base.until(lambda: outside.sockets, 20, 'conexão com o Slack')

        def stop():
            os.killpg(running[0].pid, signal.SIGTERM)
            running[0].wait(30)
            base.until(lambda: request('health') is None, 10, 'a ponte sair com o gateway')

        def request(path, token=None):
            try:
                with urlopen(Request(f'http://127.0.0.1:{bridge_port}/{path}', headers={'Authorization': 'Bearer ' + token} if token else {}), timeout=5) as answer:
                    return answer.status, json.loads(answer.read())
            except HTTPError as error:
                return error.code, None
            except OSError:
                return None

        def sent():
            path = box / 'enviadas.jsonl'
            return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

        def whatsapp(text, chat, mention=False):
            key = {'remoteJid': chat, 'id': '3EB0' + uuid4().hex[:16].upper(), 'fromMe': False}
            if chat.endswith('@g.us'):
                key['participant'] = OTHER
            content = {'extendedTextMessage': {'text': text, 'contextInfo': {'mentionedJid': [BOT]}}} if mention else {'conversation': text}
            position, name = len(sent()), box / f'{time.time_ns()}'
            name.with_suffix('.tmp').write_text(json.dumps([{'key': key, 'message': content, 'pushName': 'Pessoa', 'messageTimestamp': int(time.time())}]))
            name.with_suffix('.tmp').rename(name.with_suffix('.json'))
            return lambda: [item for item in sent()[position:] if item['chatId'] == chat]

        texts = lambda items: [i['text'] for i in items if 'Resposta de teste' in str(i.get('text')) or 'RESULTADO' in str(i.get('text'))]  # noqa: E731
        reactions = lambda items: [i['react']['text'] for i in items if 'react' in i]  # noqa: E731
        try:
            start()
            done.append('gateway: WhatsApp, Slack e painel conectados com a configuração na forma da do Steve')

            # --- WhatsApp
            got = whatsapp('@15550001111 oi', GROUP, mention=True)
            base.until(lambda: texts(got()), 40, 'resposta à menção no grupo')
            assert reactions(got()) == ['👀'], got()
            other = whatsapp('@15550001111 oi', PLAIN, mention=True)
            base.until(lambda: texts(other()), 40, 'resposta à menção em grupo sem reação')
            assert not reactions(other()), other()
            quiet, private = whatsapp('conversa entre pessoas', GROUP), whatsapp('oi', OTHER)
            base.until(lambda: texts(private()), 40, 'resposta no privado')
            assert not quiet() and not reactions(private()), (quiet(), private())
            done.append('whatsapp: responde à menção e no privado, cala sem menção e reage só no grupo escolhido')

            token = (session / '.bridge-token').read_text().strip() if protected else None
            for path in ('health', 'chat/' + GROUP):
                status, _ = request(path)
                assert status == (401 if protected else 200), (path, status)
            assert request('health', token)[1]['status'] == 'connected' and request('chat/' + GROUP, token)[1]['name'] == 'Grupo fictício'
            done.append('whatsapp: a ponte ' + ('recusa quem não tem a senha da sessão e atende quem tem' if protected else 'atende qualquer programa do servidor'))

            before = len(sent())
            answer = subprocess.run([*command, 'send', '--to', 'whatsapp:' + GROUP, '--json', '--file', '-'], input='Aviso fictício', cwd=code,
                                    env=clean, capture_output=True, text=True, timeout=60)
            assert answer.returncode == 0 and any(i.get('text') == 'Aviso fictício' for i in sent()[before:]), (answer.stdout, answer.stderr[-1500:])
            done.append('whatsapp: `hermes send`, usado pelas rotinas, entrega no grupo')

            # --- Slack
            def replies(position, channel):
                return [p for p in outside.posts[position:] if p.get('channel') == channel]
            position = len(outside.posts)
            stamp = outside.say('<@U0STEVE001> oi', event='app_mention')
            answered = base.until(lambda: [p for p in replies(position, CHANNEL) if 'Resposta de teste' in json.dumps(p, ensure_ascii=False)], 40, 'resposta no Slack')
            assert answered[0].get('thread_ts') == stamp, answered[0]
            position = len(outside.posts)
            outside.say('conversa entre pessoas')
            outside.say('<@U0STEVE001> oi', channel=CLOSED, event='app_mention')
            outside.say('oi', channel='D0ESTRANHO', user=STRANGER, kind='im')
            outside.say('oi', channel='D0PESSOA01', kind='im')
            base.until(lambda: replies(position, 'D0PESSOA01'), 40, 'resposta no privado do Slack')
            time.sleep(3)
            assert not [p for c in (CHANNEL, CLOSED, 'D0ESTRANHO') for p in replies(position, c)], outside.posts[position:]
            done.append('slack: responde à menção na mesma conversa e no privado autorizado; cala sem menção, em canal fora da lista e com estranho')

            # --- Contas conectadas
            for name in ('valida', 'vencida', 'filtrada'):
                got = whatsapp(plugin.order(ferramenta=f'mcp__{name}__buscar', argumentos={'texto': 'x'}), OTHER)
                base.until(lambda: any(f'dado-ficticio-{name}' in t for t in texts(got())), 40, f'consulta em {name}')
            assert [u[:2] for u in outside.used] == [(n, 'buscar') for n in ('valida', 'vencida', 'filtrada')], outside.used
            assert outside.refreshes == [('vencida', 'refresh_token', True)], outside.refreshes
            kept = json.loads((home / 'mcp-tokens/vencida.json').read_text())
            assert (kept['access_token'], kept['refresh_token']) == ('acesso-novo', 'renova-2'), sorted(kept)
            got = whatsapp(plugin.order(ferramenta='mcp__filtrada__apagar', argumentos={}), OTHER)
            base.until(lambda: texts(got()), 40, 'pedido de ferramenta fora da lista')
            assert len(outside.used) == 3, outside.used
            done.append('contas: o login guardado vale, o vencido se renova uma vez e fica gravado, e a ferramenta fora da lista não chega à conta')

            # --- Política e grupos do WhatsApp pelo painel, com as impressões desta versão
            if Path('/proc/self/stat').exists():
                from backend.operations import BrokerError
                from backend.whatsapp_native_contacts import CONTACT_GATE_PINS_108, NativeContactRules
                from backend.whatsapp_native_groups import GROUP_GATE_PINS_108, NativeGroupRules
                from backend.whatsapp_native_pairing_service import NativePairingHost
                from backend.whatsapp_native_policy import CURRENT, NativePolicyObservation, PINS_108, bridge_script_hash
                from backend.whatsapp_status_service import ExistingWhatsAppStatus
                from deploy.whatsapp_native_pairing_cutover import Config, GatewayProbe
                observer = NativePolicyObservation(home, code, node, session, bridge_port, uid=os.getuid())
                groups, contacts = NativeGroupRules(observer), NativeContactRules(observer)
                try:
                    observer.read()
                except BrokerError:
                    # Só um commit ainda não revisado chega aqui: as duas versões em uso têm de passar com as impressões do painel.
                    assert os.environ.get('GITHUB_EVENT_NAME') == 'workflow_dispatch', 'o painel recusou uma versão já revisada'
                    print('AVISO: versão não revisada; a tela do WhatsApp vai recusá-la até alguém conferir as regras de acesso')
                    pins = lambda names: {n: hashlib.sha256((code / n).read_bytes()).hexdigest() for n in names}  # noqa: E731
                    observer.releases = {CURRENT: pins(PINS_108)}
                    groups.releases, contacts.releases = {CURRENT: pins(GROUP_GATE_PINS_108)}, {CURRENT: pins(CONTACT_GATE_PINS_108)}

                script_hash = bridge_script_hash(bridge / 'bridge.js')
                scope = ('00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000002')
                watcher = ExistingWhatsAppStatus(*scope, home / 'gateway_state.json', session, bridge_port, state_uid=os.getuid(),
                                                 bridge_hash=script_hash, native_policy=observer, group_rules=groups, contact_rules=contacts)
                status = watcher.status()
                assert (status['state'], status['connected_number']) == ('connected', '+15550001111'), status
                shown = watcher.request('whatsapp_native_policy', *scope, actor_id='00000000-0000-4000-8000-000000000003')
                assert shown['native']['dm_access'] == 'all' and shown['contact_rules'] == {'state': 'policy_pairing'}, shown
                if protected:
                    secret = session / '.bridge-token'
                    secret.rename(root / 'senha')
                    secret.write_text('x' * 43)
                    secret.chmod(0o600)
                    refused = watcher.status()
                    (root / 'senha').replace(secret)
                    assert (refused['state'], refused['reason_code']) == ('error', 'bridge_unavailable'), refused
                assert GatewayProbe(Config(*scope, session, home / 'gateway_state.json', bridge_port, script_hash), os.getuid()).connected('+15550001111')
                host = object.__new__(NativePairingHost)  # O construtor exige a biblioteca de root do servidor.
                host.session, host.observer, host.processes = session, watcher, observer
                base.until(lambda: host.activation_evidence(running[0].pid), 30, 'prova de gateway ocioso para renovar a sessão')
                staging = home / 'platforms/whatsapp/.ensaio'
                staging.mkdir(mode=0o700)
                pair = subprocess.run([node, str(bridge / 'bridge.js'), '--pair-only', '--pair-json', '--session', str(staging), '--mode', 'bot'],
                                      cwd=bridge, env={'PATH': '/usr/bin:/bin', 'HOME': str(staging), 'HERMES_HOME': str(home), 'LANG': 'C.UTF-8',
                                                       'WHATSAPP_DM_POLICY': 'disabled', 'WHATSAPP_GROUP_POLICY': 'disabled'},
                                      stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
                events = [json.loads(line).get('event') for line in pair.stdout.splitlines() if line.startswith('{')]
                assert pair.returncode == 0 and [e for e in events if e] == ['started', 'connected'], (pair.stdout, pair.stderr)
                shutil.rmtree(staging)
                done.append('painel: situação, número, prova de ociosidade e pareamento funcionam'
                            + (' com a senha da sessão; com senha errada, não confirma' if protected else ' sem senha'))

                native, rules = groups.read()
                assert (native['dm_access'], native['groups_access'], native['group_trigger'], native['reaction']) == (
                    'all', 'all', 'mention_reply_command', 'selected_groups') and rules['group_ids'] == [], (native, rules)
                assert contacts.current(observer.observe())[0] == {'state': 'policy_pairing'}
                assert groups.change({'revision': rules['revision'], 'group_id': GROUP, 'action': 'allow', 'restrict_groups': True}) == 'pending_restart'
                stop()
                time.sleep(1.1)
                start()
                native, rules = groups.read()
                assert native['groups_access'] == 'allowlist' and rules['group_ids'] == [GROUP], (native, rules)
                closed, opened = whatsapp('@15550001111 oi', PLAIN, mention=True), whatsapp('@15550001111 oi', GROUP, mention=True)
                base.until(lambda: texts(opened()), 40, 'resposta no grupo autorizado')
                time.sleep(2)
                assert not closed(), closed()
                done.append('painel: autorizar só um grupo cala os outros')

                # Fecha o privado: a tela e o agente têm de mudar juntos.
                (home / '.env').write_text((home / '.env').read_text().replace('WHATSAPP_ALLOW_ALL_USERS=true', 'WHATSAPP_ALLOW_ALL_USERS=false'))
                if protected:
                    try:
                        raise AssertionError(observer.read())
                    except BrokerError as error:
                        assert error.code == 'policy_native_pending_restart', error.code
                stop()
                time.sleep(1.1)
                start()
                assert observer.read()['dm_access'] == 'pairing', observer.read()
                position, stranger = len(sent()), whatsapp('oi', OTHER)
                base.until(lambda: [i for i in sent()[position:] if i.get('text')], 40, 'código de pareamento para o desconhecido')
                time.sleep(2)
                assert not texts(stranger()), stranger()
                done.append('painel: o acesso no privado aparece aberto quando o agente responde a todos, e por pareamento quando ele só entrega o código')
            else:
                print('AVISO: política e grupos pelo painel só rodam no Linux')
            stop()
            done.append('parada: o gateway sai com SIGTERM e leva a ponte junto')
        except BaseException:
            log.flush()
            print((root / 'gateway.log').read_text(errors='replace')[-7000:], file=sys.stderr)
            for name in home.rglob('bridge.log'):
                print(name.read_text(errors='replace')[-1500:], file=sys.stderr)
            print('ate aqui:', done, '\nrecusas:', outside.refused, outside.refreshes, sent()[-4:], outside.posts[-4:], file=sys.stderr)
            raise
        finally:
            if running and running[0].poll() is None:
                os.killpg(running[0].pid, signal.SIGKILL)
                running[0].wait()
            log.close()
            model.shutdown()
    print('NATIVE_CHANNELS_OK:\n- ' + '\n- '.join(done))


if __name__ == '__main__':
    main()
