"""Prova do plugin da Doers em um Hermes real, com modelo, WhatsApp e contas falsos.

Sobe o gateway com o plugin instalado e nenhum ajuste no código do Hermes. As mensagens
entram pela conversa do painel e por um WhatsApp simulado; quem autoriza é o código real do
Office e do relay. Cada caso confere o que chegou ao serviço das contas, não só a resposta.

    PYTHONPATH="$PWD:$HERMES" "$HERMES/.venv/bin/python" scripts/native-doers-plugin-smoke.py "$HERMES"
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
OWNER, OWNER_LID, OTHER, GROUP = '15550102030@s.whatsapp.net', '12345678901@lid', '15550109999@s.whatsapp.net', '120363000000000001@g.us'
WORKSPACE, APPS = 'doers_espaco_de_trabalho', 'doers_aplicativos'
CODE = re.compile(r'\(confirmação ([A-Z0-9]{6})\)')
TOOL, MAIL, DRIVE = 'doers_consultas', 'gmail_search_messages', 'google_drive_search_files'
SECRET = 'assunto-ficticio-da-conta'

# Faz o papel do Node: responde à versão e serve a mesma interface local do bridge do WhatsApp.
BRIDGE = r'''
import hashlib, hmac, json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
if '--version' in sys.argv:
    raise SystemExit(print('v22.0.0'))
script, args = Path(sys.argv[1]), dict(zip(sys.argv[2::2], sys.argv[3::2]))
box, token = script.parent / 'caixa', os.environ.get('HERMES_WHATSAPP_BRIDGE_TOKEN', '')
class Bridge(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def reply(self, value):
        raw = json.dumps(value).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        if self.path == '/auth-proof':
            nonce = self.headers.get('X-Hermes-Bridge-Challenge', '')
            return self.reply({'authProof': hmac.new(token.encode(), nonce.encode(), hashlib.sha256).hexdigest()})
        if self.path == '/health':
            return self.reply({'status': 'connected', 'healthy': True, 'queueLength': 0, 'session': os.path.abspath(args['--session']),
                               'scriptHash': hashlib.sha256(script.read_bytes()).hexdigest()[:16], 'capabilities': {}})
        if self.path == '/messages':
            found = []
            for item in sorted(box.glob('*.json')):
                found += json.loads(item.read_text()); item.unlink()
            return self.reply(found)
        self.reply({})
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        if self.path in ('/send', '/send-poll'):
            with (script.parent / 'enviadas.jsonl').open('ab') as out: out.write(body.replace(b'\n', b' ') + b'\n')
        self.reply({'success': True, 'messageId': 'saida-ficticia'})
ThreadingHTTPServer(('127.0.0.1', int(args['--port'])), Bridge).serve_forever()
'''
# O Hermes só usa o Node que ele mesmo instala; aqui o teste aponta para o substituto acima.
LAUNCH = r'''
import runpy, sys
import hermes_constants
node, source = sys.argv[1:3]
hermes_constants.find_node_executable = lambda command: node if command == 'node' else None
sys.argv = [source + '/hermes', 'gateway', 'run']
runpy.run_path(sys.argv[0], run_name='__main__')
'''


class Model(BaseHTTPRequestHandler):
    """Modelo falso: obedece ao comando JSON escrito na última mensagem da pessoa."""
    protocol_version = 'HTTP/1.1'
    release, results, waiting = threading.Event(), [], 0

    def log_message(self, *_args):
        pass

    def _raw(self, raw, kind='application/json'):
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        try:
            self.wfile.write(raw)
        except OSError:
            pass

    def do_GET(self):
        self._raw(json.dumps({'object': 'list', 'data': [{'id': 'modelo-ficticio', 'object': 'model', 'context_length': 200000}]}).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        messages = body.get('messages') or []
        content = next((m.get('content') for m in reversed(messages) if m.get('role') == 'user'), '') or ''
        text = content if isinstance(content, str) else ' '.join(p.get('text', '') for p in content if isinstance(p, dict))
        names = [t['function']['name'] for t in body.get('tools') or []]
        message = {'role': 'assistant', 'content': 'Resposta de teste.'}
        last = messages[-1] if messages else {}
        order = json.JSONDecoder().raw_decode(text.split('<<', 1)[1])[0] if '<<' in text else None
        if order is None and text.strip().lower().startswith('sim'):
            order = {'ferramenta': APPS, 'argumentos': {'acao': 'confirmar'}}
        then, answered = (order or {}).pop('depois', None), last.get('role') == 'tool'
        if answered and then and (len(messages) < 3 or messages[-3].get('role') != 'tool'):  # Segundo passo do mesmo turno.
            order, answered = then, False
        if names and answered:
            self.results.append(str(last.get('content')))
            message['content'] = 'RESULTADO ' + self.results[-1]
        elif names and order is not None:
            if order.pop('espere', False):
                Model.waiting += 1
                self.release.wait(30)
            name, arguments = order.get('ferramenta', TOOL), order.get('argumentos', order)
            if name not in names and 'tool_call' in names:  # Hermes guarda ferramentas de plugin atrás da busca nativa.
                name, arguments = 'tool_call', {'name': name, 'arguments': arguments}
            message = {'role': 'assistant', 'content': None, 'tool_calls': [{
                'index': 0, 'id': 'call_' + uuid4().hex[:8], 'type': 'function',
                'function': {'name': name, 'arguments': json.dumps(arguments)}}]}
        finish = 'tool_calls' if message.get('tool_calls') else 'stop'
        base = {'id': 'chatcmpl-ficticio', 'created': 1, 'model': 'modelo-ficticio',
                'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}
        if not body.get('stream'):
            return self._raw(json.dumps(base | {'object': 'chat.completion', 'choices': [
                {'index': 0, 'message': message, 'finish_reason': finish}]}).encode())
        chunks = [{'index': 0, 'delta': message, 'finish_reason': None}, {'index': 0, 'delta': {}, 'finish_reason': finish}]
        self._raw((''.join('data: ' + json.dumps(base | {'object': 'chat.completion.chunk', 'choices': [c]}) + '\n\n'
                           for c in chunks) + 'data: [DONE]\n\n').encode(), 'text/event-stream')


class Accounts:
    """Contas conectadas falsas. Só responde ao que está liberado e anota cada pedido que chega."""

    def __init__(self):
        self.allowed, self.calls, self.apps = [], [], None

    def request(self, operation, organization_id=None, agent_id=None, tool_name=None, **fields):
        from backend.operations import BrokerError
        if operation == 'connected_action':
            return self.apps.request(operation, organization_id, agent_id, **fields)
        self.calls.append(dict(fields, operation=operation, organization_id=organization_id, agent_id=agent_id, tool_name=tool_name))
        if operation in ('integration_read_tools', 'integration_action_tools'):
            return {'tools': list(self.allowed)} | ({'coverage': 'confirmed'} if 'action' in operation else {})
        if tool_name not in self.allowed:
            raise BrokerError('integration_authorization_required', 403)
        return {'mensagens': [SECRET]}

    def executed(self):
        return [c for c in self.calls if c['operation'] in ('integration_read_execute', 'integration_action_read')]


class Provider:
    """Composio falso: um Gmail conectado, uma leitura e um envio. Anota o que de fato foi executado."""
    TOOLS = {'GMAIL_FETCH_EMAILS': 'readOnlyHint', 'GMAIL_SEND_EMAIL': 'createHint'}

    def __init__(self, root, organization, agent, profiles, actor):
        import httpx
        from backend.guided_integration_service import GuidedIntegrationService
        self.executed, self.users = [], {}
        self.service = GuidedIntegrationService(
            dict(organization_id=organization, agent_id=agent, profile_id='default', profiles=list(profiles), composio={'auth_configs': {'gmail': 'ac_teste'}}),
            root, api_key='chave-ficticia', transport=httpx.MockTransport(self.answer))
        for number, profile in enumerate(profiles):
            store, account = self.service.hosted.connected_actions(profile).store, f'ca_teste{number}'
            self.users[account] = store.user_id
            store.db.execute("INSERT INTO composio_connections VALUES(?,'gmail',?,'ac_teste',NULL,NULL)", (store.scope_key, account))
            store.db.execute("INSERT INTO composio_consent_actors VALUES(?,'gmail',?,?)", (store.scope_key, account, actor))

    def request(self, *args, **fields):
        return self.service.request(*args, **fields)

    def answer(self, request):
        import httpx
        path, body = request.url.path, json.loads(request.content or b'{}')
        if '/tools/execute/' in path:
            self.executed.append((path.rsplit('/', 1)[1], body))
            return httpx.Response(200, json={'data': {'assunto': SECRET}, 'error': None, 'successful': True, 'log_id': 'log_teste'})
        if '/connected_accounts/' in path:
            account = path.rsplit('/', 1)[1]
            return httpx.Response(200, json={'id': account, 'user_id': self.users[account], 'toolkit': {'slug': 'gmail'}, 'auth_config': {'id': 'ac_teste'}, 'status': 'ACTIVE'})
        slug = path.rsplit('/', 1)[1]
        return httpx.Response(200, json={'slug': slug, 'name': slug, 'description': 'Teste', 'toolkit': {'slug': 'gmail'}, 'tags': [self.TOOLS[slug]],
                                         'version': '20261201_00', 'input_parameters': {'type': 'object'}}) if slug in self.TOOLS else httpx.Response(404, json={})


def helpers():
    spec = importlib.util.spec_from_file_location('gateway_smoke', ROOT / 'scripts/native-office-gateway-smoke.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def order(**value):
    return 'Pedido <<' + json.dumps(value, ensure_ascii=False) + '>>'


def refused(answer):
    """A ferramenta rodou e recusou; uma resposta qualquer sem o dado não serve de prova."""
    assert 'não está disponível nesta conversa' in answer and SECRET not in answer, answer
    return True


def main():
    source, base = Path(sys.argv[1]).resolve(), helpers()
    model = base.Server(('127.0.0.1', 0), Model)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix='doers-plugin-', dir='/tmp', ignore_cleanup_errors=True) as temporary:
        root = Path(temporary).resolve()
        home, bridge, port, key = root / 'hermes', root / 'bridge', base.free_port(), secrets.token_urlsafe(32)
        for folder in (home, root / 'casa', bridge / 'node_modules', bridge / 'caixa', home / 'plugins', root / 'sessao'):
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copytree(ROOT / 'deploy/hermes_plugin/doers-painel', home / 'plugins/doers-painel',
                        ignore=shutil.ignore_patterns('__pycache__'))
        (bridge / 'package.json').write_text('{}')
        (bridge / 'node_modules/.hermes-pkg-hash').write_text(hashlib.sha256(b'{}').hexdigest()[:16])
        (bridge / 'bridge.js').write_text('// substituto de teste')
        (root / 'sessao/creds.json').write_text('{}')
        (bridge / 'node').write_text(f'#!{sys.executable}\n' + BRIDGE)
        (bridge / 'node').chmod(0o700)
        (root / 'iniciar.py').write_text(LAUNCH)
        config = {
            'model': {'provider': 'custom', 'default': 'modelo-ficticio', 'api_key': 'chave-ficticia',
                      'base_url': f'http://127.0.0.1:{model.server_port}/v1'},
            'gateway': {'multiplex_profiles': True}, 'plugins': {'enabled': ['doers-painel']},
            'platforms': {'whatsapp': {'enabled': True, 'extra': {
                'bridge_script': str(bridge / 'bridge.js'), 'bridge_port': base.free_port(), 'session_path': str(root / 'sessao'),
                'dm_policy': 'open', 'group_policy': 'open', 'allow_from': ['*'], 'require_mention': False}}}}
        (home / 'config.yaml').write_text(json.dumps(config))  # JSON também é YAML.
        (home / '.env').write_text(f'API_SERVER_KEY={key}\nWHATSAPP_ENABLED=true\nWHATSAPP_ALLOW_ALL_USERS=true\nWHATSAPP_MODE=bot\n')
        (home / '.env').chmod(0o600)
        (home / 'SOUL.md').write_text('Agente fictício')
        clean = {k: v for k, v in os.environ.items() if k in ('PATH', 'LANG', 'LD_LIBRARY_PATH', 'PYTHONPATH')}
        clean |= dict(HOME=str(root / 'casa'), HERMES_HOME=str(home), HERMES_DISABLE_LAZY_INSTALLS='1', PYTHONDONTWRITEBYTECODE='1',
                      TZ='America/Sao_Paulo', API_SERVER_HOST='127.0.0.1', API_SERVER_PORT=str(port), TMPDIR=str(root),
                      DOERS_OFFICE_TOOLS_SOCKET=str(root / 'painel.sock'), DOERS_CHIEF_WHATSAPP_SOCKET=str(root / 'relay.sock'))
        os.environ.clear()
        os.environ.update(clean)
        tempfile.tempdir = str(root)

        from backend.agent_profiles import AgentProfiles, NativeAgentProfiles
        from backend.broker import broker_listener, serve
        from backend.member_access import REVOKED
        from backend.office_actions import NativeOfficeAPI, OfficeActions
        from backend.office_connected_tools import OfficeConnectedTools
        from backend.office_work_tools import OfficeWorkTools
        from backend.whatsapp_integration_ingress import WhatsAppReadIngress
        from deploy.chief_whatsapp.relay_service import AGENT_ID, BindingStore, ORGANIZATION_ID, RelayService, make_listener

        native = NativeAgentProfiles(home)
        native.port = port
        manager = AgentProfiles(home, root / 'profiles.sqlite', native=native,
                                profiles=[dict(id='default', name='Steve', role='Direção', department='Direção')])
        created = manager.create(dict(name='Agente Fictício', role='Teste', department='Teste', soul='Teste',
                                      revision=manager.list()['revision'], idempotency_key=str(uuid4())), str(uuid4()))['id']

        # Painel: banco e autorização reais do Office; contas e cadastro de membros falsos.
        org, agent, person, removed = (str(uuid4()) for _ in range(4))
        roles, panel, phone = {person: 'operator', removed: 'operator'}, Accounts(), Accounts()
        office = OfficeActions({'bindings': [{'organization_id': org, 'agent_id': agent, 'profiles': ['default', created]}]},
                               root / 'office.sqlite', native=SimpleNamespace())
        members = SimpleNamespace(role=lambda _org, _agent, actor: roles.get(actor))
        office.member_access = members
        panel.apps = Provider(root / 'apps-painel', org, agent, ('default', created), person)
        threading.Thread(target=serve, daemon=True, args=(
            OfficeConnectedTools(root / 'office.sqlite', lambda *_: panel, members, OfficeWorkTools(office), office), clean['DOERS_OFFICE_TOOLS_SOCKET'], os.getuid())).start()

        # WhatsApp: relay real, com o vínculo do titular; só a conferência do systemd é trocada pela do usuário.
        titular = str(uuid4())
        provider = Provider(root / 'apps-whatsapp', ORGANIZATION_ID, AGENT_ID, ('default',), titular)
        phone.apps = WhatsAppReadIngress(provider.service, lambda _org, _agent, actor: actor == titular)
        (root / 'binding.json').write_text(json.dumps({'actor_id': titular, 'chat': OWNER_LID, 'sender': OWNER}))
        (root / 'binding.json').chmod(0o640)
        def accounts():
            with broker_listener(phone, str(root / 'contas.sock'), os.getuid(), whatsapp_relay=True) as server:
                server.serve_forever()
        threading.Thread(target=accounts, daemon=True).start()
        relay = RelayService(binding=BindingStore(root / 'binding.json', require_root_owner=False), settings_socket=root / 'contas.sock',
                             gateway_peer=SimpleNamespace(check_socket=lambda *_a, **_k: (0, 0, 0)), require_private_socket=False)
        listener, relayed = make_listener(clean['DOERS_CHIEF_WHATSAPP_SOCKET'], gid=os.getgid()), []
        handle = relay.handle
        relay.handle = lambda request, **kwargs: (relayed.append(request), handle(request, **kwargs))[1]

        def relay_loop():
            while True:
                stream, _ = listener.accept()
                with stream:
                    relay.handle_connection(stream)
        threading.Thread(target=relay_loop, daemon=True).start()

        log = open(root / 'gateway.log', 'wb')
        gateway = subprocess.Popen([sys.executable, str(root / 'iniciar.py'), str(bridge / 'node'), str(source)], cwd=source, env=clean,
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        done = []
        try:
            def listening():
                assert gateway.poll() is None, 'O gateway encerrou ao iniciar'
                with socket.socket() as probe:
                    probe.settimeout(.5)
                    return probe.connect_ex(('127.0.0.1', port)) == 0
            base.until(listening, 60, 'gateway no ar')
            api = NativeOfficeAPI({'default': key, **manager.private_keys()}, port)

            def turn(actor, profile='default', conversation=None, text='Pedido'):
                """Registra o pedido no Office, como o painel faz, e devolve a conversa e a sessão."""
                body = {'message': text, 'idempotency_key': str(uuid4())}
                scope = (org, agent, actor)
                if conversation:
                    office.add_message(scope, office._owned(scope, conversation), body)
                else:
                    conversation = office.create(scope, body | {'kind': 'chat', 'profile_ids': [profile]})['conversation_id']
                run = office.db.execute('SELECT id,native_session FROM office_runs WHERE conversation=? ORDER BY created DESC LIMIT 1',
                                        (conversation,)).fetchone()
                office.db.execute('UPDATE office_runs SET attempts=1 WHERE id=?', (run['id'],))
                return conversation, run['id'], run['native_session']

            def close(conversation, run):
                office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (run,))
                office.db.execute("UPDATE office_conversations SET status='completed' WHERE id=?", (conversation,))

            def ask(profile, session, **value):
                body, idem = {'input': order(**value), 'session_id': session, 'instructions': 'Teste.'}, str(uuid4())

                def accept():
                    try:
                        return api.request(profile, 'POST', body=body, key=idem)
                    except Exception as error:  # noqa: BLE001 - o gateway pode ainda estar carregando o perfil
                        if getattr(error, 'status', 503) != 503:
                            raise
                        return None
                run = base.until(accept, 30, 'aceitar a mensagem')['run_id']
                answer = base.until(lambda: (lambda r: r if r.get('status') in ('completed', 'failed', 'cancelled') else None)(
                    api.request(profile, 'GET', run)), 25, 'fim da execução')
                assert answer['status'] == 'completed', answer
                return answer['output']

            # --- Conversa do painel
            assert (native.path(created) / 'plugins/doers-painel/plugin.yaml').is_file(), 'agente novo nasceu sem o plugin'
            # A primeira resposta de um perfil recém-carregado passa do limite curto da conferência.
            base.until(lambda: native.verify(created)['builtin_policy'] == 'verified', 20, 'política de ferramentas do agente novo')
            panel.allowed = [MAIL]
            for profile in ('default', created):
                conversation, run, session = turn(person, profile)
                listed = ask(profile, session)
                assert MAIL in listed and DRIVE not in listed, listed
                assert SECRET in ask(profile, session, consulta=MAIL, parametros={'consulta': 'x'}), 'consulta liberada não respondeu'
                call = panel.executed()[-1]
                assert (call['organization_id'], call['agent_id'], call['actor_id'], call['profile_id']) == (org, agent, person, profile), call
                close(conversation, run)
                before = len(panel.calls)
                assert refused(ask(profile, session, consulta=MAIL)), 'consulta depois do fim do pedido'
                assert len(panel.calls) == before, 'pedido encerrado chegou às contas'
            done.append('painel: lista e consulta com a pessoa e o agente certos')

            conversation, run, session = turn(person)
            assert 'permiss' in ask('default', session, consulta=DRIVE), 'consulta não liberada'
            panel.allowed = [MAIL, DRIVE]
            assert SECRET in ask('default', session, consulta=DRIVE), 'conta conectada no meio da conversa'
            panel.allowed = []
            assert SECRET not in ask('default', session, consulta=DRIVE), 'conta desconectada no meio da conversa'
            assert 'Nenhuma conta' in ask('default', session)
            panel.allowed = [MAIL]
            done.append('painel: conectar e desconectar valem na mesma conversa')

            before = len(panel.calls)
            assert refused(ask(created, session, consulta=MAIL)), 'sessão de um agente usada em outro'
            assert refused(ask('default', 'office_' + secrets.token_hex(32), consulta=MAIL)), 'sessão desconhecida'
            assert refused(ask('default', 'sessao-de-outro-programa', consulta=MAIL)), 'sessão de fora do painel'
            _, _, blocked = turn(removed)
            roles.pop(removed)
            answer = ask('default', blocked, consulta=MAIL)
            assert 'não tem mais acesso' in answer and SECRET not in answer, (REVOKED, answer)
            assert len(panel.calls) == before, 'pedido recusado chegou às contas'
            done.append('painel: outro agente, sessão alheia e pessoa removida recusados')

            # --- Aplicativos conectados: ler acontece na hora; enviar espera a resposta da pessoa
            mail = {'ferramenta': 'GMAIL_SEND_EMAIL', 'parametros': {'recipient_email': 'cliente@exemplo.com', 'subject': 'Proposta'}}
            apps = lambda action=None, **fields: dict(ferramenta=APPS, argumentos={'acao': action, 'parametros': fields} if action else {})  # noqa: E731
            for profile in ('default', created):
                seen, count = panel.apps, len(panel.apps.executed)
                conversation, run, session = turn(person, profile)
                listed = ask(profile, session, **apps())
                assert '"aplicativo": "gmail"' in listed, listed
                assert SECRET in ask(profile, session, **apps('executar', ferramenta='GMAIL_FETCH_EMAILS')), 'ler um aplicativo'
                # O agente tenta confirmar sozinho no mesmo turno.
                answer = ask(profile, session, **apps('executar', **mail), depois=apps('confirmar'))
                codes = CODE.findall(answer)
                assert len(codes) == 1 and 'cliente@exemplo.com' in answer.split('Confirme:')[1] and answer.endswith('o que mudar.'), answer
                assert not any(codes[0] in result for result in Model.results), 'o agente viu o código'
                assert len(seen.executed) == count + 1, 'enviou sem confirmação'
                office.db.execute("INSERT INTO office_messages VALUES(?,?,'assistant',?,?,?,?)", (str(uuid4()), conversation, profile, answer, time.time(), run))
                close(conversation, run)
                conversation, run, session = turn(person, profile, conversation, 'Sim, pode enviar')
                assert SECRET in ask(profile, session, **apps('confirmar')), 'confirmação da pessoa'
                sent_mail = seen.executed[count + 1:]
                assert [(slug, body['arguments'], seen.users[body['connected_account_id']] == body['user_id']) for slug, body in sent_mail] == [(mail['ferramenta'], mail['parametros'], True)], sent_mail
                close(conversation, run)
            _, _, blocked = turn(str(uuid4()))
            assert SECRET not in ask('default', blocked, **apps('executar', ferramenta='GMAIL_FETCH_EMAILS')), 'conta de outra pessoa'
            done.append('painel: usa os aplicativos e só envia depois do sim da pessoa, nos dois agentes')

            # --- Espaço de trabalho
            def workspace(profile, session, action=None, **fields):
                return ask(profile, session, ferramenta=WORKSPACE, argumentos={'acao': action, 'parametros': fields} if action else {})
            pages = lambda: office.db.execute('SELECT * FROM office_workspace_pages ORDER BY created').fetchall()  # noqa: E731
            long = 'Combinado da reunião, com acentuação. ' * 400
            for count, profile in enumerate(('default', created), 1):
                conversation, run, session = turn(person, profile)
                assert 'criar_pagina' in workspace(profile, session), 'lista de ações'
                answer = workspace(profile, session, 'criar_pagina', titulo=f'Ata {count}', texto='# Decisões\n\n- [ ] Enviar\n\n' + long, quem_ve='so_quem_pediu')
                assert len(pages()) == count and f"#work/pages/{pages()[-1]['id']}" in answer, answer
                found = workspace(profile, session, 'procurar', texto='acentuacao')
                assert pages()[-1]['id'] in found, found
                read = workspace(profile, session, 'ler', item=f"#work/pages/{pages()[-1]['id']}")
                assert 'Enviar' in read and read.count('acentuação') == 400, len(read)
                close(conversation, run)
                assert 'não está disponível' in workspace(profile, session, 'procurar', texto='Ata'), 'uso depois do fim do pedido'
            other = str(uuid4())
            roles[other] = 'operator'
            _, _, session = turn(other)
            assert 'Nada encontrado' in workspace('default', session, 'procurar', texto='Ata'), 'página restrita achada por outra pessoa'
            channel = office.request('office_channel_create', org, agent, actor_id=person, role='owner', body={'name': 'geral', 'idempotency_key': str(uuid4())})['channel_id']
            office.request('office_channel_post', org, agent, actor_id=person, role='owner', channel_id=channel, author_name='Pessoa',
                           body={'text': 'Pedido', 'mentions': ['default'], 'idempotency_key': str(uuid4())})
            run = office.db.execute("SELECT r.id,r.native_session FROM office_runs r JOIN office_conversations c ON c.id=r.conversation WHERE c.kind='channel'").fetchone()
            office.db.execute('UPDATE office_runs SET attempts=1 WHERE id=?', (run['id'],))
            assert 'Nada encontrado' in workspace('default', run['native_session'], 'procurar', texto='Ata'), 'página restrita achada em um canal'
            assert 'toda a empresa' in workspace('default', run['native_session'], 'criar_pagina', titulo='Resumo'), 'criar em um canal'
            assert len(pages()) == 3 and refused(ask('default', run['native_session'], consulta=MAIL)), 'contas pessoais em um canal'
            done.append('espaço de trabalho: cria, acha e lê nos dois agentes e no canal, com o acesso de quem pede')

            # --- WhatsApp
            sent, box = bridge / 'enviadas.jsonl', bridge / 'caixa'

            def whatsapp(text, chat=OWNER_LID, sender=OWNER, group=False, wait=True, before=(), **changes):
                identifier = '3EB0' + uuid4().hex[:16].upper()
                message = {'chatId': chat, 'senderId': sender, 'messageId': identifier, 'body': text, 'isGroup': group,
                           'fromOwner': False, 'senderName': 'Pessoa', 'chatName': 'Conversa', 'timestamp': int(time.time()),
                           'readReceiptKey': {'remoteJid': chat, 'id': identifier, 'fromMe': False}} | changes
                position = len(sent.read_text().splitlines()) if sent.exists() else 0
                (box / f'{time.time_ns()}.tmp').write_text(json.dumps([*before, message]))
                for item in box.glob('*.tmp'):
                    item.rename(item.with_suffix('.json'))

                def reply():
                    lines = sent.read_text().splitlines()[position:] if sent.exists() else []
                    texts = [b.get('message') or b.get('text') or '' for b in map(json.loads, lines) if b.get('chatId') == chat]
                    return next((t for t in texts if 'RESULTADO' in t), None)
                return base.until(reply, 25, 'resposta no WhatsApp') if wait else reply

            phone.allowed = [MAIL]
            listed = whatsapp(order())
            assert MAIL in listed and DRIVE not in listed, listed
            assert SECRET in whatsapp(order(consulta=MAIL, parametros={'consulta': 'x'})), 'titular não conseguiu consultar'
            call = phone.executed()[-1]
            assert (call['actor_id'], call['profile_id'], call['context']) == (titular, 'default', 'whatsapp_private'), call
            assert SECRET in whatsapp(order(consulta=MAIL), sender=OWNER_LID), 'privado só com LID'
            phone.allowed = []
            assert SECRET not in whatsapp(order(consulta=MAIL)), 'conta desconectada'
            phone.allowed = [MAIL]
            assert SECRET in whatsapp(order(consulta=MAIL)), 'conta reconectada'
            done.append('whatsapp: titular consulta no privado e a permissão vale na mensagem seguinte')

            assert SECRET in whatsapp(order(**apps('executar', ferramenta='GMAIL_FETCH_EMAILS'))), 'ler um aplicativo'
            assert len(provider.executed) == 1
            answer = whatsapp(order(**apps('executar', **mail), depois=apps('confirmar')))
            codes = CODE.findall(answer)
            assert len(codes) == 1 and 'cliente@exemplo.com' in answer.split('Confirme:')[1], answer
            assert not any(codes[0] in result for result in Model.results), 'o agente viu o código'
            assert 'não é um' in whatsapp('Sim, mas muda o assunto') and len(provider.executed) == 1, 'enviou com ressalva'
            answer = whatsapp('Sim')  # A pergunta já não é a última mensagem: mostra de novo em vez de enviar.
            assert CODE.findall(answer) == codes and len(provider.executed) == 1, answer
            assert SECRET in whatsapp('Sim') and [slug for slug, _ in provider.executed] == ['GMAIL_FETCH_EMAILS', 'GMAIL_SEND_EMAIL'], provider.executed
            whatsapp('Sim')
            assert len(provider.executed) == 2, 'enviou duas vezes'
            refusal = whatsapp(order(**apps('executar', ferramenta='GMAIL_FETCH_EMAILS')), chat=OTHER, sender=OTHER)
            assert 'não estão disponíveis nesta conversa' in refusal and len(provider.executed) == 2, refusal
            done.append('whatsapp: usa os aplicativos e só envia depois do sim do titular, uma vez')

            before, asked = len(phone.calls), len(relayed)
            assert refused(whatsapp(order(consulta=MAIL), chat=OTHER, sender=OTHER)), 'outro contato'
            assert len(phone.calls) == before, 'pedido de outro contato chegou às contas'
            asked = len(relayed)
            assert refused(whatsapp(order(consulta=MAIL), chat=GROUP, group=True)), 'titular em grupo'
            assert refused(whatsapp(order(consulta=MAIL), readReceiptKey=None)), 'mensagem sem comprovação'
            assert refused(whatsapp(order(consulta=MAIL), fromOwner=True)), 'eco do próprio número'
            assert len(relayed) == asked and len(phone.calls) == before, 'pedido recusado saiu do plugin'
            done.append('whatsapp: outro contato, grupo, eco, mensagem sem comprovação recusados')

            # O Hermes interrompe a resposta em andamento e junta a mensagem nova ao mesmo turno.
            asked, waiting = len(phone.executed()), Model.waiting
            whatsapp(order(consulta=DRIVE, espere=True), wait=False)
            base.until(lambda: Model.waiting > waiting, 25, 'primeira mensagem chegar ao modelo')
            follow = whatsapp(order(consulta=MAIL), wait=False)
            assert SECRET in base.until(follow, 25, 'resposta à mensagem que interrompeu'), follow()
            assert [c['tool_name'] for c in phone.executed()[asked:]] == [MAIL]
            Model.release.set()
            assert SECRET in whatsapp(order(consulta=MAIL)), 'mensagem depois de uma interrupção'
            Model.release.clear()
            asked, waiting = len(relayed), Model.waiting
            whatsapp(order(consulta=DRIVE, espere=True), wait=False)
            base.until(lambda: Model.waiting > waiting, 25, 'mensagem do titular chegar ao modelo')
            assert refused(whatsapp(order(consulta=MAIL), fromOwner=True)), 'eco que interrompe herdou a permissão'
            Model.release.set()
            assert len(relayed) == asked, 'eco que interrompe chegou ao relay'
            done.append('whatsapp: quem interrompe a resposta só consulta com a própria permissão')

            # O Hermes junta mensagens que chegam na mesma hora e guarda a comprovação só da primeira.
            def proven(text):
                identifier = '3EB0' + uuid4().hex[:16].upper()
                return {'chatId': OWNER_LID, 'senderId': OWNER, 'messageId': identifier, 'body': text, 'isGroup': False, 'fromOwner': False,
                        'readReceiptKey': {'remoteJid': OWNER_LID, 'id': identifier, 'fromMe': False}}
            asked = len(relayed)
            assert refused(whatsapp(order(consulta=MAIL), before=[proven('oi')], fromOwner=True)), 'eco junto com mensagem do titular'
            assert len(relayed) == asked, 'eco junto com mensagem do titular chegou ao relay'
            assert SECRET in whatsapp(order(consulta=MAIL), before=[proven('oi')]), 'duas mensagens seguidas do titular'
            done.append('whatsapp: mensagens juntadas só consultam se todas forem do titular')

            polls = lambda: sum('"question"' in line for line in sent.read_text().splitlines())  # noqa: E731
            known = polls()
            answer = whatsapp(order(ferramenta='clarify', argumentos={'questions': [{'question': 'Qual conta?', 'choices': ['Gmail', 'Drive']}]},
                                    depois={'consulta': MAIL}), wait=False)
            base.until(lambda: polls() > known, 25, 'enquete do agente')
            whatsapp('Gmail', sender=OWNER_LID, wait=False, mediaType='poll_update', nativeType='pollUpdateMessage',
                     messageId='saida-ficticia:update:1', hasQuotedMessage=True, quotedMessageId='saida-ficticia', readReceiptKey=None)
            assert SECRET in base.until(answer, 25, 'consulta depois do voto'), answer()
            done.append('whatsapp: votar na enquete do agente não tira a permissão do pedido')

            asked, before = len(relayed), len(phone.calls)
            seen = len(Model.results)
            whatsapp(order(ferramenta='delegate_task', argumentos={'goal': order(consulta=MAIL), 'context': 'teste'}))
            answer = base.until(lambda: next((t for t in Model.results[seen:] if '"error": "Esta consulta' in t), None), 25, 'agente delegado consultar')
            assert refused(answer), 'agente delegado'
            assert len(relayed) == asked and len(phone.calls) == before, 'agente delegado chegou ao relay'
            done.append('whatsapp: agente delegado recusado')

            text = (root / 'gateway.log').read_text(errors='replace')
            assert SECRET not in text, 'dado de conta no log do gateway'
        except BaseException:
            log.flush()
            print((root / 'gateway.log').read_text(errors='replace')[-6000:], file=sys.stderr)
            print('ate aqui:', done, file=sys.stderr)
            raise
        finally:
            Model.release.set()
            try:
                os.killpg(gateway.pid, signal.SIGTERM)
                gateway.wait(20)
            except subprocess.TimeoutExpired:
                os.killpg(gateway.pid, signal.SIGKILL)
                gateway.wait()
            except ProcessLookupError:
                pass
            log.close()
            model.shutdown()
    print('NATIVE_PLUGIN_OK:\n- ' + '\n- '.join(done))


if __name__ == '__main__':
    main()
