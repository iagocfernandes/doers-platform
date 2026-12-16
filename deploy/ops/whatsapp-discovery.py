#!/usr/bin/env python3
"""Levantamento SOMENTE LEITURA do WhatsApp do Steve (host) e do Gustavo (tenant).

Não altera, não reinicia e não envia nada. Imprime só nomes de chaves, flags
não secretas, contagens, nomes de grupos e caminhos de código. Nunca imprime
tokens, números de telefone, JIDs de pessoas nem conteúdo de conversas.

Uso no servidor, como root (para ler os arquivos do tenant):
    python3 whatsapp-discovery.py > /tmp/whatsapp-discovery.txt
"""
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess

STEVE_HOME = Path('/srv/doers/steve')
STEVE_SOURCE = Path('/srv/doers/steve-runtime/source')
TENANT = Path('/srv/doers/tenants/gustavo')
# Somente estas chaves têm o VALOR impresso; as demais aparecem só pelo nome.
PUBLIC_FLAGS = {'DOERS_WHATSAPP_ACCESS_MANAGED', 'WHATSAPP_MODE', 'WHATSAPP_ALLOW_ALL_USERS',
                'WHATSAPP_FORWARD_OWNER_MESSAGES', 'WHATSAPP_ENABLED', 'GATEWAY_ALLOW_ALL_USERS'}
ACCESS_WORDS = re.compile(r'\b(WHATSAPP_[A-Z_]+|GATEWAY_ALLOW[A-Z_]*|allow_from|group_allow_from|allowed_users|'
                          r'require_mention|mention_patterns|free_response_chats|platform_toolsets|'
                          r'unauthorized_dm_behavior|pairing|home_channel)\b')


def section(title):
    print(f'\n## {title}')


def run(argv):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return ''


def env_file(path):
    if not path.is_file():
        print(f'- {path}: ausente')
        return
    names = []
    for line in path.read_text(errors='replace').splitlines():
        match = re.match(r'\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)', line)
        if not match:
            continue
        key, value = match[1], match[2].strip().strip('"\'')
        if key in PUBLIC_FLAGS:
            print(f'- {path.name}: {key}={value}')
        elif 'WHATSAPP' in key or 'GATEWAY' in key:
            names.append(key)
    if names:
        print(f'- {path.name}: outras chaves WhatsApp/gateway (só nomes): {", ".join(sorted(set(names)))}')


def yaml_whatsapp(path):
    if not path.is_file():
        print(f'- {path}: ausente')
        return
    try:
        import yaml
    except ImportError:
        print(f'- {path}: PyYAML indisponível; linhas com chaves de acesso:')
        for line in path.read_text(errors='replace').splitlines():
            key = line.split(':', 1)[0].strip()
            if ACCESS_WORDS.search(key) or key in ('whatsapp', 'platforms'):
                print(f'    {key}')
        return
    data = yaml.safe_load(path.read_text()) or {}

    def walk(node, prefix=''):
        if isinstance(node, dict):
            for key, value in node.items():
                name = f'{prefix}.{key}' if prefix else str(key)
                if 'whatsapp' in name.lower() or ACCESS_WORDS.search(str(key)):
                    if isinstance(value, list):
                        wildcard = ' (contém "*")' if '*' in value else ''
                        print(f'- {name}: lista com {len(value)} item(ns){wildcard}')
                    elif isinstance(value, (bool, int)) or value is None:
                        print(f'- {name}: {value}')
                    elif isinstance(value, str) and str(key) in ('mode', 'dm_policy', 'group_policy', 'policy'):
                        print(f'- {name}: {value}')
                    elif not isinstance(value, dict):
                        print(f'- {name}: (valor omitido)')
                walk(value, name)
    walk(data)


def source_options(root):
    if not root.is_dir():
        print(f'- {root}: ausente')
        return
    print(f'- versão: {run(["git", "-C", str(root), "describe", "--tags", "--always"]).strip() or "desconhecida"}')
    found = {}
    for path in list(root.glob('gateway/**/*.py')) + list(root.glob('scripts/whatsapp-bridge/*.js')) + list(root.glob('hermes_cli/*.py')):
        try:
            text = path.read_text(errors='replace')
        except OSError:
            continue
        for word in set(ACCESS_WORDS.findall(text)):
            found.setdefault(word, set()).add(str(path.relative_to(root)))
    for word in sorted(found):
        print(f'- {word}: {", ".join(sorted(found[word])[:4])}')


def bridge(js_dir):
    bridge_js = js_dir / 'bridge.js'
    if bridge_js.is_file():
        text = bridge_js.read_text(errors='replace')
        print(f'- {bridge_js}: exige ticket Doers = {"doersTicket" in text}')


def main():
    section('Steve (host)')
    print(run(['systemctl', 'show', 'steve-gateway.service', '--property=ActiveState,MainPID,User']).strip())
    for candidate in (STEVE_HOME / '.env', Path('/srv/doers/platform/config/steve.env')):
        env_file(candidate)
    yaml_whatsapp(STEVE_HOME / 'config.yaml')
    bridge(STEVE_SOURCE / 'scripts/whatsapp-bridge')
    listeners = [line for line in run(['ss', '-ltnpH']).splitlines() if 'node' in line]
    print('- portas escutadas por node:', '; '.join(re.sub(r'\s+', ' ', line) for line in listeners) or 'nenhuma')

    section('Opções de acesso no código do Hermes (Steve)')
    source_options(STEVE_SOURCE)

    section('Gustavo (tenant)')
    print(run(['systemctl', 'show', 'doers-gustavo.service', '--property=ActiveState']).strip())
    env_file(TENANT / 'config/runtime.env')
    env_file(TENANT / 'home/.env')
    yaml_whatsapp(TENANT / 'home/config.yaml')
    database = TENANT / 'state/whatsapp-access.sqlite'
    if database.is_file():
        with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True) as db:
            for kind, count in db.execute('SELECT kind, COUNT(*) FROM wa_directory GROUP BY kind'):
                print(f'- diretório do overlay: {count} {kind}')
            groups = [name for (name,) in db.execute("SELECT name FROM wa_directory WHERE kind='group' ORDER BY name")]
            print('- grupos conhecidos pelo overlay:', ', '.join(groups) or 'nenhum')
            row = db.execute('SELECT revision, policy FROM wa_policy LIMIT 1').fetchone()
            if row:
                policy = json.loads(row[1])
                shape = {key: (len(value) if isinstance(value, (list, dict)) else type(value).__name__)
                         for key, value in policy.items()} if isinstance(policy, dict) else type(policy).__name__
                print(f'- política do overlay (revisão {row[0]}), formato: {json.dumps(shape, ensure_ascii=False)}')
    else:
        print(f'- {database}: ausente')
    print('\nFim. Nada foi alterado.')


if __name__ == '__main__':
    if os.geteuid() != 0:
        print('Aviso: sem root, os arquivos do tenant podem não ser legíveis.')
    main()
