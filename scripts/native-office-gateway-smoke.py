"""Conversa de ponta a ponta entre o painel e um Hermes real, com modelo falso.

Sobe o gateway do Hermes em uma casa temporária, cria um agente pelo mesmo código do
painel e usa o mesmo cliente do Office: enviar, acompanhar, continuar, lembrar, parar,
orientar durante o trabalho, ler o modelo usado e falar com uma voz falsa. Modelo e voz ficam
neste computador; o script não bloqueia a rede, então rode em máquina descartável ou confinado.

    PYTHONPATH="$PWD:$HERMES" "$HERMES/.venv/bin/python" scripts/native-office-gateway-smoke.py "$HERMES"
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from uuid import uuid4
import wave

NOTE = 'As reuniões da empresa fictícia são às terças.'


class Model(BaseHTTPRequestHandler):
    """Modelo falso no formato Chat Completions: grava uma memória, espera ou repete."""
    protocol_version = 'HTTP/1.1'
    requests, release, guided = [], threading.Event(), threading.Event()

    def log_message(self, *_args):
        pass

    def do_GET(self):
        self._json({'object': 'list', 'data': [{'id': 'modelo-ficticio', 'object': 'model', 'context_length': 200000}]})

    def _json(self, value):
        raw = json.dumps(value).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        messages = body.get('messages') or []
        if not messages:
            return self._json({})
        self.requests.append(body)
        text = json.dumps([m.get('content') for m in messages if m.get('role') == 'user'][-1:], ensure_ascii=False)
        message, finish = {'role': 'assistant', 'content': 'Resposta de teste.'}, 'stop'
        if 'GUARDE' in text and messages[-1].get('role') != 'tool':
            call = {'target': 'memory', 'action': 'add', 'content': NOTE}
            message = {'role': 'assistant', 'content': None, 'tool_calls': [
                {'index': 0, 'id': 'call_ficticio', 'type': 'function', 'function': {'name': 'memory', 'arguments': json.dumps(call)}}]}
            finish = 'tool_calls'
        elif 'ORIENTE' in text or 'DEMORE' in text:
            self.guided.wait(30)
            message['content'] = 'Primeira resposta.'
            if 'ORIENTE' in text and messages[-1].get('role') != 'tool':
                message = {'role': 'assistant', 'content': None, 'tool_calls': [
                    {'index': 0, 'id': 'call_orientado', 'type': 'function', 'function': {'name': 'memory', 'arguments': json.dumps(
                        {'target': 'memory', 'action': 'add', 'content': 'Nota fictícia do meio do trabalho.'})}}]}
                finish = 'tool_calls'
        elif 'ESPERE' in text or 'Depois de parar' in text:
            self.release.wait(30)
        base = {'id': 'chatcmpl-ficticio', 'created': 1, 'model': 'modelo-ficticio',
                'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}
        try:
            if not body.get('stream'):
                return self._json(base | {'object': 'chat.completion', 'choices': [{'index': 0, 'message': message, 'finish_reason': finish}]})
            chunks = [{'index': 0, 'delta': message, 'finish_reason': None}, {'index': 0, 'delta': {}, 'finish_reason': finish}]
            raw = ''.join('data: ' + json.dumps(base | {'object': 'chat.completion.chunk', 'choices': [c]}) + '\n\n' for c in chunks) + 'data: [DONE]\n\n'
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Content-Length', str(len(raw.encode())))
            self.end_headers()
            self.wfile.write(raw.encode())
        except OSError:
            pass  # O Hermes desistiu da chamada ao parar a execução.


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *_args):
        pass  # O Hermes fecha a conexão ao parar uma execução.


def sent(text):
    """Conversa enviada ao modelo para um pedido; o Hermes também faz chamadas auxiliares, como a do título."""
    for body in reversed(Model.requests):
        users = [json.dumps(m.get('content'), ensure_ascii=False) for m in body['messages'] if m.get('role') == 'user']
        if users and text in users[-1] and body.get('tools'):
            return json.dumps(body['messages'], ensure_ascii=False)
    return ''


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def until(check, seconds, what):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(.25)
    raise AssertionError('Tempo esgotado: ' + what)


def main():
    source = Path(sys.argv[1]).resolve()
    server = Server(('127.0.0.1', 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix='doers-gateway-fixture-', dir='/tmp', ignore_cleanup_errors=True) as temporary:
        root = Path(temporary).resolve()
        home, port, key = root / 'hermes', free_port(), secrets.token_urlsafe(32)
        home.mkdir(mode=0o700)
        (root / 'casa').mkdir(mode=0o700)
        (home / 'config.yaml').write_text(
            'model:\n  provider: custom\n  default: modelo-ficticio\n'
            f'  base_url: http://127.0.0.1:{server.server_port}/v1\n  api_key: chave-ficticia\n'
            'gateway:\n  multiplex_profiles: true\n'
            'tts:\n  provider: voz-ficticia\n  providers:\n    voz-ficticia:\n      type: command\n'
            f'      command: "cp {root}/voz.wav {{output_path}}"\n      output_format: wav\n')
        with wave.open(str(root / 'voz.wav'), 'wb') as voice:
            voice.setparams((1, 2, 8000, 0, 'NONE', ''))
            voice.writeframes(b'\0\0' * 800)
        (home / '.env').write_text(f'API_SERVER_KEY={key}\n')
        (home / '.env').chmod(0o600)
        (home / 'SOUL.md').write_text('Agente fictício')
        clean = {k: v for k, v in os.environ.items() if k in ('PATH', 'LANG', 'LD_LIBRARY_PATH', 'PYTHONPATH')}
        clean |= dict(HOME=str(root / 'casa'), HERMES_HOME=str(home), HERMES_DISABLE_LAZY_INSTALLS='1', PYTHONDONTWRITEBYTECODE='1',
                      TZ='America/Sao_Paulo', API_SERVER_HOST='127.0.0.1', API_SERVER_PORT=str(port), TMPDIR=str(root))
        os.environ.clear()
        os.environ.update(clean)
        tempfile.tempdir = str(root)

        from backend.agent_profiles import AgentProfiles, NativeAgentProfiles
        from backend.broker import executed_model
        from backend.office_actions import NativeOfficeAPI, public_activity
        from backend.office_channels import MAX_CONTEXT
        from backend.office_steering import OfficeSteering
        from backend.office_work_reading import MAX_TOTAL
        from backend.operations import BrokerError
        native = NativeAgentProfiles(home)
        native.port = port
        manager = AgentProfiles(home, root / 'profiles.sqlite', native=native,
                                profiles=[dict(id='default', name='Steve', role='Direção', department='Direção')])
        actor = str(uuid4())
        created = manager.create(dict(name='Agente Fictício', role='Teste', department='Teste', soul='Teste',
                                      revision=manager.list()['revision'], idempotency_key=str(uuid4())), actor)['id']
        log = open(root / 'gateway.log', 'wb')
        gateway = subprocess.Popen([sys.executable, str(source / 'hermes'), 'gateway', 'run'], cwd=source, env=clean,
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        done = []
        try:
            def listening():
                assert gateway.poll() is None, 'O gateway encerrou ao iniciar'
                with socket.socket() as probe:
                    probe.settimeout(.5)
                    return probe.connect_ex(('127.0.0.1', port)) == 0
            until(listening, 60, 'gateway no ar')
            api = NativeOfficeAPI({'default': key, **manager.private_keys()}, port)

            def send(profile, text, session):
                body = {'input': text, 'session_id': session, 'instructions': 'Teste do painel.'}
                idem = str(uuid4())
                run = until(lambda: attempt(lambda: api.request(profile, 'POST', body=body, key=idem)), 30, 'aceitar a mensagem')['run_id']
                assert api.request(profile, 'POST', body=body, key=idem)['run_id'] == run, 'repetição criou outra execução'
                return run

            def attempt(call):
                try:
                    return call()
                except Exception as error:  # noqa: BLE001 - o gateway pode ainda estar carregando o perfil
                    if getattr(error, 'status', 503) != 503:
                        raise
                    return None

            def finish(profile, run):
                return until(lambda: (lambda r: r if r.get('status') in ('completed', 'failed', 'cancelled', 'interrupted') else None)(
                    api.request(profile, 'GET', run)), 60, 'fim da execução')

            for profile in ('default', created):
                session = 'office_' + secrets.token_hex(32)
                run = send(profile, 'Olá', session)
                answer = finish(profile, run)
                assert answer['status'] == 'completed' and 'Resposta de teste.' in answer['output'], answer
                assert api.session(profile, answer.get('session_id', session)), 'sessão não encontrada'
            done.append('conversa')

            verified = native.verify(created)
            assert verified['builtin_policy'] == 'verified', verified
            done.append('ferramentas')

            child = native.path(created)
            assert executed_model(child, run).get('model') == 'modelo-ficticio', executed_model(child, run)
            done.append('modelo_usado')

            session = 'office_' + secrets.token_hex(32)
            run = send(created, 'GUARDE o dia das reuniões', session)
            assert finish(created, run)['status'] == 'completed'
            assert NOTE in (child / 'memories/MEMORY.md').read_text()
            assert not (home / 'memories/MEMORY.md').exists() or NOTE not in (home / 'memories/MEMORY.md').read_text()
            kinds = [a['kind'] for a in map(public_activity, api.activity(created, run)) if a]
            assert 'tool_started' in kinds and 'tool_completed' in kinds, kinds
            done.append('memoria_e_atividade')

            finish(created, send(created, 'PROSSIGA', session))
            assert 'GUARDE' in sent('PROSSIGA'), 'a conversa perdeu o histórico'
            finish(created, send(created, 'RECOMECE', 'office_' + secrets.token_hex(32)))
            assert NOTE in sent('RECOMECE'), 'a memória não chegou à conversa nova'
            assert 'GUARDE' not in sent('RECOMECE'), 'uma conversa apareceu na outra'
            # O maior conteúdo que o painel junta aos cartões de uma mensagem chega inteiro ao modelo.
            whole = 'CARTOES' + 'ã' * (12000 + MAX_CONTEXT + MAX_TOTAL + 4000) + 'FIM-DOS-CARTOES'
            assert finish(created, send(created, whole, 'office_' + secrets.token_hex(32)))['status'] == 'completed'
            assert 'FIM-DOS-CARTOES' in sent('CARTOES'), 'o Hermes cortou o conteúdo dos cartões'
            done.append('continuidade')

            run = send(created, 'ESPERE', 'office_' + secrets.token_hex(32))
            until(lambda: sent('ESPERE'), 30, 'modelo receber o pedido')
            assert api.request(created, 'POST', run, 'steer', {'input': 'Depois de parar.'}).get('accepted') is True
            # A 0.23 ainda responderia à orientação depois de parar; o painel repete o pedido até ela parar.
            def halted():
                api.request(created, 'POST', run, 'stop', {})
                state = api.request(created, 'GET', run)
                return state if state.get('status') in ('completed', 'failed', 'cancelled', 'interrupted') else None
            stopped = until(halted, 30, 'parar')
            assert stopped['status'] in ('cancelled', 'interrupted'), stopped
            Model.release.set()
            done.append('parar')

            # Between two steps it is read there; with the answer already on its way it is the next question.
            for ask, guidance, before in (('ORIENTE', 'Seja mais breve.', []), ('DEMORE', 'Chegou no fim.', ['Primeira resposta.'])):
                Model.guided.clear()
                began, read = time.time(), []
                session = 'office_' + secrets.token_hex(32)
                run = send(created, ask, session)
                until(lambda: sent(ask), 30, 'modelo receber o pedido')
                assert api.request(created, 'POST', run, 'steer', {'input': guidance}).get('accepted') is True
                Model.guided.set()
                answer = finish(created, run)
                assert answer['status'] == 'completed' and answer['output'].strip() == 'Resposta de teste.', answer
                assert guidance in sent(guidance), 'a orientação não chegou ao modelo'
                assert any(e.get('event') == 'run.steered' for e in api.activity(created, run)), 'sem o aviso de orientação aceita'
                turns = OfficeSteering._turns(SimpleNamespace(office=SimpleNamespace(native=api)), {'profile': created, 'created': began},
                                              answer.get('session_id', session), [{'text': guidance, 'given': guidance, 'key': ask, 'state': 'sent', 'tries': 1}], read)
                assert [turn['answer'] for turn in turns] == before, turns
                assert read == ([] if before else [ask]), read
                rows = api.history(created, answer.get('session_id', session), 10)
                assert rows and all(began <= row['timestamp'] <= time.time() for row in rows if row['role'] == 'user'), rows
            try:
                api.request(created, 'POST', run, 'steer', {'input': 'Depois do fim.'})
                raise AssertionError('uma execução encerrada aceitou orientação')
            except BrokerError as error:
                assert error.code == 'native_office_rejected', error.code
            done.append('orientar')

            # A deleted conversation leaves Hermes with its transcript; the others stay as they were.
            kept, gone = 'office_' + secrets.token_hex(32), answer.get('session_id', session)
            finish(created, send(created, 'FIQUE', kept))
            Model.release.clear()
            working = 'office_' + secrets.token_hex(32)
            run = send(created, 'ESPERE a limpeza', working)
            until(lambda: sent('a limpeza'), 30, 'modelo receber o pedido')
            try:
                api.remove_session(created, working)
                raise AssertionError('uma conversa em andamento foi apagada')
            except BrokerError as error:
                assert error.code == 'native_office_rejected', error.code
            Model.release.set()
            finish(created, run)
            for target in (gone, working):
                attempt(lambda: api.remove_session(created, target) or True)
                try:
                    api.session(created, target)
                    raise AssertionError('a conversa apagada continua no Hermes')
                except BrokerError as error:
                    assert error.status == 404, error.status
                api.remove_session(created, target)
            assert api.history(created, kept, 10), 'outra conversa perdeu mensagens'
            done.append('apagar')

            outbox = root / 'midia' / str(uuid4()) / 'outbox'
            outbox.mkdir(parents=True)
            spoken = subprocess.run(
                [sys.executable, str(Path(__file__).resolve().parents[1] / 'backend/office_audio_runtime.py'),
                 '--media-root', str(root / 'midia'), '--hermes-home', str(home), '--hermes-source', str(source),
                 'speak', '--text', 'Teste de voz.', '--output', str(outbox / 'fala.wav')],
                env=clean, cwd=root, capture_output=True, text=True, timeout=60)
            assert spoken.returncode == 0 and (outbox / 'fala.wav').is_file(), spoken.stdout + spoken.stderr[-2000:]
            done.append('voz')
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
            server.shutdown()
    print('NATIVE_GATEWAY_OK: ' + ', '.join(done))


if __name__ == '__main__':
    main()
