#!/usr/bin/env python3
"""Troca os ajustes no código do Hermes do Steve pelo plugin da Doers, e desfaz.

    python3 -B plugin-doers.py conferir
    python3 -B plugin-doers.py instalar
    python3 -B plugin-doers.py voltar

Roda como root, com o gateway parado; não para nem inicia serviço. Só age se cada arquivo
for exatamente o esperado. `--raiz` aponta para uma cópia, para ensaio.

A configuração ganha só o nome do plugin na lista de ativos. O comando `hermes plugins enable`
não serve aqui: mesmo sem dependência nova, ele baixa pacotes e refaz o ambiente do Steve.
"""
import argparse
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
ENABLED = re.compile(r'^plugins:\n(?:[ ]+.*\n)*?[ ]+enabled:\n(?P<list>(?:[ ]+- .*\n)+)', re.M)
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
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix='.doers-')
    try:
        with os.fdopen(descriptor, 'wb') as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        os.chown(name, info.st_uid, info.st_gid)
        os.chmod(name, info.st_mode & 0o7777)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def activate(text, on):
    """A mesma configuração, com o plugin a mais ou a menos na lista de ativos; o resto não muda nem de formato."""
    before = yaml.safe_load(text)
    wanted = json.loads(json.dumps(before, default=str))
    names = list((before.get('plugins') or {}).get('enabled') or [])
    if on == (PLUGIN in names):
        return text
    if on:
        names.append(PLUGIN)
        if 'plugins' in before:
            found = ENABLED.search(text)
            need(found, 'a lista de plugins ativos está em um formato que não conheço')
            last = found['list'].splitlines()[-1]
            text = text[:found.end()] + last[:last.index('-')] + f'- {PLUGIN}\n' + text[found.end():]
        else:
            text += ('' if text.endswith('\n') else '\n') + ALONE
        wanted.setdefault('plugins', {})['enabled'] = names
    elif text.endswith('\n' + ALONE):
        text = text[:-len(ALONE)]
        del wanted['plugins']
    else:
        need(len(names) > 1, 'o plugin é o único ativo; tire-o da configuração à mão')
        text = re.sub(rf'^[ ]+- {PLUGIN}\n', '', text, count=1, flags=re.M)
        wanted['plugins']['enabled'] = [n for n in names if n != PLUGIN]
    need(json.loads(json.dumps(yaml.safe_load(text), default=str)) == wanted, 'a configuração mudaria além da lista de plugins')
    return text


class Switch:
    def __init__(self, root='/'):
        self.root, self.real = Path(root), Path(root) == Path('/')
        self.home, self.code = self.root / 'srv/doers/steve', self.root / CODE[1:]
        self.drop_in = self.root / 'etc/systemd/system/steve-gateway.service.d/90-doers-chief-whatsapp.conf'
        self.backup = self.root / 'srv/doers/private-backups/plugin-doers'

    def homes(self):
        """O agente principal e cada agente do painel: o Hermes carrega plugins por perfil."""
        return {'default': self.home} | {p.name: p for p in sorted((self.home / 'profiles').glob('*')) if (p / 'config.yaml').is_file()}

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
        for profile, home in self.homes().items():
            folder, active = home / 'plugins' / PLUGIN, self.active(home)
            found.add('ajustes' if not folder.exists() and not active else 'plugin' if folder.is_dir() and self.same(folder) and active
                      else f'plugin incompleto ou diferente em {profile}')
        need(len(found) == 1 and found <= {'ajustes', 'plugin'}, 'estado misturado: ' + ', '.join(sorted(found)))
        return found.pop()

    @staticmethod
    def active(home):
        return PLUGIN in ((yaml.safe_load((home / 'config.yaml').read_text()).get('plugins') or {}).get('enabled') or [])

    @staticmethod
    def same(folder):
        files = lambda base: {str(p.relative_to(base)): sha(p.read_bytes()) for p in base.rglob('*')  # noqa: E731
                              if p.is_file() and '__pycache__' not in p.parts}
        return files(folder) == files(SOURCE)

    def install(self):
        self.stopped()
        need(self.state() == 'ajustes', 'o plugin já está instalado')
        need(not self.backup.exists(), f'já existe uma cópia em {self.backup}')
        self.backup.mkdir(mode=0o700, parents=True)
        saved = {'arquivos': {}, 'agentes': {}}
        for index, path in enumerate([*(self.code / name for name in PATCHED), self.drop_in]):
            (self.backup / f'{index}').write_bytes(path.read_bytes())
            saved['arquivos'][str(path.relative_to(self.root))] = f'{index}'
        for profile, home in self.homes().items():
            (self.backup / f'{profile}.yaml').write_bytes((home / 'config.yaml').read_bytes())
            saved['agentes'][profile] = None
        for path in self.backup.iterdir():
            path.chmod(0o600)
        self.save(saved)
        try:
            for profile, home in self.homes().items():
                self.copy_plugin(home)
                config = home / 'config.yaml'
                replace(config, activate(config.read_text(), True).encode())
                saved['agentes'][profile] = sha(config.read_bytes())
                self.save(saved)
            for name, (_, clean, block) in PATCHED.items():
                raw = (self.code / name).read_bytes()
                need(raw.count(block.encode()) == 1, f'trecho do ajuste não encontrado em {name}')
                raw = raw.replace(block.encode(), b'')
                need(sha(raw) == clean, f'{name} não voltou ao original')
                replace(self.code / name, raw)
            replace(self.drop_in, DROP_IN_AFTER.encode())
            need(self.state() == 'plugin', 'a conferência final falhou')
        except BaseException as error:
            print(f'falhou, desfazendo: {error}', file=sys.stderr)
            self.undo()
            raise

    def copy_plugin(self, home):
        owner, target = home.stat(), home / 'plugins' / PLUGIN
        target.parent.mkdir(mode=0o700, exist_ok=True)
        os.chown(target.parent, owner.st_uid, owner.st_gid)
        shutil.copytree(SOURCE, target, copy_function=shutil.copyfile, ignore=shutil.ignore_patterns('__pycache__'))
        for path in (target, *target.rglob('*')):
            os.chown(path, owner.st_uid, owner.st_gid)
            path.chmod(0o700 if path.is_dir() else 0o600)

    def save(self, value):
        path = self.backup / 'estado.json'
        path.write_text(json.dumps(value, indent=2))
        path.chmod(0o600)

    def undo(self):
        self.stopped()
        need((self.backup / 'estado.json').is_file(), f'não há cópia em {self.backup}')
        saved = json.loads((self.backup / 'estado.json').read_text())
        # Depois de uma atualização do Hermes, a cópia antiga não serve mais.
        for name, (patched, clean, _) in PATCHED.items():
            need(sha((self.code / name).read_bytes()) in (patched, clean), f'{name} mudou depois da instalação')
        need(self.drop_in.read_text() in (DROP_IN_BEFORE, DROP_IN_AFTER), f'{self.drop_in.name} mudou depois da instalação')
        for name, copy in saved['arquivos'].items():
            replace(self.root / name, (self.backup / copy).read_bytes())
        for profile, home in self.homes().items():
            config = home / 'config.yaml'
            # Só devolve a configuração antiga se ninguém mexeu nela depois da instalação.
            if saved['agentes'].get(profile) == sha(config.read_bytes()):
                replace(config, (self.backup / f'{profile}.yaml').read_bytes())
            elif self.active(home):
                replace(config, activate(config.read_text(), False).encode())
                print(f'{profile}: a configuração mudou depois da instalação; mantive a atual, sem o plugin')
            if (home / 'plugins' / PLUGIN).is_dir():
                shutil.rmtree(home / 'plugins' / PLUGIN)
        need(self.state() == 'ajustes', 'a volta não ficou completa')
        done = tempfile.mkdtemp(dir=self.backup.parent, prefix=time.strftime('plugin-doers-desfeito-%Y%m%dT%H%M%S-'))
        self.backup.rename(done)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('acao', choices=('conferir', 'instalar', 'voltar'))
    parser.add_argument('--raiz', default='/')
    options = parser.parse_args(argv)
    switch = Switch(options.raiz)
    try:
        if options.acao == 'instalar':
            switch.install()
        elif options.acao == 'voltar':
            switch.undo()
        print('estado:', switch.state(), '| agentes:', ', '.join(switch.homes()))
    except Stop as error:
        raise SystemExit(f'parei: {error}') from None
    if options.acao != 'conferir' and switch.real:
        print(f'Agora: systemctl daemon-reload && systemctl start {UNIT}')


if __name__ == '__main__':
    main()
