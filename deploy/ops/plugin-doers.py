#!/usr/bin/env python3
"""Troca os ajustes no código do Hermes do Steve pelo plugin da Doers, e desfaz.

    python3 -B plugin-doers.py conferir
    python3 -B plugin-doers.py instalar
    python3 -B plugin-doers.py voltar
    python3 -B plugin-doers.py atualizar
    python3 -B plugin-doers.py voltar-atualizacao

Roda como root, com o gateway parado; não para nem inicia serviço. Só age se cada arquivo
for exatamente o esperado. `--raiz` aponta para uma cópia, para ensaio. O agente pode escrever
na própria pasta; por isso o script só mexe nela com o usuário do agente e recusa links.

A configuração ganha só o nome do plugin na lista de ativos. O comando `hermes plugins enable`
não serve aqui: mesmo sem dependência nova, ele baixa pacotes e refaz o ambiente do Steve.

`atualizar` troca só os arquivos do plugin já instalado, em todos os agentes, e guarda os antigos.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import yaml

PLUGIN = 'doers-painel'
SOURCE = Path(__file__).resolve().parents[1] / 'hermes_plugin' / PLUGIN
UNIT = 'steve-gateway'
TEMPORARY = '.doers-troca-'
ENABLED = re.compile(r'^plugins:\n(?:[ ]+.*\n)*?[ ]+enabled:\n(?P<list>(?:[ ]+- .*\n)+)', re.M)
EMPTY = re.compile(r'^(plugins:\n(?:[ ]+.*\n)*?)([ ]+)enabled: \[\]\n', re.M)
ALONE = f'plugins:\n  enabled:\n  - {PLUGIN}\n'
IMPORT = 'from backend.office_connected_tools import add_connected_toolsets\n'
# Arquivo do Hermes 0.23.1: (com o ajuste, original, trecho que o ajuste acrescentou).
PATCHED = {
    'gateway/platforms/api_server.py': (
        'cb467ce235911ee3f7566e03054a8187975e53070a43d7b06ddf3e9c3700441f',
        '73175d668c0c683209ad047191921fe899e84b8a429470081a718ae7d163d3f6',
        '        if room_dispatch is None:\n            ' + IMPORT +
        '            enabled_toolsets = add_connected_toolsets(enabled_toolsets, session_id)\n'),
    'gateway/run_turn_runner.py': (
        'ab1a4084010065779f40ce7100c2f9a1e0983fc2ec5f701027d551112d37340c',
        '76a97f48cc5f769c84991644957e0e9d64c4be60dbd0774ec7457e740da253fb',
        '        if api is not None and room is None:\n            ' + IMPORT +
        '            ctx.enabled_toolsets = add_connected_toolsets(ctx.enabled_toolsets, ctx.session_id)\n'),
}
RELEASE = '/usr/local/lib/doers-chief-whatsapp/releases/7644f31e5a6aba33'
CODE = '/srv/doers/steve-runtime/source'
SOCKET = 'Environment="DOERS_CHIEF_WHATSAPP_SOCKET=/run/doers-chief-whatsapp/relay.sock"\n'
# O PYTHONPATH do outro drop-in (50) continua: um script do Steve usa o código do painel.
DROP_IN_BEFORE = ('[Service]\n' f'Environment="PYTHONPATH={RELEASE}/python:/srv/doers/platform/app"\n' + SOCKET + ''.join(
    f'BindReadOnlyPaths={RELEASE}/{ours}:{CODE}/{theirs}\n' for ours, theirs in (
        ('gateway/run_turn.py', 'gateway/run_turn.py'), ('gateway/run_turn_runner.py', 'gateway/run_turn_runner.py'),
        ('hermes/model_tools.py', 'model_tools.py'))))
DROP_IN_AFTER = '[Service]\n' + SOCKET


class Stop(Exception):
    """Algo está diferente do esperado; a mensagem diz o quê."""


def need(value, reason):
    if not value:
        raise Stop(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def replace(path, raw):
    """Troca o conteúdo de uma vez só, mantendo dono e permissão."""
    info = path.lstat()
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=TEMPORARY)
    try:
        with os.fdopen(descriptor, 'wb') as out:
            out.write(raw)
            out.flush()
            if (info.st_uid, info.st_gid) != (os.geteuid(), os.getegid()):
                os.fchown(out.fileno(), info.st_uid, info.st_gid)
            os.fchmod(out.fileno(), info.st_mode & 0o7777)
            os.fsync(out.fileno())
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def read(path):
    """O texto exato: quebras de linha não são convertidas."""
    return path.read_bytes().decode()


def parse(text, profile='o agente'):
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError:
        raise Stop(f'a configuração de {profile} não é YAML válido') from None
    value = {} if value is None else value
    plugins = value.get('plugins') or {} if isinstance(value, dict) else None
    need(isinstance(plugins, dict) and isinstance(plugins.get('enabled') or [], list), f'a configuração de {profile} tem formato inesperado')
    return value


def active(text, profile='o agente'):
    return list((parse(text, profile).get('plugins') or {}).get('enabled') or [])


def activate(text, on, profile='o agente'):
    """A mesma configuração, com o plugin a mais ou a menos na lista de ativos; o resto não muda nem de formato."""
    plain = lambda value: json.loads(json.dumps(value, default=str))  # noqa: E731
    before, names = parse(text, profile), active(text, profile)
    wanted = plain(before)
    if on == (PLUGIN in names):
        return text
    if on and EMPTY.search(text):
        text = EMPTY.sub(rf'\1\2enabled:\n\2- {PLUGIN}\n', text, count=1)
    elif on and 'plugins' in before:
        found = ENABLED.search(text)
        need(found, f'a lista de plugins ativos de {profile} está em um formato que não conheço')
        last = found['list'].splitlines()[-1]
        text = text[:found.end()] + last[:last.index('-')] + f'- {PLUGIN}\n' + text[found.end():]
    elif on:
        text += ('' if text.endswith('\n') or not text else '\n') + ALONE
    elif ('\n' + text).endswith('\n' + ALONE):
        text = text[:-len(ALONE)]
        del wanted['plugins']
    elif names == [PLUGIN]:
        text = re.sub(rf'^([ ]+enabled:)\n[ ]+- {PLUGIN}\n', r'\1 []\n', text, count=1, flags=re.M)
    else:
        text = re.sub(rf'^[ ]+- {PLUGIN}\n', '', text, count=1, flags=re.M)
    if 'plugins' in wanted or on:
        wanted.setdefault('plugins', {})['enabled'] = [*names, PLUGIN] if on else [n for n in names if n != PLUGIN]
    need(plain(parse(text, profile)) == wanted, f'a configuração de {profile} mudaria além da lista de plugins')
    return text


class Switch:
    def __init__(self, root='/'):
        self.root, self.real = Path(root), Path(root) == Path('/')
        self.home, self.code = self.root / 'srv/doers/steve', self.root / CODE[1:]
        self.drop_in = self.root / 'etc/systemd/system/steve-gateway.service.d/90-doers-chief-whatsapp.conf'
        self.backup = self.root / 'srv/doers/private-backups/plugin-doers'
        self.files = self.contents(SOURCE)

    @staticmethod
    def contents(folder):
        return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob('*'))
                if p.is_file() and '__pycache__' not in p.parts}

    @contextmanager
    def agent(self):
        """Age com o usuário do agente: um link criado por ele não alcança nada que ele já não alcance."""
        owner, groups = self.home.stat(), os.getgroups()
        if os.geteuid() != 0:
            yield
            return
        need(owner.st_uid != 0, 'a pasta do agente pertence ao root')
        os.setgroups([owner.st_gid])
        os.setegid(owner.st_gid)
        os.seteuid(owner.st_uid)
        try:
            yield
        finally:
            os.seteuid(0)
            os.setegid(0)
            os.setgroups(groups)

    def homes(self):
        """O agente principal e cada agente do painel: o Hermes carrega plugins por perfil."""
        profiles, found = self.home / 'profiles', {'default': self.home}
        need(not profiles.is_symlink(), 'a pasta de perfis é um link')
        for path in sorted(profiles.glob('*')):
            need(not path.is_symlink(), f'o perfil {path.name} é um link')
            if (path / 'config.yaml').is_file():
                need(path.name != 'default', 'há um perfil chamado default, nome reservado do principal')
                found[path.name] = path
        for profile, home in found.items():
            for path in (home / 'config.yaml', home / 'plugins', home / 'plugins' / PLUGIN):
                need(not path.is_symlink(), f'{path.name} de {profile} é um link')
        return found

    def writable(self, homes):
        """Confere, antes da primeira escrita, que o agente pode trocar cada arquivo sem mudar o dono."""
        owner = self.home.stat()
        for path in (*(self.code / name for name in PATCHED), *(home / 'config.yaml' for home in homes.values())):
            info = path.lstat()
            need((info.st_uid, info.st_gid) == (owner.st_uid, owner.st_gid), f'{path} tem dono diferente do agente')
            self.open_to_agent(path.parent)
        for home in homes.values():
            plugins = home / 'plugins'
            for folder in (plugins, plugins / PLUGIN, *(plugins / PLUGIN).rglob('*')):
                if folder.is_dir() and not folder.is_symlink():
                    self.open_to_agent(folder)

    @staticmethod
    def open_to_agent(folder):
        need(os.access(folder, os.R_OK | os.W_OK | os.X_OK, effective_ids=os.access in os.supports_effective_ids),
             f'o agente não pode gravar em {folder}')

    def stopped(self):
        if self.real:
            state = subprocess.run(['systemctl', 'is-active', UNIT], capture_output=True, text=True).stdout.strip()
            need(state in ('inactive', 'failed'), f'pare o {UNIT} antes (está {state or "desconhecido"})')

    def state(self):
        """'ajustes', 'plugin' ou uma parada que diz o que está fora do lugar."""
        found = set()
        for name, (patched, clean, _) in PATCHED.items():
            found.add({patched: 'ajustes', clean: 'plugin'}.get(sha((self.code / name).read_bytes()), f'{name} desconhecido'))
        found.add({DROP_IN_BEFORE: 'ajustes', DROP_IN_AFTER: 'plugin'}.get(self.drop_in.read_text(), f'{self.drop_in.name} desconhecido'))
        with self.agent():
            for profile, home in self.homes().items():
                folder, text = home / 'plugins' / PLUGIN, read(home / 'config.yaml')
                on = PLUGIN in active(text, profile)
                found.add('ajustes' if not folder.exists() and not on else 'plugin' if on and self.same(folder)
                          else f'plugin incompleto ou diferente em {profile}')
        need(len(found) == 1 and found <= {'ajustes', 'plugin'}, 'estado misturado: ' + ', '.join(sorted(found)))
        return found.pop()

    def same(self, folder):
        return folder.is_dir() and self.files == self.contents(folder)

    def install(self):
        self.stopped()
        need(self.state() == 'ajustes', 'o plugin já está instalado')
        need(not self.backup.exists(), f'já existe uma cópia em {self.backup}')
        code, homes, folders, old, new = self.plan()
        self.save({
            'arquivos': {name: (self.code / name).read_text() for name in PATCHED} | {self.drop_in.name: self.drop_in.read_text()},
            'agentes': {profile: {'antes': old[profile], 'depois': new[profile], 'tinha_plugins': folders[profile]} for profile in homes}})
        try:
            with self.agent():
                for profile, home in homes.items():
                    self.copy_plugin(home)
                    replace(home / 'config.yaml', new[profile].encode())
                for name, raw in code.items():
                    replace(self.code / name, raw)
            replace(self.drop_in, DROP_IN_AFTER.encode())
            need(self.state() == 'plugin', 'a conferência final falhou')
        except BaseException as error:
            print(f'falhou, desfazendo: {error}', file=sys.stderr)
            self.undo()
            raise

    def plan(self):
        """Tudo o que a instalação vai gravar, calculado antes da primeira escrita."""
        code = {}
        for name, (_, clean, block) in PATCHED.items():
            raw = (self.code / name).read_bytes()
            need(raw.count(block.encode()) == 1, f'trecho do ajuste não encontrado em {name}')
            code[name] = raw.replace(block.encode(), b'')
            need(sha(code[name]) == clean, f'{name} não voltaria ao original')
        with self.agent():
            homes = self.homes()
            self.writable(homes)
            old = {profile: read(home / 'config.yaml') for profile, home in homes.items()}
            folders = {profile: (home / 'plugins').is_dir() for profile, home in homes.items()}
        new = {profile: activate(text, True, profile) for profile, text in old.items()}
        return code, homes, folders, old, new

    def save(self, value):
        """A cópia só ganha o nome definitivo quando está completa no disco."""
        self.backup.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=self.backup.parent, prefix='plugin-doers-incompleto-'))
        with os.fdopen(os.open(folder / 'estado.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as out:
            json.dump(value, out, indent=1)
            out.flush()
            os.fsync(out.fileno())
        folder.rename(self.backup)

    def installed(self):
        """Os arquivos do plugin em uso, que devem ser os mesmos em todos os agentes."""
        with self.agent():
            homes, found = self.homes(), []
            for profile, home in homes.items():
                folder = home / 'plugins' / PLUGIN
                need(folder.is_dir() and PLUGIN in active(read(home / 'config.yaml'), profile), f'o plugin não está instalado em {profile}')
                need(not any(path.is_symlink() for path in folder.rglob('*')), f'há um link no plugin de {profile}')
                found.append(self.contents(folder))
                for path in (home, home / 'plugins', folder, *(p for p in folder.rglob('*') if p.is_dir())):
                    self.open_to_agent(path)
        need(all(files == found[0] for files in found), 'os agentes têm versões diferentes do plugin')
        return homes, found[0]

    def version(self, files):
        return sha(json.dumps({name: sha(raw) for name, raw in files.items()}, sort_keys=True).encode())

    def swap(self, homes, files):
        """Troca o plugin agente por agente. A pasta nova fica pronta antes de a antiga sair.

        As pastas de passagem ficam fora de `plugins`, onde o Hermes carregaria uma sobra."""
        with self.agent():
            for home in homes.values():
                folder = home / 'plugins' / PLUGIN
                self.sweep(home)
                fresh = Path(tempfile.mkdtemp(dir=home, prefix=TEMPORARY))
                for name, raw in files.items():
                    (fresh / name).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    (fresh / name).write_bytes(raw)
                    (fresh / name).chmod(0o600)
                old = home / (TEMPORARY + 'antigo')
                if folder.is_dir():
                    folder.rename(old)
                fresh.rename(folder)
                self.sweep(home)

    def update(self):
        self.stopped()
        homes, old = self.installed()
        need(old != self.files, 'o plugin já está nesta versão')
        self.backup.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=self.backup.parent, prefix=time.strftime('plugin-doers-atualizado-%Y%m%dT%H%M%S-')))
        with os.fdopen(os.open(folder / 'estado.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as out:
            json.dump({'antes': {name: raw.decode() for name, raw in old.items()}, 'depois': self.version(self.files)}, out, indent=1)
            out.flush()
            os.fsync(out.fileno())
        try:
            self.swap(homes, self.files)
            need(self.installed()[1] == self.files, 'a conferência final falhou')
        except BaseException as error:
            print(f'falhou, desfazendo: {error}', file=sys.stderr)
            self.swap(homes, old)
            raise

    def undo_update(self):
        """Devolve os arquivos que estavam em uso antes desta versão."""
        self.stopped()
        saved = [json.loads(path.read_text()) for path in sorted(self.backup.parent.glob('plugin-doers-atualizado-*/estado.json'), reverse=True)]
        saved = next((state for state in saved if state['depois'] == self.version(self.files)), None)
        need(saved, 'não há cópia da versão anterior a esta')
        with self.agent():
            homes = self.homes()
            for home in homes.values():
                self.open_to_agent(home)
                self.open_to_agent(home / 'plugins')
        old = {name: text.encode() for name, text in saved['antes'].items()}
        self.swap(homes, old)
        need(self.installed()[1] == old, 'a volta não ficou completa')

    def copy_plugin(self, home):
        target = home / 'plugins' / PLUGIN
        target.parent.mkdir(mode=0o700, exist_ok=True)
        target.mkdir(mode=0o700)
        for name, raw in self.files.items():
            (target / name).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            (target / name).write_bytes(raw)
            (target / name).chmod(0o600)

    def undo(self):
        self.stopped()
        need((self.backup / 'estado.json').is_file(), f'não há cópia em {self.backup}')
        saved = json.loads((self.backup / 'estado.json').read_text())
        # Depois de uma atualização do Hermes, a cópia antiga não serve mais.
        for name, (patched, clean, _) in PATCHED.items():
            need(sha((self.code / name).read_bytes()) in (patched, clean), f'{name} mudou depois da instalação')
        need(self.drop_in.read_text() in (DROP_IN_BEFORE, DROP_IN_AFTER), f'{self.drop_in.name} mudou depois da instalação')
        with self.agent():
            homes, wanted = self.homes(), {}
            self.writable(homes)
            for profile, home in homes.items():
                known, text = saved['agentes'].get(profile), read(home / 'config.yaml')
                # Só devolve a configuração antiga se ninguém mexeu nela depois da instalação.
                wanted[profile] = known['antes'] if known and text == known['depois'] else activate(text, False, profile)
                if wanted[profile] != (known or {}).get('antes'):
                    print(f'{profile}: a configuração mudou depois da instalação; mantive a atual, sem o plugin')
            for profile, home in homes.items():
                if read(home / 'config.yaml') != wanted[profile]:
                    replace(home / 'config.yaml', wanted[profile].encode())
                if (home / 'plugins' / PLUGIN).is_dir():
                    shutil.rmtree(home / 'plugins' / PLUGIN)
                if not saved['agentes'].get(profile, {}).get('tinha_plugins', True) and (home / 'plugins').is_dir() and not any((home / 'plugins').iterdir()):
                    (home / 'plugins').rmdir()
                self.sweep(home)
            for name in PATCHED:
                if read(self.code / name) != saved['arquivos'][name]:
                    replace(self.code / name, saved['arquivos'][name].encode())
                self.sweep((self.code / name).parent)
        if read(self.drop_in) != saved['arquivos'][self.drop_in.name]:
            replace(self.drop_in, saved['arquivos'][self.drop_in.name].encode())
        self.sweep(self.drop_in.parent)
        need(self.state() == 'ajustes', 'a volta não ficou completa')
        self.backup.rename(tempfile.mkdtemp(dir=self.backup.parent, prefix=time.strftime('plugin-doers-desfeito-%Y%m%dT%H%M%S-')))

    @staticmethod
    def sweep(folder):
        """Sobras de uma interrupção no meio de uma troca."""
        for path in folder.glob(TEMPORARY + '*'):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('acao', choices=('conferir', 'instalar', 'voltar', 'atualizar', 'voltar-atualizacao'))
    parser.add_argument('--raiz', default='/')
    options = parser.parse_args(argv)
    switch = Switch(options.raiz)
    try:
        if options.acao == 'instalar':
            switch.install()
        elif options.acao == 'voltar':
            switch.undo()
        elif options.acao == 'atualizar':
            switch.update()  # Já conferiu os arquivos novos. O estado abaixo só conhece o Hermes 0.23.1.
            print('estado: plugin atualizado | agentes:', ', '.join(switch.homes()))
            if switch.real:
                print(f'Agora: systemctl start {UNIT}')
            return
        elif options.acao == 'voltar-atualizacao':
            switch.undo_update()
            print('estado: versão anterior do plugin | agentes:', ', '.join(switch.homes()))
            return
        if options.acao == 'conferir' and switch.state() == 'ajustes':
            switch.plan()
        print('estado:', switch.state(), '| agentes:', ', '.join(switch.homes()))
    except (Stop, OSError) as error:
        raise SystemExit(f'parei: {error}') from None
    if options.acao != 'conferir' and switch.real:
        print(f'Agora: systemctl daemon-reload && systemctl start {UNIT}')


if __name__ == '__main__':
    main()
