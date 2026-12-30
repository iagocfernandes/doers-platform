#!/usr/bin/env python3
"""Ensaia, troca e volta os serviços de integração do Steve e o relay do WhatsApp dele.

Roda como root, a partir da árvore da release: `trocar-integracoes.py ensaiar|trocar|voltar --release release.json`.
- ensaiar: sobe a versão nova em cópias do estado, confere e apaga as cópias. Os serviços no ar não mudam.
- trocar: copia o estado, troca, confere e, se algo falhar, volta sozinho.
- voltar: desfaz a troca desta release.
A conferência usa as contas reais do titular só para ler. Nunca envia, nunca apaga e nunca mostra conteúdo.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import uuid

TREE = Path(__file__).resolve().parents[2]
ORG, AGENT = 'f962982e-bb37-4799-9313-237e7f0a62fa', 'ba3b1d33-14d9-4b60-b155-5f915c1dc08c'
GUIDED, SETTINGS, RELAY = f'doers-guided-integrations-{ORG[:8]}', f'doers-integration-settings-{ORG[:8]}', 'doers-chief-whatsapp-relay'
STATE = {GUIDED: Path(f'/srv/doers/guided-integrations/{ORG}/state'), SETTINGS: Path(f'/srv/doers/platform/integration-settings/{ORG}/state')}
RUN = {GUIDED: Path(f'/run/{GUIDED}'), SETTINGS: Path(f'/run/doers-integration-settings/{ORG}')}
PANEL, WHATSAPP, GATEWAY = 'broker.sock', 'whatsapp-relay.sock', Path('/run/doers-chief-whatsapp/relay.sock')
OWNER = Path('/srv/doers/platform/chief-whatsapp-identity/binding.json')
BACKUPS, UNITS = Path('/srv/doers/private-backups'), Path('/etc/systemd/system')
RELAYS = Path('/usr/local/lib/doers-chief-whatsapp/releases')
NAME = r'ghcr\.io/iagocfernandes/doers-platform@sha256:[0-9a-f]{64}'
IMAGE = re.compile(rf'(?<= ){NAME}(?= python -m backend\.)')
READERS = {'painel': 999, 'whatsapp': 10004}  # Quem fala com cada porta.


class Stop(Exception):
    """Algo está diferente do esperado; a mensagem diz o quê."""


def need(value, reason):
    if not value:
        raise Stop(reason)
    return value


def tell(*words, stream='stdout'):
    """Fala com quem opera. Se a conexão dessa pessoa caiu, o trabalho continua."""
    try:
        print(*words, file=getattr(sys, stream), flush=True)
    except OSError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), getattr(sys, stream).fileno())


def run(*command, check=True):
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True)
    need(done.returncode == 0 or not check, f'{" ".join(map(str, command[:3]))}: {done.stderr[-400:]}')
    return done.stdout


# --- Partes sem servidor

def current(unit_text):
    """O comando em vigor de uma unidade: o último ExecStart."""
    lines = [line for line in unit_text.splitlines() if line.startswith('ExecStart=/usr/bin/docker run ')]
    need(lines and len(IMAGE.findall(lines[-1])) == 1, 'comando em uso inesperado')
    return lines[-1]


def with_image(line, image):
    need(re.fullmatch(NAME, image) and image not in line, 'a release não traz uma imagem nova')
    return IMAGE.sub(image, line)


def drop_in(names, commit):
    """Nome que vence os arquivos que já existem."""
    names = [name for name in names if name.endswith('.conf')]
    chosen = f'99-{time.strftime("%Y%m%dT%H%M%S", time.gmtime())}-main-{commit[:7]}.conf'
    need(all(name < chosen for name in names), 'outro arquivo venceria o da troca')
    return chosen


def rehearsal(line, unit, state, sockets):
    """O mesmo comando, em cópias: nada aponta para o estado nem para as portas de verdade."""
    command = ' '.join(line.removeprefix('ExecStart=').split()).replace(f'--name {unit}', f'--name ensaio-{unit}').replace('--rm ', '--rm -d ')
    for real, copy in ((STATE, state), (RUN, sockets)):
        for name, path in real.items():
            command = command.replace(f'src={path},', f'src={copy[name]},')
    copies = {str(path) for path in (*state.values(), *sockets.values())}
    good = f'--name ensaio-{unit} ' in command and not re.search(r'\s(-v|--volume)', command)
    for mount in re.findall(r'--mount[ =](\S+)', command):
        source = re.findall(r'(?:^|,)(?:src|source)=([^,]+)', mount)
        good = good and (len(source) == 1 or 'type=tmpfs' in mount)
        for path in source:
            good = good and (path in copies or 'readonly' in mount.split(','))
            good = good and not any(real == Path(path) or real in Path(path).parents or Path(path) in real.parents for real in (*STATE.values(), *RUN.values()))
    need(good, 'o ensaio usaria o serviço real')
    return command.split()


def wait(path, limit=60):
    """Espera uma conexão, não o arquivo: o de um serviço que já parou pode continuar no lugar."""
    end = time.monotonic() + limit
    while time.monotonic() < end:
        try:
            with socket.socket(socket.AF_UNIX) as probe:
                probe.settimeout(2)
                probe.connect(str(path))
            return
        except OSError:
            time.sleep(.5)
    raise Stop(f'{path.name} não abriu')


def copy_state(source, target):
    """Cópia consistente dos bancos, com o mesmo dono e a mesma permissão."""
    shutil.copytree(source, target, ignore=shutil.ignore_patterns('*-wal', '*-shm', '*-journal'))
    for path in [source, *source.rglob('*')]:
        copy = target / path.relative_to(source)
        if not copy.exists():
            continue
        if path.is_file() and '.sqlite' in path.name:
            copy.unlink()
            old, new = sqlite3.connect(f'file:{path}?mode=ro', uri=True), sqlite3.connect(copy)
            with new:
                old.backup(new)
            old.close()
            new.close()
        owner = path.stat()
        os.chown(copy, owner.st_uid, owner.st_gid)
        os.chmod(copy, owner.st_mode & 0o7777)


# --- Conferência, com a identidade de quem usa a porta

def check(kind, path, actor, waiting):
    sys.path.insert(0, str(TREE))
    from backend.operations import BrokerError, OperationClient
    OperationClient.operation_timeouts = {'connected_action': 53}
    client, extra, failed = OperationClient(path), {'context': 'whatsapp_private'} if kind == 'whatsapp' else {}, []

    def ask(operation, who=actor, **fields):
        started = time.monotonic()
        try:
            answer = client.request(operation, ORG, AGENT, profile_id='default', actor_id=who, **extra, **fields)
        except BrokerError as error:
            answer = {'codigo': error.code}
        return answer, f'{time.monotonic() - started:.1f} s'

    def act(action, who=actor, text='', **arguments):
        return ask('connected_action', who, action=action, arguments=arguments,
                   turn={'conversation': 'conferencia-' + kind, 'message': uuid.uuid4().hex, 'text': text, 'shown': []})

    def say(name, good, *more):
        tell('ok  ' if good else 'ERRO', kind, name, *more)
        if not good:
            failed.append(name)

    tools, took = ask('integration_action_tools' if kind == 'whatsapp' else 'integration_read_tools')
    say('consultas', bool(tools.get('tools')), len(tools.get('tools', [])), tools.get('codigo', ''), took)
    found, took = act(None)
    apps = [app['aplicativo'] for app in found.get('aplicativos_conectados', [])]
    say('aplicativos', bool(apps), apps, found.get('erro', found.get('codigo', '')), took)
    found, took = act('procurar', pedido='list the most recent emails in the inbox')
    say('procurar', bool(found.get('ferramentas')), len(found.get('ferramentas', [])), found.get('codigo', ''), took)
    if 'gmail' in apps:
        found, took = act('executar', ferramenta='GMAIL_FETCH_EMAILS', parametros={'max_results': 1})
        say('ler', 'resultado' in found, found.get('codigo', ''), took)
        if waiting:  # Só no ensaio: o pedido fica na cópia, que é apagada.
            found, took = act('executar', ferramenta='GMAIL_SEND_EMAIL', parametros={'recipient_email': 'ninguem@exemplo.invalid', 'subject': 'Ensaio', 'body': 'Ensaio'})
            say('enviar espera o sim', found.get('situacao') == 'esperando_confirmacao', took)
    found, took = act('confirmar', text='sim')
    say('nada é feito sem a pessoa ter visto', 'resultados' not in found and 'codigo' not in found, took)
    found, took = act(None, who=str(uuid.uuid4()))
    say('outra pessoa não vê nada', not found.get('aplicativos_conectados') and found.get('codigo') in (None, 'integration_access_denied'), took)
    return not failed


def checked(guided, settings, *more):
    actor = json.loads(OWNER.read_text())['actor_id']
    good = True
    for kind, path in (('painel', settings / PANEL), ('whatsapp', guided / WHATSAPP)):
        done = subprocess.run(['setpriv', '--reuid', str(READERS[kind]), '--regid', '987', '--clear-groups', sys.executable, '-B', __file__,
                               'conferir', '--porta', kind, '--caminho', str(path), '--pessoa', actor, *more], timeout=300)
        good = done.returncode == 0 and good
    return good


# --- Servidor

class Switch:
    def __init__(self, release):
        value = json.loads(Path(release).read_text())
        self.commit, self.image = value['commit'], value['panel_image']
        need(re.fullmatch(r'[0-9a-f]{40}', self.commit), 'release inválida')
        self.files = {'relay/relay_service.py': TREE / 'deploy/chief_whatsapp/relay_service.py',
                      'python/doers_chief_whatsapp.py': TREE / 'deploy/chief_whatsapp/doers_chief_whatsapp.py'}
        self.relay = RELAYS / hashlib.sha256(b''.join(path.read_bytes() for path in self.files.values())).hexdigest()[:16]

    def mine(self):
        """Os arquivos desta troca. Um que termina em `.voltando` não vale mais, mas a volta ainda não foi confirmada."""
        return [path for unit in (GUIDED, SETTINGS, RELAY) for end in ('', '.voltando')
                for path in (UNITS / f'{unit}.service.d').glob(f'99-*-main-{self.commit[:7]}.conf{end}')]

    def rehearse(self):
        lines = {unit: with_image(current(run('systemctl', 'cat', unit)), self.image) for unit in (GUIDED, SETTINGS)}
        base, sockets = BACKUPS / f'ensaio-integracoes-{self.commit[:7]}', Path(f'/run/doers-ensaio-{self.commit[:7]}')
        need(not base.exists() and not sockets.exists(), 'há sobra de um ensaio anterior')
        try:
            base.mkdir(mode=0o700)
            sockets.mkdir()
            os.chmod(sockets, 0o755)
            states, places = {unit: base / unit for unit in STATE}, {unit: sockets / unit for unit in RUN}
            for unit, path in STATE.items():
                copy_state(path, states[unit])
                places[unit].mkdir()
                os.chown(places[unit], path.stat().st_uid, 987)
                os.chmod(places[unit], 0o750)
            shutil.rmtree(states[GUIDED] / 'supabase-mcp', ignore_errors=True)  # A cópia nunca renova um acesso de verdade.
            for unit in (GUIDED, SETTINGS):
                run(*rehearsal(lines[unit], unit, states, places))
                wait(places[unit] / PANEL)
            need(checked(places[GUIDED], places[SETTINGS], '--ensaio'), 'o ensaio falhou')
        finally:
            for unit in (SETTINGS, GUIDED):
                run('docker', 'rm', '-f', f'ensaio-{unit}', check=False)
            shutil.rmtree(sockets, ignore_errors=True)
            shutil.rmtree(base, ignore_errors=True)
            need(not base.exists() and not sockets.exists() and not run('docker', 'ps', '-aq', '--filter', 'name=^ensaio-doers-', check=False).strip(),
                 f'sobrou algo do ensaio: apague {base}, {sockets} e os contêineres ensaio-doers-*')
        tell('ENSAIO ok; cópias apagadas')

    def restart(self, relay):
        """Reinicia cada serviço, mesmo que outro falhe, e devolve o que falhou."""
        failed = []
        run('systemctl', 'daemon-reload')
        for unit, doors in ((GUIDED, (RUN[GUIDED] / PANEL, RUN[GUIDED] / WHATSAPP)), (SETTINGS, (RUN[SETTINGS] / PANEL,)), (RELAY, (GATEWAY,))):
            try:
                if unit != RELAY or relay:
                    run('systemctl', 'restart', unit)
                for door in doors:
                    wait(door)
            except Exception as error:  # noqa: BLE001 - the next service still has to restart
                failed.append(f'{unit}: {error}')
        return failed

    def running(self):
        return [run('docker', 'inspect', '-f', '{{.Config.Image}}', unit).strip() for unit in (GUIDED, SETTINGS)]

    def switch(self):
        need(not self.mine(), 'esta release já foi trocada, ou a volta dela não terminou: use voltar')
        need(run('docker', 'image', 'inspect', '-f', '{{.Id}}', self.image, check=False).strip(), 'a imagem nova não está no servidor: rode ensaiar antes')
        lines = {unit: with_image(current(run('systemctl', 'cat', unit)), self.image) for unit in (GUIDED, SETTINGS)}
        # O serviço agora termina sem erro quando alguém o para; `always` faz o sistema religar nesse caso também.
        texts = {unit: f'[Service]\nRestart=always\nExecStart=\n{line}\n' for unit, line in lines.items()}
        relay = str(self.relay) not in run('systemctl', 'show', RELAY, '-p', 'ExecStart')
        backup = BACKUPS / time.strftime(f'integracoes-antes-de-{self.commit[:7]}-%Y%m%dT%H%M%S')
        backup.mkdir(mode=0o700)
        for unit, path in STATE.items():
            copy_state(path, backup / unit)
        if relay:
            for name, source in self.files.items():
                (self.relay / name).parent.mkdir(parents=True, exist_ok=True)
                for folder in (self.relay, (self.relay / name).parent):
                    os.chmod(folder, 0o755)
                shutil.copyfile(source, self.relay / name)
                os.chmod(self.relay / name, 0o644)
            texts[RELAY] = (f'[Service]\nWorkingDirectory={self.relay}\nEnvironment=PYTHONPATH={self.relay}/python\nExecStart=\n'
                            f'ExecStart=/usr/bin/python3 -B -s {self.relay}/relay/relay_service.py\n')
        files = {}
        for unit, text in texts.items():  # Todos os nomes antes de gravar o primeiro.
            folder = UNITS / f'{unit}.service.d'
            folder.mkdir(exist_ok=True)
            os.chmod(folder, 0o755)
            files[folder / drop_in([item.name for item in folder.iterdir()], self.commit)] = text
        try:
            for path, text in files.items():
                path.write_text(text)
                os.chmod(path, 0o644)
            started = time.monotonic()
            failed = self.restart(relay)
            need(not failed, '; '.join(failed))
            tell(f'no ar em {time.monotonic() - started:.0f} s')
            need(self.running() == [self.image] * 2, 'a imagem no ar não é a da release')
            need(checked(RUN[GUIDED], RUN[SETTINGS]), 'a conferência falhou')
        except BaseException as error:
            if self.mine():
                calm()
                tell(f'falhou, desfazendo: {error}', stream='stderr')
                self.undo()
            raise
        tell('TROCA ok; cópia em', backup)

    def undo(self):
        """Pode ser repetida: os arquivos só somem quando a versão anterior estiver confirmada no ar."""
        paths = need(self.mine(), 'não há troca desta release para desfazer')
        calm()
        for path in paths:
            if path.suffix == '.conf':
                path.rename(path.with_name(path.name + '.voltando'))
        failed = self.restart(any(RELAY in str(path) for path in paths))
        if not failed and self.image in self.running():
            failed = ['a imagem desta release continua no ar']
        need(not failed, 'a volta não terminou; rode voltar de novo. ' + '; '.join(failed))
        for path in self.mine():
            path.unlink()
        tell('VOLTA ok: a versão anterior está no ar')


def calm():
    """A volta não é interrompida no meio."""
    for number in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(number, signal.SIG_IGN)


def stop(number, _frame):
    raise Stop(f'pediram para parar (sinal {number})')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('acao', choices=('ensaiar', 'trocar', 'voltar', 'conferir'))
    parser.add_argument('--release')
    parser.add_argument('--porta', choices=tuple(READERS))
    parser.add_argument('--caminho')
    parser.add_argument('--pessoa')
    parser.add_argument('--ensaio', action='store_true')
    options = parser.parse_args(argv)
    if options.acao == 'conferir':
        raise SystemExit(0 if check(options.porta, options.caminho, options.pessoa, options.ensaio) else 1)
    os.umask(0o077)  # As cópias têm credenciais.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)  # Cair a conexão de quem opera não para a troca.
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, stop)
    try:
        need(options.release, 'diga a release com --release')
        switch = Switch(options.release)
        {'ensaiar': switch.rehearse, 'trocar': switch.switch, 'voltar': switch.undo}[options.acao]()
    except (Stop, OSError, sqlite3.Error, subprocess.TimeoutExpired) as error:
        raise SystemExit(f'parei: {error}') from None


if __name__ == '__main__':
    main()
