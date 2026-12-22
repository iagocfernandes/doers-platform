#!/usr/bin/env python3
"""Primeira publicação manual da main só na Doers, ao lado do painel compartilhado.

  conferir   só leitura
  aplicar    simula; com --executar, troca os três serviços e sobe o painel P0
  reverter   simula; com --executar, volta ao conjunto anterior

Não toca no link `app`, no compose do painel atual nem no steve-gateway. O código
novo entra por drop-ins do systemd, visíveis só para os três serviços da Doers.
Roteiro: docs/operacao/janelas/p0-publicacao-doers.md
"""

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from deployer import Rejected, Runner, atomic_write, office_busy, read_release, verify_installed  # noqa: E402

ORG = 'f962982e-bb37-4799-9313-237e7f0a62fa'
AGENT = 'ba3b1d33-14d9-4b60-b155-5f915c1dc08c'
SERVICES = ('doers-control.service', 'doers-office.service', 'doers-provider-office.service')
GATEWAY = 'steve-gateway.service'
CONTAINER = 'doers-platform-p0'
# Suspenso e já em loop no servidor: reinicia sozinho a cada poucos segundos.
LOOPING = 'doers-provider-joao.service'
DROPIN, GUARD = 'zz-p0-doers.conf', 'zz-p0-preserve.conf'
CURRENT_HEALTH = 'https://doers.srv1954243.hstgr.cloud/api/health'
NEIGHBOR = re.compile(r'doers|steve|marina|hermes|docker|traefik')
OLD_TOOLS, NEW_TOOLS = '/run/doers-office/connected-tools.sock', '/run/doers-office-tools/connected-tools.sock'
TABLES = ('agent_profile_records', 'agent_profile_commands', 'agent_profile_preferences')
PROVIDER_SOCKET = '/run/doers-provider-office/provider.sock'
HEALTH_SECONDS, STEADY_SECONDS = 120, 12  # RestartSec=3: um serviço em loop reinicia nesse intervalo.


def digest(value):
    # Igual a backend.agent_profiles.digest; o teste compara os dois.
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def scopes(home):
    return digest(home), digest([home, ORG, AGENT])


def imported_connections(database):
    """Perfis cujas conexões o controle novo removeria ao iniciar (não volta)."""
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=3)) as db:
        found = {pid for pid, metadata in db.execute('SELECT id,metadata FROM agent_profile_records')
                 if any(ref.get('source_profile_id') != pid
                        for ref in json.loads(metadata).get('integrations') or [])}
        found |= {row[0] for row in db.execute(
            "SELECT profile FROM agent_profile_commands "
            "WHERE operation='patch' AND status='pending' AND profile!='default'")}
    return sorted(found)


def restore_scope(database, home):
    """Devolve ao código antigo os registros que o novo passou para outro escopo."""
    old, new = scopes(home)
    owner = database.stat()
    with closing(sqlite3.connect(database, timeout=5, isolation_level=None)) as db:
        db.execute('BEGIN IMMEDIATE')
        count = {scope: db.execute(f'SELECT count(*) FROM {TABLES[0]} WHERE scope=?', (scope,)).fetchone()[0]
                 for scope in (old, new)}
        if count[old] and count[new]:
            raise Rejected('escopo duplicado em ' + database.name)
        if count[new]:
            # Uma nova subida precisa refazer a revisão das conexões.
            db.execute("DELETE FROM agent_profile_preferences WHERE scope=? AND key='mcp_ownership_v1'", (new,))
            for table in TABLES:
                db.execute(f'UPDATE {table} SET scope=? WHERE scope=?', (old, new))
        db.execute('COMMIT')
    for suffix in ('-wal', '-shm'):
        path = Path(str(database) + suffix)
        if path.exists():
            os.chown(path, owner.st_uid, owner.st_gid)
    return count[new]


def busy_when_stopped(database):
    # Sem o serviço, abrir o original como root criaria auxiliares do SQLite com dono errado.
    with tempfile.TemporaryDirectory() as directory:
        for suffix in ('', '-wal'):
            source = Path(str(database) + suffix)
            if source.exists():
                shutil.copyfile(source, Path(directory) / ('office.sqlite' + suffix))
        copy = Path(directory) / 'office.sqlite'
        with closing(sqlite3.connect(copy)) as db:
            db.execute('SELECT 1 FROM office_runs LIMIT 1').fetchone()
            return office_busy(copy)


def connect(path):
    with closing(socket.socket(socket.AF_UNIX)) as client:
        client.settimeout(5)
        client.connect(path)


class P0:
    def __init__(self, commit, host, runner=None, root=Path('/')):
        if not re.fullmatch(r'[0-9a-f]{40}', commit) or not re.fullmatch(r'[a-z0-9.-]{4,200}', host):
            raise Rejected('commit ou endereço inválido')
        self.commit, self.host, self.runner = commit, host, runner or Runner()
        self.root = root
        self.platform = root / 'srv/doers/platform'
        self.release = self.platform / 'releases' / commit
        self.config, self.state = self.platform / 'config', self.platform / 'p0'
        self.database = self.platform / 'office/actions.sqlite'
        self.profiles = self.platform / f'control/profiles-{AGENT}.sqlite'
        self.snapshot = self.state / 'antes.json'
        self.units = root / 'etc/systemd/system'

    def command(self, *argv, timeout=180):
        try:
            return self.runner.run(list(argv), timeout=timeout).decode()
        except (OSError, subprocess.SubprocessError):
            raise Rejected('falhou: ' + ' '.join(argv[:3])) from None

    def show(self, unit, field):
        return self.command('systemctl', 'show', '--property=' + field, '--value', '--', unit).strip()

    def neighbors(self):
        """Tudo que não pode reiniciar: units ativas e containers, menos o conjunto da Doers."""
        result = {}
        for line in self.command('systemctl', 'list-units', '--type=service', '--state=running',
                                 '--no-legend', '--plain').splitlines():
            unit = line.split()[0] if line.split() else ''
            if NEIGHBOR.search(unit) and unit not in SERVICES:
                result[unit] = self.show(unit, 'MainPID')
        for line in self.command('docker', 'ps', '--no-trunc', '--format', '{{.Names}} {{.ID}}').splitlines():
            name, identifier = line.split()
            if name != CONTAINER:
                started = self.command('docker', 'inspect', '--format', '{{.State.StartedAt}}', identifier).strip()
                result['container ' + name] = identifier + ' ' + started
        return result

    def binding(self, name):
        data = json.loads((self.config / name).read_text())
        return data['bindings'] if isinstance(data, dict) else data

    def tools_socket(self):
        environ = self.root / 'proc' / self.show(GATEWAY, 'MainPID') / 'environ'
        for item in environ.read_bytes().split(b'\0'):
            if item.startswith(b'DOERS_OFFICE_TOOLS_SOCKET='):
                return item.split(b'=', 1)[1].decode()
        return None

    def files(self):
        """Arquivos novos, por caminho: (conteúdo, modo)."""
        # Só o Steve: a Doers também tem o assistente piloto, cujo broker continua antigo.
        doers = [entry for entry in self.binding('agent-bindings.json')
                 if (entry['organization_id'], entry['agent_id']) == (ORG, AGENT)]
        if len(doers) != 1:
            raise Rejected('vínculo da Doers inesperado em agent-bindings.json')
        entry = doers[0]
        if not all(entry.get(key) for key in ('broker_socket', 'office_socket', 'provider_socket')):
            raise Rejected('vínculo da Doers sem os três sockets explícitos')
        # Ausente equivale, no painel atual, a False: não amplia nem reduz acesso.
        policy = entry.get('provider_subscription_only') is True
        # O painel novo também exige a chave: sem ela, recusa toda escrita no provedor.
        doers = [dict(entry, provider_subscription_only=policy)]
        for name in ('control-bindings.json', 'office-actions.json', 'provider-office-bindings.json'):
            if [(row['organization_id'], row['agent_id']) for row in self.binding(name)] != [(ORG, AGENT)]:
                raise Rejected(name + ' não é exclusivo da Doers')
        provider = [dict(row, provider_subscription_only=policy)
                    for row in self.binding('provider-office-bindings.json')]
        sockets = {str(Path(value).parent) for key, value in entry.items() if key.endswith('_socket') and value}
        if any(not re.fullmatch(r'/run/doers-[a-z0-9-]+(/[0-9a-f-]{36})?', path) for path in sockets):
            raise Rejected('socket da Doers fora de /run/doers-*')
        compose = {'services': {'panel': {
            'image': self.image, 'container_name': CONTAINER, 'user': '999:987', 'restart': 'unless-stopped',
            'env_file': str(self.config / 'platform.env'),
            'environment': {'FORWARDED_ALLOW_IPS': '172.16.1.1', 'DOERS_ALLOWED_HOSTS': self.host + ',127.0.0.1',
                            'DOERS_AGENT_BINDINGS_FILE': '/run/doers/agent-bindings.json',
                            # Sem socket global: só o vínculo explícito da Doers.
                            'DOERS_OFFICE_SOCKET': '', 'DOERS_PROVIDER_SOCKET': '',
                            # O diretório de assistentes não é montado aqui.
                            'DOERS_ASSISTANT_PUBLIC_ORIGIN': '', 'DOERS_ASSISTANT_DB': ''},
            'read_only': True, 'tmpfs': ['/tmp:size=32m,mode=1777'], 'cap_drop': ['ALL'],
            'security_opt': ['no-new-privileges:true'], 'pids_limit': 128, 'mem_limit': '256m', 'cpus': 0.5,
            'volumes': [f'{self.state}/agent-bindings.json:/run/doers/agent-bindings.json:ro',
                        *(f'{path}:{path}:ro' for path in sorted(sockets))],
            'networks': ['platform'],
            'labels': {'traefik.enable': 'true', 'traefik.docker.network': 'doers-platform',
                       f'traefik.http.routers.{CONTAINER}.rule': f'Host(`{self.host}`)',
                       f'traefik.http.routers.{CONTAINER}.entrypoints': 'websecure',
                       f'traefik.http.routers.{CONTAINER}.tls.certresolver': 'letsencrypt',
                       f'traefik.http.routers.{CONTAINER}.service': CONTAINER,
                       f'traefik.http.services.{CONTAINER}.loadbalancer.server.port': '4188'}}},
            'networks': {'platform': {'external': True, 'name': 'doers-platform'}}}
        # Preserve: sem ele, parar o provedor apagaria o diretório montado no painel atual.
        overlay = (f'[Service]\nBindReadOnlyPaths={self.release}:{self.old_release()}\n'
                   'RuntimeDirectoryPreserve=yes\n')
        extra = {
            SERVICES[1]: f'BindReadOnlyPaths={self.state}/agent-bindings.json:{self.config}/agent-bindings.json\n'
                         'ExecStartPre=+/usr/bin/install -d -m 2750 -o 999 -g steve-staging /run/doers-office-tools\n'
                         'RuntimeDirectory=doers-office-tools\nReadWritePaths=/run/doers-office-tools\n',
            SERVICES[2]: f'BindReadOnlyPaths={self.state}/provider-office-bindings.json:'
                         f'{self.config}/provider-office-bindings.json\n'
                         # O provedor não inicia se o socket anterior existir, e a pasta agora é preservada.
                         f'ExecStartPre=/usr/bin/rm -f {PROVIDER_SOCKET}\n'}
        text = {self.state / 'agent-bindings.json': doers, self.state / 'provider-office-bindings.json': provider,
                self.state / 'compose.json': compose}
        return ({path: (json.dumps(data, indent=2) + '\n', 0o640) for path, data in text.items()} |
                {self.units / (unit + '.d') / DROPIN: (overlay + extra.get(unit, ''), 0o644) for unit in SERVICES})

    def check(self):
        """Só leitura. Levanta Rejected no primeiro impedimento."""
        release = read_release(self.state / 'release.json', self.commit)
        self.image = release['panel_image']
        verify_installed(self.release, release['files'])
        label = self.command('docker', 'image', 'inspect', '--format',
                             '{{ index .Config.Labels "org.opencontainers.image.revision" }}', self.image)
        if label.strip() != self.commit:
            raise Rejected('a imagem local não é deste commit')
        if self.snapshot.exists() or any((self.units / (unit + '.d') / DROPIN).exists() for unit in SERVICES):
            raise Rejected('já existe uma troca P0; confira antes ou use reverter')
        files = self.files()
        for unit in SERVICES:
            if self.show(unit, 'ActiveState') != 'active':
                raise Rejected(unit + ' não está ativo')
        neighbors = self.steady_neighbors()
        if GATEWAY not in neighbors:
            raise Rejected('steve-gateway não está ativo')
        # O daemon-reload é do host inteiro: ele aplicaria edições pendentes de outros clientes.
        # Inclui parados, em loop e timers: a edição valeria no próximo início deles.
        units = {line.split()[0] for line in self.command(
            'systemctl', 'list-units', '--all', '--type=service,timer,socket', '--no-legend', '--plain').splitlines()
            if line.split() and NEIGHBOR.search(line)}
        for unit in sorted(units.union(SERVICES)):
            if self.show(unit, 'NeedDaemonReload') != 'no':
                raise Rejected(unit + ' tem edição de unit ainda não carregada')
        home = self.home()
        with closing(sqlite3.connect(self.profiles.as_uri() + '?mode=ro', uri=True, timeout=3)) as db:
            found = {row[0] for row in db.execute(f'SELECT DISTINCT scope FROM {TABLES[0]}')}
        if found != {scopes(home)[0]}:
            raise Rejected('registro de perfis em estado desconhecido')
        if affected := imported_connections(self.profiles):
            raise Rejected('conexões importadas seriam removidas dos perfis: ' + ', '.join(affected))
        tools = self.tools_socket()
        if tools not in (None, OLD_TOOLS, NEW_TOOLS):
            raise Rejected('socket de ferramentas do gateway desconhecido')
        if office_busy(self.database):
            raise Rejected('Office ocupado; espere, não force')
        return files, neighbors, tools

    def old_release(self):
        # Destino real do link: a montagem cobre este diretório só dentro dos três serviços.
        target = (self.platform / 'app').resolve(strict=True)
        if target == self.release or not target.is_dir():
            raise Rejected('link app inesperado')
        return target

    def loaded(self):
        """Prova, pela visão de cada processo, que ele enxerga o código novo."""
        name = 'backend/service_protocol.py'
        for unit in SERVICES:
            view = self.root / 'proc' / self.show(unit, 'MainPID') / 'root'
            path = view / str(self.old_release() / name).lstrip('/')
            if path.read_bytes() != (self.release / name).read_bytes():
                raise Rejected(unit + ' não enxerga a release nova')

    def home(self):
        home = Path(self.binding('control-bindings.json')[0]['hermes_home'])
        if home != home.resolve():
            raise Rejected('home do Hermes passa por link')
        return str(home)

    def services(self, action, units=SERVICES):
        for unit in units:
            if action == 'start' and unit == SERVICES[2]:
                # Vale também para o código antigo, que volta sem o ExecStartPre da troca.
                (self.root / PROVIDER_SOCKET.lstrip('/')).unlink(missing_ok=True)
            self.command('systemctl', action, '--', unit)

    def tools_link(self, create):
        link = self.root / OLD_TOOLS.lstrip('/')
        if link.is_symlink() or (create and link.is_socket()):
            link.unlink()
        if create:
            link.symlink_to(NEW_TOOLS)

    def healthy(self, url, compatible):
        deadline = self.runner.monotonic() + HEALTH_SECONDS
        while self.runner.monotonic() < deadline:
            try:
                code, data = self.runner.get_json(url, None, timeout=5)
                if (code == 200 and (not compatible or data['control_protocol']['compatible'] is True)
                        and all(self.show(unit, 'ActiveState') == 'active' for unit in SERVICES)):
                    return
            except (OSError, ValueError, KeyError, TypeError, Rejected):
                pass
            self.runner.sleep(3)
        raise Rejected('sem saúde em ' + url)

    def settled(self):
        """A saúde do painel só consulta o controle: aqui os três atendem e não estão em loop."""
        entry = next(row for row in self.binding('agent-bindings.json')
                     if (row['organization_id'], row['agent_id']) == (ORG, AGENT))

        def sample():
            for key in ('broker_socket', 'office_socket', 'provider_socket'):
                connect(entry[key])
            return [(self.show(unit, 'ActiveState'), self.show(unit, 'MainPID'), self.show(unit, 'NRestarts'))
                    for unit in SERVICES]
        deadline = self.runner.monotonic() + HEALTH_SECONDS
        while self.runner.monotonic() < deadline:
            try:
                first = sample()
                self.runner.sleep(STEADY_SECONDS)
                if sample() == first and all(state == 'active' for state, _, _ in first):
                    return
            except OSError:
                self.runner.sleep(3)
        raise Rejected('serviços da Doers sem resposta ou reiniciando')

    def steady_neighbors(self):
        # O vizinho em loop conhecido acusaria a troca por engano; outro instável impede começar.
        first = self.neighbors()
        self.runner.sleep(STEADY_SECONDS)
        self.unchanged(first)
        return {name: value for name, value in first.items() if name != LOOPING}

    def unchanged(self, before):
        after = self.neighbors()
        if changed := sorted(name for name in before
                             if name != LOOPING and before[name] != after.get(name)):
            raise Rejected('mudou fora da Doers: ' + ', '.join(changed))

    def compose(self, *args):
        self.command('docker', 'compose', '--project-name', 'doers-p0', '--file',
                     str(self.state / 'compose.json'), *args, timeout=300)

    def apply(self):
        files, before, tools = self.check()
        atomic_write(self.snapshot, json.dumps({'commit': self.commit, 'neighbors': before}).encode(), 0o600)
        for path, (content, mode) in files.items():
            path.parent.mkdir(mode=0o755, exist_ok=True)
            atomic_write(path, content.encode(), mode)
            if path.parent == self.state:
                os.chown(path, 0, 987)
        self.command('systemctl', 'daemon-reload')
        self.services('stop')
        # Com o Office parado ninguém entra na fila: esta leitura vale para a troca.
        if busy_when_stopped(self.database):
            self.remove_dropins()
            self.services('start')
            self.snapshot.unlink()
            raise Rejected('entrou trabalho antes da parada; serviços antigos religados')
        self.services('start')
        if tools == OLD_TOOLS:
            self.tools_link(True)
        self.settled()
        # Depois dos serviços: o diretório do provedor é recriado a cada início.
        self.compose('up', '--detach')
        self.healthy(f'https://{self.host}/api/health', True)
        self.loaded()
        self.unchanged(before)

    def remove_dropins(self):
        for unit in SERVICES:
            for name in (DROPIN, GUARD):
                (self.units / (unit + '.d') / name).unlink(missing_ok=True)
        self.command('systemctl', 'daemon-reload')

    def revert(self):
        # Compara com agora, não com o dia da troca: reinícios legítimos não podem travar a volta.
        # Sem exigir estabilidade: um vizinho instável não pode impedir a volta.
        before = self.neighbors()
        if (self.state / 'compose.json').exists():
            self.compose('down')
        # O drop-in da troca pode não estar carregado. Sem esta proteção, parar o provedor
        # apagaria o diretório dele, que está montado no painel de todos os clientes.
        guard = self.units / (SERVICES[2] + '.d') / GUARD
        guard.parent.mkdir(mode=0o755, exist_ok=True)
        atomic_write(guard, b'[Service]\nRuntimeDirectoryPreserve=yes\n', 0o644)
        self.command('systemctl', 'daemon-reload')
        self.services('stop')
        # Antes de remover os drop-ins: se algo religar o controle no meio, será o novo,
        # que só refaz a migração. O antigo recriaria os perfis e travaria a volta.
        restored = restore_scope(self.profiles, self.home())
        self.remove_dropins()
        self.tools_link(False)
        self.services('start')
        self.settled()
        self.healthy(CURRENT_HEALTH, False)
        self.unchanged(before)
        self.snapshot.rename(self.state / 'antes-revertido.json')
        return restored


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('acao', choices=('conferir', 'aplicar', 'reverter'))
    parser.add_argument('--commit', required=True)
    parser.add_argument('--host', required=True, help='endereço próprio do painel P0')
    parser.add_argument('--executar', action='store_true')
    args = parser.parse_args(argv)
    p0 = None
    try:
        if os.geteuid() != 0:
            raise Rejected('rode com sudo')
        p0 = P0(args.commit, args.host)
        if args.acao == 'reverter':
            if not p0.snapshot.exists():
                raise Rejected('não há troca P0 registrada')
            if not args.executar:
                print('SIMULAÇÃO: remove o painel P0 e os três drop-ins, devolve o registro de perfis '
                      'ao formato antigo e religa os serviços antigos.')
                return 0
            print(f'REVERTIDO; {p0.revert()} perfis devolvidos ao registro antigo')
        elif args.acao == 'aplicar' and args.executar:
            p0.apply()
            print('NO AR em https://' + args.host)
        else:
            files, neighbors, tools = p0.check()
            print(f'LIVRE; {len(neighbors)} vizinhos vigiados; socket de ferramentas do gateway: {tools}')
            if args.acao == 'aplicar':
                # Caminhos, não conteúdo: os bindings são privados.
                print('SIMULAÇÃO: para e religa ' + ', '.join(SERVICES) + ', sobe ' + CONTAINER + ' e grava:')
                print('\n'.join(f'  {path}' for path in files))
    except (Rejected, OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        # Só o tipo de erros inesperados: a mensagem poderia citar conteúdo privado.
        print('PARE: ' + (str(error) if isinstance(error, Rejected) else type(error).__name__), file=sys.stderr)
        if args.executar and args.acao == 'aplicar' and p0 and p0.snapshot.exists():
            print('A troca começou. Rode reverter --executar.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
