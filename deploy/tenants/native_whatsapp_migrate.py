#!/usr/bin/env python3
"""Planeje a migração do overlay para o WhatsApp nativo ou encene os arquivos privados."""
import argparse
from contextlib import closing, contextmanager
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import sys
import tempfile
from uuid import UUID

sys.dont_write_bytecode = True
if __package__:
    from .tenant_profile import load_profile
    from .verify_native_whatsapp import (
        CONFIG_FILES, IMAGE_BRIDGE, parse_yaml, read_policy_env, validate_native,
    )
else:
    from tenant_profile import load_profile
    from verify_native_whatsapp import (
        CONFIG_FILES, IMAGE_BRIDGE, parse_yaml, read_policy_env, validate_native,
    )


class MigrationError(ValueError):
    pass


PHONE_JID = re.compile(r'([1-9][0-9]{9,14})@s\.whatsapp\.net')
GROUP_JID = re.compile(r'[0-9]{4,40}(?:-[0-9]{4,40})?@g\.us')
ENV_LINE = re.compile(r'\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=')
STAGE_NAME = re.compile(r'native-whatsapp-[A-Za-z0-9][A-Za-z0-9-]{0,63}')
POLICY_KEYS = ('dm_policy', 'group_policy', 'require_mention', 'allow_from', 'group_allow_from',
               'allow_all_users')
YAML_ALIASES = {
    'allowFrom': 'allow_from', 'allowed_users': 'allow_from',
    'groupAllowFrom': 'group_allow_from', 'group_allowed_users': 'group_allow_from',
}
ENV_ALIASES = {
    'WHATSAPP_ALLOW_FROM': 'WHATSAPP_ALLOWED_USERS',
    'WHATSAPP_GROUP_ALLOW_FROM': 'WHATSAPP_GROUP_ALLOWED_USERS',
}
PRESERVED_ENV = ('WHATSAPP_MODE', 'WHATSAPP_FORWARD_OWNER_MESSAGES', 'GATEWAY_ALLOW_ALL_USERS')
LOSSES = (
    'Permissões por pessoa.',
    'Permissão de envio por grupo (can_send).',
    'public_chat e rotinas de DM.',
    'Rota privada com ClickUp e cron do dono.',
)


def regular_file(path):
    if any(parent.is_symlink() for parent in path.parents):
        raise MigrationError('caminho_privado_invalido')
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise MigrationError('arquivo_privado_invalido')
    return info


def read_file(path):
    regular_file(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise MigrationError('arquivo_privado_invalido')
        return stream.read()


def read_config(root):
    return {name: read_file(root / name) for name in CONFIG_FILES}


@contextmanager
def readonly_overlay(path):
    before = regular_file(path)
    with path.open('rb') as stream:
        header = stream.read(20)
    sidecars = [path.with_name(path.name + suffix) for suffix in ('-wal', '-shm')]
    existing = [p for p in sidecars if p.exists() or p.is_symlink()]
    for sidecar in existing:
        regular_file(sidecar)
    if len(existing) == 1:
        raise MigrationError('wal_overlay_incompleto')
    # SQLite can create -wal/-shm even in mode=ro. With a checkpointed WAL
    # database and no sidecars, use the immutable view and verify it stayed
    # checkpointed. An active WAL always uses regular read-only transactions.
    checkpointed = header[18:20] == b'\x02\x02' and not existing
    uri = path.as_uri() + '?mode=ro' + ('&immutable=1' if checkpointed else '')
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db:
        db.execute('BEGIN')
        yield db
    if checkpointed:
        after = regular_file(path)
        attrs = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
        if any(getattr(before, key) != getattr(after, key) for key in attrs) or any(
                p.exists() or p.is_symlink() for p in sidecars):
            raise MigrationError('wal_overlay_mudou_durante_leitura')


def identities(root, people, groups):
    if not people or not groups or len(set(people)) != len(people) or len(set(groups)) != len(groups):
        raise MigrationError('selecao_vazia_ou_duplicada')
    path = root / 'state/whatsapp-access.sqlite'
    with readonly_overlay(path) as db:
        # One isolated binding and the Hermes default profile managed by this broker.
        rows = db.execute('SELECT scope, policy FROM wa_policy LIMIT 2').fetchall()
        if len(rows) != 1:
            raise MigrationError('escopo_overlay_ambiguo')
        scope, raw = rows[0]
        org, agent, profile = scope.split(':')
        if profile != 'default' or str(UUID(org)) != org or str(UUID(agent)) != agent:
            raise MigrationError('escopo_overlay_invalido')
        policy = json.loads(raw)
        if policy.get('enabled') is not True:
            raise MigrationError('politica_overlay_inativa')
        directory = {row[0]: row[1:] for row in db.execute(
            'SELECT id, kind, jid, name FROM wa_directory WHERE scope = ?', (scope,)
        )}

    numbers = []
    for name in people:
        matches = [grant for grant in policy['people']
                   if grant.get('enabled') is True and grant.get('name') == name]
        if len(matches) != 1:
            raise MigrationError('pessoa_ausente_ou_ambigua')
        kind, jid, _ = directory.get(matches[0]['person_id'], (None, None, None))
        match = PHONE_JID.fullmatch(jid or '')
        if kind != 'person' or match is None:
            raise MigrationError('pessoa_sem_jid_de_telefone')
        numbers.append(match[1])

    group_jids = []
    for name in groups:
        matches = [directory.get(grant['group_id'], (None, None, None))
                   for grant in policy['groups'] if grant.get('enabled') is True]
        matches = [jid for kind, jid, label in matches if kind == 'group' and label == name]
        if len(matches) != 1:
            raise MigrationError('grupo_ausente_ou_ambiguo')
        if not GROUP_JID.fullmatch(matches[0] or ''):
            raise MigrationError('grupo_sem_jid_valido')
        group_jids.append(matches[0])

    if len(set(numbers)) != len(numbers) or len(set(group_jids)) != len(group_jids):
        raise MigrationError('identidades_duplicadas')
    return numbers, group_jids


def env_lines(raw):
    # Preserve full lines for unrelated keys. Reject multiline values, whose
    # continuation could otherwise be mistaken for another assignment.
    lines = []
    for line in raw.splitlines(keepends=True):
        match = ENV_LINE.match(line)
        key = match[1] if match else None
        value = line[match.end():].lstrip() if match else ''
        if value.startswith(("'", '"')):
            quote = value[0]
            if not re.match(rf"^{quote}(?:\\.|[^{quote}\\])*{quote}", value.rstrip('\r\n')):
                raise MigrationError('valor_env_multilinha')
        lines.append((key, line))
    return lines


def edit_env(raw, changes):
    lines = env_lines(raw)
    for key in ('HERMES_PROFILE', 'HERMES_HOME'):
        selected = [line.partition('=')[2].strip().strip('"\'') for name, line in lines if name == key]
        if selected and selected != [{'HERMES_PROFILE': 'default', 'HERMES_HOME': '/tenant/home'}[key]]:
            raise MigrationError('perfil_hermes_incompativel')
    kept = ''.join(line for key, line in lines if key not in changes)
    if kept and not kept.endswith('\n'):
        kept += '\n'
    return kept + ''.join(f'{key}={value}\n' for key, value in changes.items())


def edit_yaml(config, numbers, groups, *, allow_all):
    settings = dict(dm_policy='allowlist', group_policy='allowlist', require_mention=True,
                    allow_from=list(numbers), group_allow_from=list(groups))

    def update(section):
        updated = dict(section, **settings)
        if 'bridge_script' in updated:
            updated['bridge_script'] = IMAGE_BRIDGE
        if 'allow_all_users' in updated:
            updated['allow_all_users'] = allow_all
        for alias, key in YAML_ALIASES.items():
            if alias in updated:
                updated[alias] = settings[key]
        # mention_patterns stay as configured: the owner keeps name triggers.
        if 'free_response_chats' in updated:
            updated['free_response_chats'] = []
        return updated

    # Copy only the policy mappings, so YAML aliases cannot mutate other keys.
    platforms = dict(config['platforms'])
    channel = platforms['whatsapp']
    extra = update(channel.get('extra', {}))
    extra['bridge_script'] = IMAGE_BRIDGE
    platforms['whatsapp'] = dict(update(channel), extra=extra)
    expected = dict(config, platforms=platforms, whatsapp=update(config.get('whatsapp', {})))

    import yaml
    rendered = yaml.safe_dump(expected, sort_keys=False, allow_unicode=True)
    if parse_yaml(rendered) != expected:
        raise MigrationError('yaml_gerado_divergente')
    return rendered


def prepare(original, numbers, groups, group_mode):
    runtime, home, yaml_config = (original[name].decode('utf-8') for name in CONFIG_FILES)
    old_runtime, old_home = (read_policy_env(raw) for raw in (runtime, home))
    if (old_runtime.get('DOERS_WHATSAPP_ACCESS_MANAGED') != '1' or
            old_home.get('DOERS_WHATSAPP_ACCESS_MANAGED', '1') != '1'):
        raise MigrationError('overlay_nao_gerenciado')
    changes = {
        'DOERS_WHATSAPP_ACCESS_MANAGED': '0',
        'DOERS_WHATSAPP_NATIVE_PRIVATE': '0',
        'WHATSAPP_DM_POLICY': 'allowlist',
        'WHATSAPP_GROUP_POLICY': 'allowlist',
        'WHATSAPP_ALLOWED_USERS': ','.join(numbers),
        'WHATSAPP_GROUP_ALLOWED_USERS': ','.join(groups),
        'WHATSAPP_REQUIRE_MENTION': 'true',
        'WHATSAPP_ALLOW_ALL_USERS': 'true' if group_mode == 'any' else 'false',
        'WHATSAPP_FREE_RESPONSE_CHATS': '',
    }
    for alias, key in ENV_ALIASES.items():
        if alias in old_runtime or alias in old_home or any(
                name == alias for raw in (runtime, home) for name, _ in env_lines(raw)):
            changes[alias] = changes[key]
    for key in PRESERVED_ENV:
        if old_runtime.get(key) != old_home.get(key):
            raise MigrationError('ambientes_whatsapp_divergentes')

    old_config = parse_yaml(yaml_config)
    edited = (edit_env(runtime, changes), edit_env(home, changes),
              edit_yaml(old_config, numbers, groups, allow_all=group_mode == 'any'))
    validate_native(read_policy_env(edited[0]), read_policy_env(edited[1]), parse_yaml(edited[2]))
    return {name: raw.encode('utf-8') for name, raw in zip(CONFIG_FILES, edited)}


def safe_label(name):
    # User-entered names can themselves contain contact identifiers.
    return ''.join(char for char in name if char.isprintable() and not char.isdigit()
                   and char not in '+()').strip()


def policy_view(name, raw, people, groups, *, proposed):
    # Project a fixed list of public policy settings. Never diff raw files, even
    # as context: unrelated YAML and env values can contain credentials.
    labels = {
        'allow_from': [f'<número de {safe_label(person)}>' for person in people],
        'group_allow_from': [f'<grupo {safe_label(group)}>' for group in groups],
    }

    def values(section, keys):
        view = {}
        for key, setting in keys.items():
            if key not in section:
                continue
            value = section[key]
            if setting in labels:
                value = labels[setting] if proposed else (
                    ['*'] if value in ('*', ['*']) else '<lista privada>')
            elif setting == 'bridge_script':
                value = IMAGE_BRIDGE if value == IMAGE_BRIDGE else '<caminho privado>'
            elif setting in ('free_response_chats', 'mention_patterns'):
                value = [] if value == [] else '<valor privado>'
            elif not (type(value) is bool or isinstance(value, str) and value in {
                    '', '0', '1', 'true', 'false', 'open', 'allowlist', 'disabled', 'pairing'}):
                value = '<valor privado>'
            view[key] = value
        return view

    if name.endswith('.env'):
        env = read_policy_env(raw.decode('utf-8'))
        keys = {key: key for key in (
            'DOERS_WHATSAPP_ACCESS_MANAGED', 'DOERS_WHATSAPP_NATIVE_PRIVATE', 'WHATSAPP_DM_POLICY',
            'WHATSAPP_GROUP_POLICY', 'WHATSAPP_REQUIRE_MENTION', 'WHATSAPP_ALLOW_ALL_USERS',
            'WHATSAPP_FREE_RESPONSE_CHATS',
        )}
        keys.update(WHATSAPP_ALLOWED_USERS='allow_from', WHATSAPP_GROUP_ALLOWED_USERS='group_allow_from')
        return [f'{key}={value}' for key, value in values(env, keys).items()]

    config = parse_yaml(raw.decode('utf-8'))
    channel = config['platforms']['whatsapp']
    keys = {key: key for key in (*POLICY_KEYS, 'bridge_script', 'free_response_chats', 'mention_patterns')}
    return [f'{label}.{key} = {value}' for label, section in (
        ('platforms.whatsapp', channel), ('platforms.whatsapp.extra', channel.get('extra', {})),
        ('whatsapp', config.get('whatsapp', {})),
    ) for key, value in values(section, keys).items()]


def print_plan(slug, people, groups, group_mode, original, prepared):
    print(f'Tenant {slug} · perfil Hermes default')
    print('DM restrita às pessoas selecionadas. Grupos selecionados com menção obrigatória.')
    print('Participantes autorizados nos grupos: ' + ('todos' if group_mode == 'any' else 'lista de DM'))
    print('Recursos do overlay que deixam de valer')
    for loss in LOSSES:
        print(f'- {loss}')
    for name in CONFIG_FILES:
        before = policy_view(name, original[name], people, groups, proposed=False)
        after = policy_view(name, prepared[name], people, groups, proposed=True)
        for line in difflib.unified_diff(before, after, f'{name} (atual)', f'{name} (proposto)', lineterm=''):
            print(line)


def file_hashes(files):
    return {key: hashlib.sha256(raw).hexdigest() for key, raw in files.items()}


def private_dir(path, *, create=False, exact=True):
    if create:
        path.mkdir(mode=0o700, exist_ok=not exact)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or (stat.S_IMODE(info.st_mode) != 0o700 if exact else info.st_mode & 0o022)):
        raise MigrationError('diretorio_privado_invalido')


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_private(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def stage_files(root, tenant, original, prepared):
    parent = root / 'private-updates'
    private_dir(parent, create=True, exact=False)
    folder = parent / ('native-whatsapp-' + secrets.token_hex(8))
    staged = folder / 'staged'
    for directory in (folder, staged, staged / 'config', staged / 'home'):
        private_dir(directory, create=True)
    for name, raw in prepared.items():
        write_private(staged / name, raw)
    manifest = dict(tenant=tenant, original=file_hashes(original), staged=file_hashes(prepared))
    # The manifest is written last, so partial stages are never accepted.
    write_private(staged / 'manifest.json', (json.dumps(manifest, sort_keys=True) + '\n').encode())
    for directory in (staged / 'config', staged / 'home', staged, folder, parent):
        sync_dir(directory)
    return folder.relative_to(root)


def load_stage(root, tenant, relative):
    if (relative.parts[:1] != ('private-updates',) or len(relative.parts) != 2
            or not STAGE_NAME.fullmatch(relative.name)):
        raise MigrationError('caminho_staged_invalido')
    folder = root / relative
    staged = folder / 'staged'
    private_dir(folder.parent, exact=False)
    for directory in (folder, staged, staged / 'config', staged / 'home'):
        private_dir(directory)
    for name in (*CONFIG_FILES, 'manifest.json'):
        info = regular_file(staged / name)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1:
            raise MigrationError('arquivo_staged_invalido')
    manifest = json.loads(read_file(staged / 'manifest.json'))
    files = read_config(staged)
    if manifest.get('tenant') != tenant or manifest.get('staged') != file_hashes(files):
        raise MigrationError('staged_divergente')
    return staged, manifest, files


def replace_file(path, raw, *, uid, gid, mode):
    regular_file(path)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            info = os.fstat(stream.fileno())
            if (info.st_uid, info.st_gid) != (uid, gid):
                os.fchown(stream.fileno(), uid, gid)
            os.fchmod(stream.fileno(), mode)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        sync_dir(path.parent)
    finally:
        Path(temporary).unlink(missing_ok=True)


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, 'Migração recusada: argumentos inválidos.\n')


def require_root():
    if os.geteuid() != 0:
        raise MigrationError('encenamento_exige_root')


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--person', action='append', required=True, help='Nome na política. Repita para cada pessoa.')
    parser.add_argument('--group', action='append', required=True, help='Nome no diretório. Repita para cada grupo.')
    parser.add_argument('--groups', choices=('any', 'list'), required=True)
    parser.add_argument('--stage', action='store_true', help='Grava somente os arquivos encenados.')
    args = parser.parse_args(argv)
    try:
        profile = load_profile(args.tenant)
    except ValueError:
        parser.exit(2, 'Migração recusada: tenant desconhecido ou catálogo inválido.\n')
    try:
        if args.stage:
            require_root()
        numbers, groups = identities(profile.root, args.person, args.group)
        original = read_config(profile.root)
        prepared = prepare(original, numbers, groups, args.groups)
        print_plan(profile.slug, args.person, args.group, args.groups, original, prepared)
        if args.stage:
            folder = stage_files(profile.root, profile.slug, original, prepared)
            print(f'Arquivos encenados em {folder}')
        else:
            print('Simulação concluída. Arquivos gravados: 0.')
    except MigrationError as exc:
        parser.exit(1, f'Migração recusada: {exc}.\n')
    except Exception as exc:
        # Parser, database and filesystem errors can include private input.
        parser.exit(1, f'Migração recusada: configuração ou estado inválido ({type(exc).__name__}).\n')


if __name__ == '__main__':
    main()
