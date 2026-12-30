"""Confere se o Hermes instalado ainda oferece cada ponto interno que o painel usa.

Lê os imports do Hermes no nosso código, resolve cada um no Hermes apontado e confere
se as chamadas ainda cabem na assinatura. Confere também arquivos, rotas e o recibo da execução. Não abre conexões, não chama modelo e usa uma
casa temporária. Rode com o Python do Hermes e o código dele no PYTHONPATH:

    PYTHONPATH="$PWD:$HERMES" "$HERMES/.venv/bin/python" scripts/check_hermes_contract.py --hermes "$HERMES"

Prova nome e assinatura, não comportamento. Saída 0: tudo presente. 1: algo mudou.
O aviso HERMES_REVISAR_ANTES_DA_TROCA não falha o teste, mas impede a troca de versão no Steve.
"""
import argparse
import ast
import contextlib
import hashlib
import importlib
import inspect
import os
from pathlib import Path
import re
import socket
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
# Código nosso que roda dentro do Python do Hermes. Os ajustes aplicados por texto nas
# imagens de clientes (deploy/tenants/*overlay*, fixtures) têm testes próprios.
SOURCES = ('backend/*.py', 'deploy/chief_whatsapp/*.py', 'deploy/fazenda_control/*.py', 'deploy/hermes_plugin/*/*.py',
           'deploy/tenants/start_clickup_desktop.py', 'deploy/tenants/transport_update.py', 'scripts/steve-source-handoff.py')
# Módulos do Hermes que o nosso código guarda ou recebe por parâmetro, com o nome usado em cada arquivo.
PASSED = {
    'backend/broker.py': {'jobs': 'cron.jobs'},
    'backend/agent_admin.py': {'jobs': 'cron.jobs'},
    'backend/office_computer_control.py': {'lease': 'tools.bot_desktop.lease', 'native': 'tools.bot_desktop.lease'},
    'backend/provider_native_worker.py': {'auth': 'hermes_cli.auth', 'config': 'hermes_cli.config',
                                          'codex': 'hermes_cli.auth_codex'},
}
# Caminho alternativo já tratado no nosso código: ausência não é quebra.
FALLBACKS = {
    ('backend/agent_profiles.py', 'terminal_backends.file_sync', 'FileSyncManager'): 'sem ele, a sala do agente não liga',
    ('backend/memory_view.py', 'tools.memory_tool', 'MemoryStore'): 'usado só quando tools.memory_tool_store falta',
}
# O que usamos sem importar: arquivos, rotas do gateway e o recibo de cada execução.
FILES = ('hermes', 'hermes_cli/auth_codex.py', 'scripts/whatsapp-bridge/bridge.js', 'tools/tts_tool.py')
ROUTES = (('POST', '/v1/runs'), ('GET', '/v1/runs/{run_id}'), ('GET', '/v1/runs/{run_id}/events'),
          ('POST', '/v1/runs/{run_id}/stop'), ('POST', '/v1/runs/{run_id}/approval'),
          ('POST', '/v1/runs/{run_id}/steer'), ('GET', '/v1/toolsets'),
          ('GET', '/api/sessions/{session_id}'), ('GET', '/api/sessions/{session_id}/messages'))
RECEIPT = {'session_admissions': {'admission_id', 'principal_id', 'request_id', 'status', 'outcome'},
           'state_meta': {'key', 'value'}}
# Diferenças conhecidas do Steve em relação ao Hermes público: ajuste de reações do WhatsApp.
STEVE_EDITS = {'scripts/whatsapp-bridge/bridge.js', 'scripts/whatsapp-bridge/addressed_reactions.js'}


def hermes_names(source):
    """Nomes que podem ser importados a partir da raiz do Hermes."""
    return ({p.stem for p in source.glob('*.py')} | {p.name for p in source.iterdir()
            if p.is_dir() and any(p.glob('*.py'))}) - {'backend', 'scripts', 'tests', 'deploy'}


class Uses(ast.NodeVisitor):
    """Imports do Hermes, por escopo, e as chamadas feitas com eles."""

    def __init__(self, roots, passed=()):
        self.roots, self.scopes, self.imports, self.uses = roots, [{}], [], []
        self.passed = {name: (module, None) for name, module in dict(passed).items()}

    def _function(self, node):
        self.scopes.append({})
        # Os imports do escopo valem para o corpo todo, inclusive funções internas.
        self.generic_visit(node)
        self.scopes.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_Lambda = _function

    def visit_Import(self, node):
        for item in node.names:
            if item.name.split('.')[0] in self.roots:
                self.imports.append((node.lineno, item.name, None))
                bound = item.asname or item.name.split('.')[0]
                self.scopes[-1][bound] = (item.name if item.asname else bound, None)

    def visit_ImportFrom(self, node):
        if not node.level and node.module and node.module.split('.')[0] in self.roots:
            for item in node.names:
                self.imports.append((node.lineno, node.module, item.name))
                self.scopes[-1][item.asname or item.name] = (node.module, item.name)

    def _target(self, node):
        path = []
        while isinstance(node, ast.Attribute):
            path.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            for scope in reversed(self.scopes):
                if node.id in scope:
                    return scope[node.id], tuple(reversed(path))
            path.reverse()
            if node.id == 'self' and len(path) > 1 and path[0] in self.passed:
                return self.passed[path[0]], tuple(path[1:])
            if path and node.id in self.passed:
                return self.passed[node.id], tuple(path)
        return None

    def visit_Call(self, node):
        found = self._target(node.func)
        if found:
            self.uses.append((node.lineno, *found, node))
        self.generic_visit(node)

    def visit_Attribute(self, node):
        found = self._target(node)
        if found:
            self.uses.append((node.lineno, *found, None))
        self.generic_visit(node)


def resolve(module, name, path=()):
    value = importlib.import_module(module)
    if name is not None:
        try:
            value = getattr(value, name)
        except AttributeError:
            value = importlib.import_module(f'{module}.{name}')
    for part in path:
        value = getattr(value, part)
    return value


def mismatch(function, call):
    """Diz por que a chamada não cabe na assinatura; None quando cabe ou não dá para saber."""
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return None
    try:
        signature = inspect.signature(function)
    except (TypeError, ValueError):
        return None
    try:
        signature.bind(*[None] * len(call.args), **{k.arg: None for k in call.keywords})
    except TypeError as error:
        return str(error)
    return None


def check(files, roots):
    problems, checked = [], set()

    def report(file, line, label, error):
        if (file, *label[:2]) not in FALLBACKS:
            problems.append(f'{file}:{line} {".".join(p for p in label if p)}: {error}')

    for path in files:
        file = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name
        visitor = Uses(roots, PASSED.get(file, ()))
        visitor.visit(ast.parse(path.read_text()))
        missing = set()
        for line, module, name in visitor.imports:
            checked.add((module, name))
            try:
                resolve(module, name)
            except Exception as error:  # noqa: BLE001 - qualquer falha de import quebra o painel
                missing.add((module, name))
                report(file, line, (module, name), f'{type(error).__name__}: {error}')
        for line, (module, name), attributes, call in visitor.uses:
            if (module, name) in missing:
                continue
            label = (module, name, *attributes)
            try:
                value = resolve(module, name, attributes)
            except (AttributeError, ImportError) as error:
                report(file, line, label, f'{type(error).__name__}: {error}')
                continue
            checked.add(label)
            error = mismatch(value, call) if call is not None and callable(value) else None
            if error:
                report(file, line, label, f'assinatura mudou: {error}')
    return sorted(set(problems)), checked


def check_outside_imports(source, home):
    problems = [f'arquivo ausente: {name}' for name in FILES if not (source / name).is_file()]
    gateway = '\n'.join(p.read_text(errors='replace') for p in (source / 'gateway').rglob('*.py'))
    # A rota registrada traz o método e a função que atende; a lista de capacidades só repete o texto.
    problems += [f'rota ausente no gateway: {method} {route}' for method, route in ROUTES
                 if not re.search(rf'''\(\s*["']{method}["'],\s*["']{re.escape(route)}["'],\s*self\.''', gateway)]
    try:
        importlib.import_module('hermes_state').SessionDB(Path(home) / 'state.db')
        with contextlib.closing(sqlite3.connect(Path(home) / 'state.db')) as db:
            for table, columns in RECEIPT.items():
                missing = columns - {row[1] for row in db.execute(f'PRAGMA table_info({table})')}
                if missing:
                    problems.append(f'recibo da execução: faltam {sorted(missing)} em {table}')
    except Exception as error:  # noqa: BLE001 - sem o banco, o painel não informa o modelo usado
        problems.append(f'recibo da execução: {type(error).__name__}: {error}')
    return problems


def changed_pins(source):
    """Arquivos do Hermes cuja impressão exata as telas de WhatsApp do Steve exigem."""
    from backend.whatsapp_native_contacts import CONTACT_GATE_PINS, CONTACT_GATE_PINS_108
    from backend.whatsapp_native_policy import PINS
    changed = [sorted(name for name, digest in pins.items() if name not in STEVE_EDITS and not (
        (source / name).is_file() and hashlib.sha256((source / name).read_bytes()).hexdigest() == digest))
        for pins in ({**PINS, **CONTACT_GATE_PINS}, CONTACT_GATE_PINS_108)]
    return min(changed, key=len)  # Uma das versões revisadas basta, mas inteira.


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--hermes', required=True, type=Path, help='pasta do código-fonte do Hermes')
    source = parser.parse_args().hermes.resolve()

    def refuse(*_args, **_kwargs):
        raise OSError('conexão recusada neste teste')

    socket.socket.connect = socket.create_connection = refuse
    with tempfile.TemporaryDirectory(prefix='doers-hermes-contrato-') as home:
        os.environ.update(HOME=home, HERMES_HOME=home, HERMES_DISABLE_LAZY_INSTALLS='1')
        sys.path[:0] = [str(source), str(ROOT)]
        files = sorted(p for pattern in SOURCES for p in ROOT.glob(pattern) if not p.name.startswith('test_'))
        problems, checked = check(files, hermes_names(source))
        problems += check_outside_imports(source, home)
        pins = changed_pins(source)
    if len(checked) < 40:
        problems.append(f'só {len(checked)} pontos encontrados: a leitura do código deixou de funcionar')
    print('\n'.join(problems))
    if pins:
        # Não é quebra acidental: essas telas recusam uma versão até alguém conferir as regras de acesso dela.
        print(f'{"::warning::" if os.environ.get("GITHUB_ACTIONS") else ""}HERMES_REVISAR_ANTES_DA_TROCA: política, grupos e '
              f'contatos do WhatsApp do Steve ficam indisponíveis até revisar {len(pins)} arquivos: {", ".join(pins)}')
    print(f'{"HERMES_CONTRATO_MUDOU" if problems else "HERMES_CONTRATO_OK"}: {len(checked)} pontos do código, {len(problems)} problemas')
    return 1 if problems else 0


if __name__ == '__main__':
    raise SystemExit(main())
