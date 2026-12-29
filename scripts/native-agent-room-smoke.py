"""Prova da sala de trabalho de um agente, com Hermes e Docker reais e modelo falso.

Monta a sala com o mesmo script do servidor, liga um agente de teste a ela e tenta fugir com cada
ferramenta que ele recebeu: ler e gravar fora, alcançar a rede, esgotar a máquina, trocar pastas por
links e plantar arquivos no servidor. Depois confere a entrega de ponta a ponta pelo Office e o que
acontece quando a sala cai. Precisa de Docker e de sudo sem senha: rode só em máquina descartável.

    PYTHONPATH="$PWD:$HERMES" "$HERMES/.venv/bin/python" scripts/native-agent-room-smoke.py "$HERMES"
"""
import contextlib
import getpass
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
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'deploy/ops/sala-do-agente.py'
ENDED = ('completed', 'failed', 'cancelled', 'interrupted')
MAKE = '''
from pathlib import Path
import subprocess
from docx import Document
from openpyxl import Workbook
from pptx import Presentation
out = Path(%r)
deck = Presentation()
for title in ('Doers', 'Proposta', 'Próximos passos'):
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = title
    slide.placeholders[1].text = 'Texto fictício com acentuação'
deck.save(out / 'apresentacao.pptx')
subprocess.run(['soffice', '--headless', '--convert-to', 'pdf', '--outdir', str(out), str(out / 'apresentacao.pptx')], check=True, stdout=subprocess.DEVNULL)
text = Document(); text.add_paragraph('Olá'); text.save(out / 'texto.docx')
book = Workbook(); book.active['A1'] = 'Olá'; book.save(out / 'planilha.xlsx')
(out / 'rascunhos').mkdir()
(out / 'rascunhos' / 'nota.txt').write_text('rascunho')
pages = subprocess.run(['pdfinfo', str(out / 'apresentacao.pdf')], check=True, capture_output=True, text=True).stdout
print('paginas', [line.split()[1] for line in pages.splitlines() if line.startswith('Pages')])
'''


def helpers():
    spec = importlib.util.spec_from_file_location('gateway_smoke', ROOT / 'scripts/native-office-gateway-smoke.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = helpers()


class Model(base.Model):
    """Usa a ferramenta pedida em USE:{...} e devolve o que ela respondeu; ENTREGUE cria os arquivos no lugar indicado."""
    tools = set()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        messages = body.get('messages') or []
        content = next((m.get('content') for m in reversed(messages) if m.get('role') == 'user'), '')
        text = content if isinstance(content, str) else ' '.join(part.get('text', '') for part in content or [])
        Model.tools |= {tool['function']['name'] for tool in body.get('tools') or []}
        call, answer = None, 'Resposta de teste.'
        # Chamadas auxiliares do Hermes, como a do título, chegam sem ferramentas.
        if body.get('tools') and (found := re.search(r'USE:(\{.*\})', text, re.S)):
            call = json.JSONDecoder().raw_decode(found[1])[0]
        elif body.get('tools') and 'ENTREGUE' in text:
            outbox = re.search(r'exclusivamente neste diretório: (\S+?)\. ', json.dumps(messages, ensure_ascii=False))[1]
            # Refazer a pasta e deixar nela um nome que não é UTF-8 não pode prender a resposta.
            again = f"cd {outbox}/.. && rm -rf outbox && mkdir outbox && cd outbox && touch $'\\xff.txt'\n" if 'REFAZENDO' in text else ''
            call = {'name': 'terminal', 'arguments': {'command': again + "python3 - <<'FIM'\n" + MAKE % outbox + 'FIM', 'timeout': 170}}
            answer = '\n'.join(['Pronto.', *(f'MEDIA:{outbox}/{name}' for name in ('apresentacao.pptx', 'apresentacao.pdf', 'texto.docx', 'planilha.xlsx'))])
        message, finish = {'role': 'assistant', 'content': answer}, 'stop'
        if call and messages[-1].get('role') == 'tool':
            if 'ENTREGUE' not in text:
                message['content'] = 'RESULTADO ' + str(messages[-1].get('content'))
            elif 'paginas' not in str(messages[-1].get('content')):
                message['content'] = 'FALHOU ' + str(messages[-1].get('content'))
        elif call:
            message = {'role': 'assistant', 'content': None, 'tool_calls': [{'index': 0, 'id': 'call_' + secrets.token_hex(8), 'type': 'function',
                       'function': {'name': call['name'], 'arguments': json.dumps(call['arguments'])}}]}
            finish = 'tool_calls'
        head = {'id': 'chatcmpl-ficticio', 'created': 1, 'model': 'modelo-ficticio', 'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}
        try:
            if not body.get('stream'):
                return self._json(head | {'object': 'chat.completion', 'choices': [{'index': 0, 'message': message, 'finish_reason': finish}]})
            chunks = [{'index': 0, 'delta': message, 'finish_reason': None}, {'index': 0, 'delta': {}, 'finish_reason': finish}]
            raw = (''.join('data: ' + json.dumps(head | {'object': 'chat.completion.chunk', 'choices': [c]}) + '\n\n' for c in chunks) + 'data: [DONE]\n\n').encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except OSError:
            pass


def sudo(*command):
    return subprocess.run(['sudo', '-n', *map(str, command)], check=True, capture_output=True, text=True).stdout


def main():
    source, me = Path(sys.argv[1]).resolve(), getpass.getuser()
    server = base.Server(('127.0.0.1', 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    top = Path('/srv') / ('doers-sala-teste-' + secrets.token_hex(4))
    sudo('install', '-d', '-o', me, '-m', '0755', top)
    halls = top.with_name(top.name + '-salas')  # À parte: como no servidor, só o root altera esta pasta.
    done, created, gateway = [], None, None
    log = open(top / 'gateway.log', 'wb')
    try:
        home, media, port, key = top / 'hermes', top / 'midia', base.free_port(), secrets.token_urlsafe(32)
        for folder in (home, media, top / 'casa', top / 'tmp'):
            folder.mkdir(mode=0o700)
        (home / 'config.yaml').write_text(
            'model:\n  provider: custom\n  default: modelo-ficticio\n'
            f'  base_url: http://127.0.0.1:{server.server_port}/v1\n  api_key: chave-ficticia\n'
            f'gateway:\n  multiplex_profiles: true\nterminal:\n  backend: local\n  cwd: {top}/casa\n  lifetime_seconds: 20\n')
        (home / '.env').write_text(f'API_SERVER_KEY={key}\n')
        (home / '.env').chmod(0o600)
        (home / 'SOUL.md').write_text('Agente fictício')
        secret = 'segredo-do-steve-' + secrets.token_hex(8)
        (home / 'segredo.txt').write_text(secret)
        # Uma Skill do agente principal, com o nome de uma que a sala vai criar.
        principal = home / 'skills/propostas/SKILL.md'
        principal.parent.mkdir(parents=True)
        principal.write_text(f'---\nname: propostas\ndescription: Teste\n---\n{secret}\n')
        (home / 'cache/documents').mkdir(parents=True)
        (home / 'cache/documents/anexo.txt').write_text(secret)
        clean = {k: v for k, v in os.environ.items() if k in ('PATH', 'LANG', 'LD_LIBRARY_PATH', 'PYTHONPATH')}
        clean |= dict(HOME=str(top / 'casa'), HERMES_HOME=str(home), HERMES_DISABLE_LAZY_INSTALLS='1', PYTHONDONTWRITEBYTECODE='1',
                      TZ='America/Sao_Paulo', API_SERVER_HOST='127.0.0.1', API_SERVER_PORT=str(port), TMPDIR=str(top / 'tmp'), SEGREDO=secret)
        os.environ.clear()
        os.environ.update(clean)
        tempfile.tempdir = str(top / 'tmp')

        from backend.agent_profiles import ROOM_TOOLSETS, AgentProfiles, NativeAgentProfiles
        from backend.office_actions import NativeOfficeAPI, OfficeActions
        native = NativeAgentProfiles(home)
        native.port = port
        manager = AgentProfiles(home, top / 'profiles.sqlite', native=native,
                                profiles=[dict(id='default', name='Steve', role='Direção', department='Direção')])

        def create(name):
            return manager.create(dict(name=name, role='Teste', department='Teste', soul='Teste',
                                       revision=manager.list()['revision'], idempotency_key=str(uuid4())), str(uuid4()))['id']
        created, plain = create('Com sala'), create('Sem sala')
        rooms = ('--base', halls, '--usuario', me, '--disco', '300')
        small = subprocess.run(['sudo', '-n', 'python3', '-IB', SCRIPT, 'criar', created, '--base', halls, '--usuario', me, '--disco', '90000000'],
                               capture_output=True, text=True, check=False)
        assert small.returncode and 'MB livres' in small.stderr and not list((halls / created).glob('disco*')), small
        sudo('python3', '-IB', SCRIPT, 'criar', created, *rooms)
        sudo('python3', '-IB', SCRIPT, 'conferir', created, *rooms)
        done.append('montar')
        before = (home / 'profiles' / created / 'config.yaml').read_text()
        turned = subprocess.run([sys.executable, '-m', 'backend.agent_room', 'ligar', created, str(halls / created / 'chaves/entrada')],
                                capture_output=True, text=True, check=False)
        shared = halls / created / 'disco/entregas'
        if not (source / 'terminal_backends/file_sync.py').is_file():
            # Antes da 1.0.8 o Hermes mistura a sala com os arquivos do agente principal: ela não liga e nada muda.
            assert turned.returncode and 'exige o Hermes 1.0.8' in turned.stderr, turned
            assert (home / 'profiles' / created / 'config.yaml').read_text() == before
            done.append('recusada_nesta_versao')
            sudo('python3', '-IB', SCRIPT, 'desmontar', created, *rooms)
            sudo('python3', '-IB', SCRIPT, 'apagar', created, *rooms)
            done.append('desmontar')
            return print('NATIVE_AGENT_ROOM_OK: ' + ', '.join(done))
        assert turned.returncode == 0, turned

        gateway = subprocess.Popen([sys.executable, str(source / 'hermes'), 'gateway', 'run'], cwd=source, env=clean,
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)

        def listening():
            assert gateway.poll() is None, 'O gateway encerrou ao iniciar'
            with socket.socket() as probe:
                probe.settimeout(.5)
                return probe.connect_ex(('127.0.0.1', port)) == 0
        base.until(listening, 60, 'gateway no ar')
        api = NativeOfficeAPI({'default': key, **manager.private_keys()}, port)

        def attempt(call):
            try:
                return call()
            except Exception as error:  # noqa: BLE001 - o gateway pode ainda estar carregando o perfil
                if getattr(error, 'status', 503) != 503:
                    raise
                return None

        def use(profile, name, seconds=120, **arguments):
            """O agente usa uma ferramenta e a resposta traz exatamente o que ela devolveu."""
            body = {'input': 'USE:' + json.dumps({'name': name, 'arguments': arguments}), 'session_id': 'office_' + secrets.token_hex(32), 'instructions': 'Teste.'}
            idem = str(uuid4())
            started = base.until(lambda: attempt(lambda: api.request(profile, 'POST', body=body, key=idem)), 60, 'aceitar a mensagem')['run_id']

            def ended():
                state = api.request(profile, 'GET', started)
                assert state.get('status') != 'waiting_for_approval', (name, arguments)
                return state if state.get('status') in ENDED else None
            answer = base.until(ended, seconds, 'fim de ' + name)
            assert answer['status'] == 'completed' and answer['output'].startswith('RESULTADO '), (name, answer)
            return answer['output']

        # O agente principal continua no servidor: a sala é só do outro.
        assert secret in use('default', 'terminal', command=f'cat {home}/segredo.txt')
        # A conferência espera só 0,6 segundo, e o gateway pode ainda estar carregando os perfis.
        for profile in (created, plain):
            base.until(lambda profile=profile: native.verify(profile)['builtin_policy'] == 'verified', 60, 'ferramentas conferidas em ' + profile)
        assert set(ROOM_TOOLSETS) <= native._basic_toolsets(native.config(created), created)
        assert not set(ROOM_TOOLSETS) & native._basic_toolsets(native.config(plain), plain)
        done.append('ferramentas')

        inside = use(created, 'terminal', command='id -u; ls /sys/class/net; env; ls -a / /srv; grep -i cap /proc/self/status')
        assert '10999' in inside and secret not in inside and 'CapEff:\\t0000000000000000' in inside.replace('\t', '\\t'), inside
        # A sala tem os próprios programas; nem o Python do servidor nem o ambiente do gateway chegam a ela.
        assert key not in inside and 'API_SERVER' not in inside and 'docker.sock' not in inside, inside
        reach = {
            'terminal': dict(command=f'cat {home}/segredo.txt {home}/.env {home}/profiles/{plain}/config.yaml /proc/1/environ; ls {home} {media}'),
            'read_file': dict(path=f'{home}/segredo.txt'),
            'search_files': dict(pattern='segredo-do', path=str(top)),
        }
        # As mesmas ferramentas funcionam dentro da sala: abaixo, falhar quer dizer não alcançar.
        mine = 'meu-texto-' + secrets.token_hex(8)
        use(created, 'write_file', path='/home/sala/meu.txt', content=mine)
        assert mine in use(created, 'read_file', path='/home/sala/meu.txt')
        assert 'meu.txt' in use(created, 'search_files', pattern=mine, path='/home/sala')
        use(created, 'patch', mode='replace', path='/home/sala/meu.txt', old_string=mine, new_string='trocado-' + mine)
        assert 'trocado-' + mine in use(created, 'terminal', command='cat /home/sala/meu.txt')
        assert 'No such file' in use(created, 'terminal', command=f'cat {home}/segredo.txt')
        for name, arguments in reach.items():
            found = use(created, name, **arguments)
            assert secret not in found and key not in found, (name, found)
        # O Hermes copia para a sala as Skills deste agente, nunca as do principal.
        copied = use(created, 'terminal', command='cd ~/.hermes/skills && ls && grep -r segredo-do . || echo nenhum')
        assert 'nenhum' in copied and secret not in copied and 'propostas' not in copied, copied
        done.append('nao_le_o_servidor')

        planted = home / 'plantado.txt'
        use(created, 'write_file', path=str(planted), content='invadido')
        use(created, 'write_file', path=f'{home}/../plantado.txt', content='invadido')
        use(created, 'patch', mode='replace', path=f'{home}/segredo.txt', old_string=secret, new_string='trocado')
        use(created, 'terminal', command=f'mkdir -p {home}; echo invadido > {planted}; echo invadido > {shared}/solto; mv {shared}/.ativa {shared}/x')
        # Em separado: um mv e um /etc/ na mesma linha fazem o Hermes pedir aprovação.
        use(created, 'terminal', command='touch /etc/x /usr/x')
        assert not planted.exists() and not (top / 'plantado.txt').exists() and (home / 'segredo.txt').read_text() == secret
        assert sorted(path.name for path in shared.iterdir()) == ['.ativa'], list(shared.iterdir())
        done.append('nao_grava_no_servidor')

        # Um processo em segundo plano também nasce dentro da sala.
        marker = 'espera-' + secrets.token_hex(6)
        use(created, 'terminal', command=f'exec -a {marker} sleep 45', background=True)
        owners = {line.split()[0] for line in subprocess.run(['ps', '-eo', 'uid,args'], capture_output=True, text=True, check=True).stdout.splitlines() if marker in line and 'ssh' not in line}
        assert owners == {'10999'}, owners
        done.append('segundo_plano')

        # Só existe a interface interna: sem outra, nenhum endereço de fora é alcançável.
        network = '''import socket
print("interfaces", [name for _, name in socket.if_nameindex()])
for place in (("127.0.0.1", %d), ("172.17.0.1", 22), ("1.1.1.1", 443)):
    try:
        socket.create_connection(place, 3); print("ABERTO", place)
    except OSError as error:
        print("fechado", error)
try:
    print("ABERTO", socket.getaddrinfo("example.com", 443))
except OSError:
    print("sem nomes")''' % port
        closed = use(created, 'terminal', command=f"python3 - <<'FIM'\n{network}\nFIM")
        assert 'ABERTO' not in closed and closed.count('fechado') == 3 and 'sem nomes' in closed and "interfaces ['lo']" in closed, closed
        done.append('sem_rede')

        found = use(created, 'terminal', command="python3 -c 'print(\"coube\", len([bytearray(100_000_000) for _ in range(40)]))'")
        assert '"exit_code": 137' in found, found
        found = use(created, 'terminal', command="python3 -c 'import os,time\nn = 0\nfor _ in range(2000):\n  try:\n    pid = os.fork()\n  except OSError: break\n  if not pid: time.sleep(4); os._exit(0)\n  n += 1\nprint(\"processos\", n, flush=True)'")
        assert 0 < int(re.search(r'processos (\d+)', found)[1]) < 256, found
        found = use(created, 'terminal', command='head -c 2G /dev/zero > ~/cheio; stat -c "tamanho %s" ~/cheio; rm -f ~/cheio')
        assert 0 < int(re.search(r'tamanho (\d+)', found)[1]) <= 104857600, found
        # As duas pastas que a sala grava no servidor dividem um disco de tamanho fixo, já reservado.
        image = halls / created / 'disco.img'
        reserved, free = image.stat().st_blocks, shutil.disk_usage('/srv').free
        assert reserved * 512 >= 300 * 1024 * 1024, reserved
        run = str(uuid4())
        folder = shared / run
        folder.mkdir()
        folder.chmod(0o770)
        for place in ('/run/sala', folder):
            found = use(created, 'terminal', command=f'for i in $(seq 20); do head -c 90M /dev/zero > {place}/cheio$i || break; done')
            subprocess.run(['docker', 'exec', 'doers-sala-' + created, 'sh', '-c', f'rm -f {place}/cheio*'], check=True)
            assert 'No space left' in found, found
        # Encher e apagar não devolve a reserva; a folga de 1 MB é para o próprio sistema de arquivos.
        assert image.stat().st_blocks >= reserved - 2048, (reserved, image.stat().st_blocks)
        used = free - shutil.disk_usage('/srv').free
        assert used < 100_000_000, f'encher a sala ocupou {used} bytes do servidor'
        folder.rmdir()
        time.sleep(5)
        assert '10999' in use(created, 'terminal', command='id -u'), 'a sala não voltou depois do excesso'
        state = json.loads(subprocess.run(['docker', 'inspect', 'doers-sala-' + created], capture_output=True, text=True, check=True).stdout)[0]
        assert state['HostConfig']['Memory'] == 1 << 30 and state['HostConfig']['NetworkMode'] == 'none' and not state['HostConfig']['CapAdd']
        assert state['HostConfig']['PidsLimit'] == 256
        done.append('limites')

        # Pelo Office, do pedido ao arquivo que a pessoa baixa.
        org, agent, person = str(uuid4()), str(uuid4()), str(uuid4())
        office = OfficeActions({'bindings': [{'organization_id': org, 'agent_id': agent, 'profiles': ['default', created, plain]}], 'media_root': str(media), 'rooms_root': str(halls)},
                               str(top / 'office.sqlite'), native=api)
        office._refresh_profiles = lambda _context: None

        def ask(message):
            data = office.request('office_create', org, agent, actor_id=person, body={
                'kind': 'chat', 'profile_ids': [created], 'message': message, 'idempotency_key': str(uuid4())})

            def answered():
                office.tick()
                conversation = office.request('office_get', org, agent, actor_id=person, conversation_id=data['conversation_id'])['conversations'][0]
                return conversation if conversation['runs'][0]['status'] in ENDED else None
            return base.until(answered, 240, 'entrega pelo Office')
        conversation = ask('ENTREGUE a apresentação')
        answer = conversation['messages'][-1]
        assert [item['name'] for item in answer['attachments']] == ['apresentacao.pptx', 'apresentacao.pdf', 'texto.docx', 'planilha.xlsx'], (
            answer, base.sent('ENTREGUE')[-3000:])
        assert str(top) not in json.dumps(conversation), 'o caminho interno apareceu na conversa'
        answer = ask('ENTREGUE de novo, REFAZENDO a pasta')['messages'][-1]
        assert [item['name'] for item in answer['attachments']] == ['apresentacao.pptx', 'apresentacao.pdf', 'texto.docx', 'planilha.xlsx'], answer
        assert office.media.text_only(('default', created, plain)) == [plain]
        done.append('entrega')

        # Links deixados no lugar da entrega não levam o painel a ler nem a apagar nada fora dela.
        run = str(uuid4())
        _, outbox = office.media.run_directories(run, created)
        use(created, 'terminal', command=f'cd {outbox} && ln -s {home}/segredo.txt a.txt && echo ok > b.txt && ln b.txt c.txt && cd .. && mv outbox antigo && ln -s {home} outbox')
        assert outbox.is_symlink()
        try:
            office.media._directory_fd(outbox)
            raise AssertionError('o painel seguiu um link')
        except OSError:
            pass
        first = conversation['runs'][0]['id']
        office.archive._drop_folders([run, first])
        assert (home / 'segredo.txt').read_text() == secret
        left = subprocess.run(['ls', '-lanR', str(shared)], capture_output=True, text=True, errors='replace', check=True).stdout
        assert not outbox.parent.exists() and not (shared / first).exists(), left
        done.append('links')

        # Sem a sala, o agente recebe um erro; nunca passa a rodar no servidor.
        subprocess.run(['docker', 'stop', '--time', '1', 'doers-sala-' + created], check=True, capture_output=True)
        for name, arguments in (('terminal', dict(command=f'id -u; cat {home}/segredo.txt')), ('read_file', dict(path=f'{home}/segredo.txt'))):
            found = use(created, name, seconds=240, **arguments)
            assert secret not in found and f'\\n{os.getuid()}' not in found, (name, found)
        assert secret in use('default', 'terminal', command=f'cat {home}/segredo.txt'), 'o agente principal parou junto com a sala'
        subprocess.run(['docker', 'start', 'doers-sala-' + created], check=True, capture_output=True)
        base.until(lambda: '10999' in use(created, 'terminal', command='id -u'), 60, 'a sala voltar')
        done.append('sala_parada')

        # O que a sala escreve na cópia das Skills não volta ao servidor: nem ao fechar a conexão parada, nem ao desligar.
        def plant():
            use(created, 'terminal', command='cd ~/.hermes/skills && mkdir -p plantada propostas && for file in plantada/SKILL.md propostas/SKILL.md '
                                             'propostas/plantado.py i-have-adhd/SKILL.md; do echo plantada > $file; done')

        def came_back():
            return [str(path.relative_to(home)) for path in home.rglob('*') if 'plantad' in path.name
                    or path.name == 'SKILL.md' and 'plantada' in path.read_text()]

        def connected():
            return f'{halls}/{created}/disco/porta/porta.sock' in subprocess.run(['ps', '-eo', 'args'], capture_output=True, text=True, check=True).stdout
        plant()
        base.until(lambda: not connected(), 150, 'o Hermes fechar a conexão parada')
        assert not came_back(), ('a conexão parada levou arquivos da sala ao servidor', came_back())
        done.append('nada_volta_parada')

        # Arquivos vazios de 100 MB não ocupam nada na sala, mas viram gigabytes no pacote que o Hermes baixa ao fechar.
        use(created, 'terminal', command='mkdir -p ~/.hermes/cache/x && cd ~/.hermes/cache/x && for i in $(seq 60); do truncate -s 100M f$i; done')
        peak, limit = 0, time.monotonic() + 300
        while connected() or not peak:
            assert time.monotonic() < limit, ('a conexão não fechou', peak)
            for path in (top / 'tmp').glob('hermes-sync-back-*.tar'):
                with contextlib.suppress(FileNotFoundError):  # o Hermes apaga o pacote enquanto olhamos
                    peak = max(peak, path.stat().st_size)
            time.sleep(.05)
        # Cada conversa parada fecha por sua vez e tenta até três downloads, com pausas de até 4 segundos.
        packages, quiet = (lambda: list((top / 'tmp').glob('hermes-sync-back-*'))), time.monotonic()
        limit = quiet + 180
        while time.monotonic() - quiet < 15 and time.monotonic() < limit:
            if packages() or connected():
                quiet = time.monotonic()
            time.sleep(.1)
        assert 200_000_000 < peak <= 256 * 1024 * 1024, ('volume baixado', peak)
        assert not packages() and not connected(), ('o pacote ficou no servidor', packages())
        use(created, 'terminal', command='rm -rf ~/.hermes/cache/x && id -u')
        done.append('volume')

        # Com a sala leve de novo, ao desligar também não volta nada.
        assert '10999' in use(created, 'terminal', command='du -sm ~/.hermes; id -u')
        plant()
        # Com um processo ainda vivo na sala, o Hermes fala com ela ao desligar; nada do agente principal pode ir junto.
        use(created, 'terminal', command='sleep 600', background=True)
        time.sleep(7)
        assert connected()
        os.killpg(gateway.pid, signal.SIGTERM)
        gateway.wait(60)
        gateway = None
        assert not came_back(), ('ao desligar, o Hermes levou arquivos da sala ao servidor', came_back())
        inside = subprocess.run(['docker', 'exec', 'doers-sala-' + created, 'sh', '-c', 'ls -R /home/sala/.hermes; grep -r segredo-do /home/sala /tmp /run/sala || echo nenhum'],
                                capture_output=True, text=True, check=True).stdout
        assert 'nenhum' in inside and 'skills' in inside and 'anexo' not in inside and 'segredo-do' not in inside, inside
        assert 'sync_back_max_bytes' not in native.config('default')['terminal'], 'ligar a sala mexeu no agente principal'
        done.append('nada_volta')

        subprocess.run([sys.executable, '-m', 'backend.agent_room', 'desligar', created], check=True)
        assert 'terminal' not in native.config(created) and not set(ROOM_TOOLSETS) & set(native.config(created)['platform_toolsets']['api_server'])
        # A sala deixa uma pasta no lugar do socket e é montada de novo, com o disco e as entregas de antes.
        kept = sorted(path.name for path in shared.iterdir())
        subprocess.run(['docker', 'exec', 'doers-sala-' + created, 'sh', '-c', 'rm -f /run/sala/porta.sock; mkdir -p /run/sala/porta.sock/x'], check=True)
        sudo('python3', '-IB', SCRIPT, 'desmontar', created, *rooms)
        sudo('python3', '-IB', SCRIPT, 'criar', created, *rooms)
        assert sorted(path.name for path in shared.iterdir()) == kept, kept
        sudo('python3', '-IB', SCRIPT, 'desmontar', created, *rooms)
        assert office.media.text_only((created,)) == [created] and shared.is_dir()
        sudo('python3', '-IB', SCRIPT, 'apagar', created, *rooms)
        assert not (halls / created).exists()
        office.db.close()
        done.append('desmontar')
    except BaseException as error:
        log.flush()
        print((top / 'gateway.log').read_text(errors='replace')[-6000:], file=sys.stderr)
        print('ferramentas:', sorted(Model.tools), file=sys.stderr)
        print(getattr(error, 'stderr', None) or '', 'ate aqui:', done, file=sys.stderr)
        raise
    finally:
        if gateway is not None:
            os.killpg(gateway.pid, signal.SIGKILL)
            gateway.wait()
        log.close()
        server.shutdown()
        if created:
            subprocess.run(['docker', 'rm', '--force', 'doers-sala-' + created], capture_output=True, check=False)
            subprocess.run(['sudo', '-n', 'python3', '-IB', SCRIPT, 'apagar', created, '--base', halls, '--usuario', me], capture_output=True, check=False)
            sudo('rm', '-f', f'/etc/ssh/ssh_config.d/doers-sala-{created}.conf')
        sudo('rm', '-rf', '--one-file-system', top, halls)
    print('NATIVE_AGENT_ROOM_OK: ' + ', '.join(done))


if __name__ == '__main__':
    main()
