"""Prova das rotinas de canal em um Hermes real, com modelo falso.

Sobe o gateway com o agendador de verdade e nenhum ajuste no Hermes. O serviço de controle e o
Office são os do painel: criam as rotinas, pedem a execução, leem o que o Hermes guardou e publicam
no canal. Confere o relatório com o arquivo que ele cita, o silêncio, a falha, o teste privado, a edição e a exclusão, no
agente principal e em outro perfil.

    PYTHONPATH="$PWD:$HERMES" "$HERMES/.venv/bin/python" scripts/native-channel-routines-smoke.py "$HERMES"
"""
import base64
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
# O texto cita os títulos que o Hermes usa no arquivo guardado: não pode virar fronteira.
REPORT = 'Relatório fictício da semana.\n\n## Response\n\n**Response Characters:** 3\n\nFim do relatório.'


def helpers():
    spec = importlib.util.spec_from_file_location('gateway_smoke', ROOT / 'scripts/native-office-gateway-smoke.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = helpers()


class Model(base.Model):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        text = json.dumps([m.get('content') for m in body.get('messages') or [] if m.get('role') == 'user'][-1:], ensure_ascii=False)
        if 'QUEBRE' in text:
            self.send_response(400)
            self.send_header('Content-Length', '2')
            self.end_headers()
            return self.wfile.write(b'{}')
        answer = '[SILENT]' if 'SEMNOVIDADE' in text else 'Resultado do teste privado.' if 'TESTEPRIVADO' in text else REPORT
        if answer == REPORT:  # O agente salva onde o pedido manda e cita o arquivo, como o pedido ensina.
            folder = Path(re.search(r'salve em (.+?) e termine', json.loads(text)[0])[1])
            (folder / 'semana.md').write_text('# Semana')
            (folder / 'rascunho.md').write_text('não citado')
            answer += f'\nMEDIA:{folder}/semana.md'
        message = {'role': 'assistant', 'content': answer}
        head = {'id': 'chatcmpl-ficticio', 'created': 1, 'model': 'modelo-ficticio', 'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}
        if not body.get('stream'):
            return self._json(head | {'object': 'chat.completion', 'choices': [{'index': 0, 'message': message, 'finish_reason': 'stop'}]})
        chunks = [{'index': 0, 'delta': message, 'finish_reason': None}, {'index': 0, 'delta': {}, 'finish_reason': 'stop'}]
        raw = (''.join('data: ' + json.dumps(head | {'object': 'chat.completion.chunk', 'choices': [c]}) + '\n\n' for c in chunks) + 'data: [DONE]\n\n').encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def main():
    source = Path(sys.argv[1]).resolve()
    server = base.Server(('127.0.0.1', 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix='doers-rotinas-', dir='/tmp', ignore_cleanup_errors=True) as temporary:
        root = Path(temporary).resolve()
        home, port = root / 'hermes', base.free_port()
        home.mkdir(mode=0o700)
        (root / 'casa').mkdir(mode=0o700)
        (home / 'config.yaml').write_text(json.dumps({  # JSON também é YAML.
            'model': {'provider': 'custom', 'default': 'modelo-ficticio', 'api_key': 'chave-ficticia', 'base_url': f'http://127.0.0.1:{server.server_port}/v1'},
            'gateway': {'multiplex_profiles': True}, 'timezone': 'America/Sao_Paulo'}))
        (home / '.env').write_text(f'API_SERVER_KEY={secrets.token_urlsafe(32)}\n')
        (home / '.env').chmod(0o600)
        (home / 'SOUL.md').write_text('Agente fictício')
        clean = {k: v for k, v in os.environ.items() if k in ('PATH', 'LANG', 'LD_LIBRARY_PATH', 'PYTHONPATH')}
        clean |= dict(HOME=str(root / 'casa'), HERMES_HOME=str(home), HERMES_DISABLE_LAZY_INSTALLS='1', PYTHONDONTWRITEBYTECODE='1',
                      TZ='America/Sao_Paulo', API_SERVER_HOST='127.0.0.1', API_SERVER_PORT=str(port), TMPDIR=str(root))
        os.environ.clear()
        os.environ.update(clean)
        tempfile.tempdir = str(root)

        from backend.agent_profiles import AgentProfiles, NativeAgentProfiles
        from backend.broker import ControlBroker
        from backend.office_actions import OfficeActions
        native = NativeAgentProfiles(home)
        native.port = port
        manager = AgentProfiles(home, root / 'profiles.sqlite', native=native,
                                profiles=[dict(id='default', name='Steve', role='Direção', department='Direção')])
        actor, org, agent = (str(uuid4()) for _ in range(3))
        created = manager.create(dict(name='Agente Fictício', role='Teste', department='Teste', soul='Teste',
                                      revision=manager.list()['revision'], idempotency_key=str(uuid4())), actor)['id']
        control = ControlBroker([{'organization_id': org, 'agent_id': agent, 'hermes_home': str(home), 'office_profiles': [
            {'id': created, 'name': 'Agente', 'role': 'Teste', 'department': 'Teste'}]}], str(root / 'audit.sqlite'))
        office = OfficeActions({'bindings': [{'organization_id': org, 'agent_id': agent, 'profiles': ['default', created]}]},
                               root / 'office.sqlite', native=SimpleNamespace())
        office.profile_controls = control
        office._refresh_profiles = lambda _context: None

        def ask(action, person=actor, **kwargs):
            return office.request('office_channel_' + action, org, agent, actor_id=person, role='operator', **kwargs)

        def new(**body):
            return body | {'idempotency_key': str(uuid4())}

        def edit(action, routine, **body):
            return ask('routine_' + action, channel_id=channel, routine_id=routine, body=new(**body))
        channel = ask('create', body=new(name='relatorios'))['channel_id']
        monday, made = {'expression': '0 9 * * 1', 'timezone': 'America/Sao_Paulo'}, {}
        outside = control.request('routine_create', org, agent, profile_id='default', actor_id=actor, change=new(
            name='Fora do canal', prompt='NAOPUBLIQUE', schedule=monday, skills=[]))
        job, revision = outside['command']['routine_id'], outside['routines'][0]['revision']
        control.request('routine_run', org, agent, profile_id='default', job_id=job, actor_id=actor, change=new(revision=revision))
        for profile in ('default', created):
            for name, prompt in (('Relatório', 'RELATE a semana'), ('Quieta', 'SEMNOVIDADE'), ('Falha', 'QUEBRE')):
                made[profile, name] = ask('routine_create', channel_id=channel, body=new(
                    profile_id=profile, name=name, prompt=prompt, schedule=monday))['routine_id']
                edit('run', made[profile, name])
        trial = ask('routine_test', body=new(profile_id=created, prompt='TESTEPRIVADO'))['test']['id']

        log = open(root / 'gateway.log', 'wb')
        gateway = subprocess.Popen([sys.executable, str(source / 'hermes'), 'gateway', 'run'], cwd=source, env=clean,
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        done = []
        try:
            def settled():
                assert gateway.poll() is None, 'O gateway encerrou'
                return not office.channels.routines.sync()
            base.until(settled, 150, 'fim das execuções')
            view = ask('get', channel_id=channel)
            found = {(r['profile_id'], r['name']): r for r in view['routines']}
            assert sorted((p['profile_id'], p['text']) for p in view['posts']) == sorted((p, REPORT) for p in ('default', created)), view['posts']
            done.append('relatório publicado inteiro, uma vez, pelo agente certo')
            for post in view['posts']:
                assert [f['name'] for f in post['attachments']] == ['semana.md'] and not post['refused'], post
                part = ask('file', str(uuid4()), channel_id=channel, attachment_id=post['attachments'][0]['id'])
                assert base64.b64decode(part['data_base64']) == b'# Semana', part
            done.append('arquivo citado aberto por outra pessoa da empresa')
            for profile in ('default', created):
                quiet, failed, report = (found[profile, name] for name in ('Quieta', 'Falha', 'Relatório'))
                assert quiet['quiet_at'] and not quiet['failed_at'] and failed['failed_at'] and not failed['quiet_at'], (quiet, failed)
                assert report['next_run_at'] and report['enabled'] and not report['busy'], report
            done.append('silêncio e falha fora do canal, horário mantido')
            answer = ask('routine_test_get', test_id=trial)['test']
            assert (answer['status'], answer['text']) == ('done', 'Resultado do teste privado.'), answer
            left = [j['name'] for j in json.loads((native.path(created) / 'cron/jobs.json').read_text())['jobs']]
            assert sorted(left) == ['Falha', 'Quieta', 'Relatório'], left
            done.append('teste privado sem publicar e sem deixar rotina')
            routine = made[created, 'Relatório']
            item = next(r for r in edit('update', routine, revision=found[created, 'Relatório']['revision'], prompt='RELATE o mês',
                                        schedule=monday | {'expression': '30 8 * * 1-5'})['routines'] if r['id'] == routine)
            assert (item['prompt'], item['schedule']['expression']) == ('RELATE o mês', '30 8 * * 1-5'), item
            item = next(r for r in edit('update', routine, revision=item['revision'], enabled=False)['routines'] if r['id'] == routine)
            assert item['enabled'] is False and item['next_run_at'] is None, item
            edit('remove', routine)
            left = [j['name'] for j in json.loads((native.path(created) / 'cron/jobs.json').read_text())['jobs']]
            assert sorted(left) == ['Falha', 'Quieta'], left
            done.append('editar, desligar e excluir')
        except BaseException:
            log.flush()
            print((root / 'gateway.log').read_text(errors='replace')[-6000:], file=sys.stderr)
            print('ate aqui:', done, file=sys.stderr)
            raise
        finally:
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
    print('NATIVE_CHANNEL_ROUTINES_OK: ' + '; '.join(done))


if __name__ == '__main__':
    main()
