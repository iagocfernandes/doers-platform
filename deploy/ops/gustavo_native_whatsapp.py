#!/usr/bin/env python3
"""Prepara o WhatsApp nativo do Hermes no tenant Gustavo (sem overlay Doers).

ATENÇÃO: rascunho de referência usado em 09/12/2026. NÃO use como está.
Gravar home/.env com o runtime antigo ativo derrubou a saúde do Gustavo (o
gateway relê o .env ao vivo) e o pré-check do systemd recusou a subida sem o
overlay. Ver docs/decisoes/decisoes-plataforma.md, item 13, e
docs/historico/tasks-codex/batch-04/tenant-native-whatsapp.md.

Sem --apply: só lê e imprime o diff com números mascarados. Nada é gravado.
Com --apply: faz backup 600 em private-updates/native-whatsapp-<ts>/ e grava
config/runtime.env, home/.env e home/config.yaml de forma atômica, preservando
dono e modo. NÃO reinicia nada: a ativação é feita depois pelo config_reload.py.

--groups any   -> qualquer participante dos grupos permitidos aciona com menção
                  (WHATSAPP_ALLOW_ALL_USERS continua true; quem filtra é a
                  política allowlist na bridge e no adapter).
--groups list  -> só as 3 pessoas acionam, inclusive nos grupos
                  (WHATSAPP_ALLOW_ALL_USERS=false).
"""
import argparse, copy, difflib, json, os, re, shutil, sqlite3, sys, tempfile, time
from pathlib import Path
import yaml

ROOT = Path('/srv/doers/tenants/gustavo')
RUNTIME_ENV = ROOT / 'config/runtime.env'
HOME_ENV = ROOT / 'home/.env'
CONFIG = ROOT / 'home/config.yaml'
DB = ROOT / 'state/whatsapp-access.sqlite'
PEOPLE = ('Iago Amorim', 'Gustavo', 'Diego')
GROUPS = ('Doers', 'Doers & Gustavo')
IMAGE_BRIDGE = '/opt/hermes/scripts/whatsapp-bridge/bridge.js'


def fail(msg):
    print('ERRO: ' + msg, file=sys.stderr)
    sys.exit(2)


def identities():
    db = sqlite3.connect(DB.as_uri() + '?mode=ro', uri=True)
    policy = json.loads(db.execute('SELECT policy FROM wa_policy').fetchone()[0])
    directory = {row[0]: row for row in db.execute('SELECT id, kind, jid, name FROM wa_directory')}
    numbers, labels = [], {}
    for name in PEOPLE:
        match = [p for p in policy['people'] if p['name'] == name and p['enabled']]
        if len(match) != 1:
            fail(f'pessoa {name!r} não encontrada uma única vez na política')
        jid = directory[match[0]['person_id']][2]
        m = re.fullmatch(r'(\d{10,15})@s\.whatsapp\.net', jid or '')
        if not m:
            fail(f'pessoa {name!r} sem JID de telefone')
        numbers.append(m[1])
        labels[m[1]] = f'<número de {name}>'
    groups = []
    for name in GROUPS:
        match = [g for g in policy['groups'] if directory.get(g['group_id'], (0, 0, 0, None))[3] == name and g['enabled']]
        if len(match) != 1:
            fail(f'grupo {name!r} não encontrado uma única vez na política')
        jid = directory[match[0]['group_id']][2]
        if not re.fullmatch(r'\d{10,25}@g\.us', jid or ''):
            fail(f'grupo {name!r} com JID inválido')
        groups.append(jid)
    if len(set(numbers)) != 3 or len(set(groups)) != 2:
        fail('identidades duplicadas')
    return numbers, groups, labels


def edit_env(text, changes, removals):
    out, seen = [], set()
    for line in text.splitlines():
        m = re.match(r'\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=', line)
        key = m[1] if m else None
        if key in removals:
            continue
        if key in changes:
            if key in seen:
                fail(f'chave duplicada {key}')
            seen.add(key)
            out.append(f'{key}={changes[key]}')
        else:
            out.append(line)
    for key, value in changes.items():
        if key not in seen:
            out.append(f'{key}={value}')
    return '\n'.join(out) + '\n'


def block_range(lines, header, indent):
    start = next((i for i, l in enumerate(lines) if l == header), None)
    if start is None:
        fail(f'bloco {header.strip()!r} não encontrado')
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) > indent):
        end += 1
    return start, end


def dump_block(key, value, indent):
    text = yaml.safe_dump({key: value}, default_flow_style=False, sort_keys=False, allow_unicode=True, width=1000)
    return [(' ' * indent) + l for l in text.rstrip('\n').splitlines()]


def edit_yaml(text, numbers, groups):
    original = yaml.safe_load(text)
    wa = copy.deepcopy(original['platforms']['whatsapp'])
    top = copy.deepcopy(original['whatsapp'])
    for section in (wa, wa['extra'], top):
        section['dm_policy'] = 'allowlist'
        section['group_policy'] = 'allowlist'
        section['require_mention'] = True
        section['allow_from'] = list(numbers)
        section['group_allow_from'] = list(groups)
    wa['extra']['bridge_script'] = IMAGE_BRIDGE
    expected = copy.deepcopy(original)
    expected['platforms']['whatsapp'] = wa
    expected['whatsapp'] = top

    lines = text.splitlines()
    s, e = block_range(lines, '  whatsapp:', 2)
    lines[s:e] = dump_block('whatsapp', wa, 2)
    s, e = block_range(lines, 'whatsapp:', 0)
    lines[s:e] = dump_block('whatsapp', top, 0)
    new = '\n'.join(lines) + '\n'
    if yaml.safe_load(new) != expected:
        fail('o YAML gerado não confere com o esperado; nada gravado')
    return new


def mask(text, labels):
    for number, label in labels.items():
        text = text.replace(number, label)
    return re.sub(r'(session_path:).*', r'\1 <omitido>', text)


def atomic_write(path, text):
    info = path.stat()
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name + '.')
    try:
        with os.fdopen(fd, 'w') as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chown(tmp, info.st_uid, info.st_gid)
        os.chmod(tmp, info.st_mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--groups', choices=('any', 'list'), required=True)
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    if os.geteuid() != 0:
        fail('rode como root')
    numbers, groups, labels = identities()
    allow_all = 'true' if args.groups == 'any' else 'false'
    env_changes = {
        'WHATSAPP_DM_POLICY': 'allowlist',
        'WHATSAPP_GROUP_POLICY': 'allowlist',
        'WHATSAPP_ALLOW_ALL_USERS': allow_all,
        'WHATSAPP_ALLOWED_USERS': ','.join(numbers),
        'WHATSAPP_REQUIRE_MENTION': 'true',
        'DOERS_WHATSAPP_ACCESS_MANAGED': '0',
    }
    plan = []
    for path in (RUNTIME_ENV, HOME_ENV):
        old = path.read_text()
        plan.append((path, old, edit_env(old, env_changes, set())))
    old = CONFIG.read_text()
    plan.append((CONFIG, old, edit_yaml(old, numbers, groups)))

    for path, old, new in plan:
        diff = difflib.unified_diff(old.splitlines(), new.splitlines(), str(path), str(path) + ' (novo)', lineterm='')
        for line in diff:
            if path.suffix == '.env' or path.name.endswith('.env'):
                m = re.match(r'([ +-])\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)', line)
                if m and not m[2].startswith(('WHATSAPP_', 'DOERS_WHATSAPP_')):
                    line = f'{m[1]}{m[2]}=<omitido>'
            print(mask(line, labels))
        print()
    if not args.apply:
        print('Simulação: nada foi gravado.')
        return
    backup = ROOT / 'private-updates' / time.strftime('native-whatsapp-%Y%m%dT%H%M%SZ', time.gmtime())
    backup.mkdir(mode=0o700)
    for path, old, _ in plan:
        target = backup / (path.parent.name + '__' + path.name)
        shutil.copy2(path, target)
        os.chmod(target, 0o600)
    for path, _, new in plan:
        atomic_write(path, new)
    print(f'Gravado. Backup em {backup}')


if __name__ == '__main__':
    main()
