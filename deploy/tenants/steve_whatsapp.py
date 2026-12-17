"""Prepare Steve's native WhatsApp policy before the first Doers container start."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys

if __package__:
    from . import native_whatsapp_migrate as migration, verify_native_whatsapp as verifier
    from .tenant_profile import load_profile
else:
    import native_whatsapp_migrate as migration
    import verify_native_whatsapp as verifier
    from tenant_profile import load_profile


STEVE_HOME = Path('/srv/doers/steve')
SESSION = '/tenant/home/whatsapp/session'
API_KEYS = ('API_SERVER_KEY', 'API_SERVER_PORT', 'API_SERVER_HOST')


def prepare(original, policy):
    if not isinstance(policy, dict) or set(policy) != {'people', 'groups'}:
        raise ValueError('invalid policy')
    people, groups = policy['people'], policy['groups']
    if not isinstance(people, list) or not people or not isinstance(groups, list):
        raise ValueError('invalid lists')
    # Validate individual entries before serializing them as environment assignments.
    for entries, pattern in ((people, verifier.PHONE), (groups, verifier.GROUP)):
        if any(not isinstance(value, str) or not pattern.fullmatch(value) for value in entries):
            raise ValueError('invalid identity')

    runtime, home, raw_yaml = (original[name].decode() for name in verifier.CONFIG_FILES)
    api = verifier._read_selected_env(runtime, API_KEYS)
    if not all(api.get(key) for key in API_KEYS):
        raise ValueError('incomplete tenant API settings')
    previous = verifier.read_policy_env(home)
    settings = {
        'DOERS_WHATSAPP_ACCESS_MANAGED': '0',
        'DOERS_WHATSAPP_NATIVE_PRIVATE': '0',
        'WHATSAPP_ENABLED': 'true',
        'WHATSAPP_MODE': previous.get('WHATSAPP_MODE', 'bot'),
        'WHATSAPP_FORWARD_OWNER_MESSAGES': previous.get('WHATSAPP_FORWARD_OWNER_MESSAGES', 'true'),
        'WHATSAPP_DM_POLICY': 'allowlist',
        'WHATSAPP_GROUP_POLICY': 'allowlist',
        'WHATSAPP_ALLOWED_USERS': ','.join(people),
        'WHATSAPP_GROUP_ALLOWED_USERS': ','.join(groups),
        'WHATSAPP_REQUIRE_MENTION': 'true',
        'WHATSAPP_ALLOW_ALL_USERS': 'false',
        'WHATSAPP_FREE_RESPONSE_CHATS': '',
    }
    if previous.get('GATEWAY_ALLOW_ALL_USERS', '').lower() in verifier.TRUE_VALUES:
        raise ValueError('global allow-all conflicts with native policy')
    for alias, canonical in migration.ENV_ALIASES.items():
        if alias in previous:
            settings[alias] = settings[canonical]
    if 'GATEWAY_ALLOW_ALL_USERS' in previous:
        settings['GATEWAY_ALLOW_ALL_USERS'] = previous['GATEWAY_ALLOW_ALL_USERS']
    runtime = migration.edit_env(runtime, settings)
    if verifier._read_selected_env(home, ('HERMES_HOME',)).get('HERMES_HOME') == str(STEVE_HOME):
        home = ''.join(line for key, line in migration.env_lines(home) if key != 'HERMES_HOME')
        api['HERMES_HOME'] = '/tenant/home'
    home = migration.edit_env(home.replace('/srv/doers/steve/', '/tenant/home/'), {**api, **settings})
    config = verifier.parse_yaml(raw_yaml.replace('/srv/doers/steve/', '/tenant/home/'))
    channel = config['platforms']['whatsapp']
    channel.update(enabled=True, session_path=SESSION)
    channel.setdefault('extra', {})['session_path'] = SESSION
    if 'session_path' in config.get('whatsapp', {}):
        config['whatsapp']['session_path'] = SESSION
    yaml = migration.edit_yaml(config, people, groups, allow_all=False)
    parsed = verifier.parse_yaml(yaml)
    verifier.validate_native(verifier.read_policy_env(runtime), verifier.read_policy_env(home), parsed)
    verifier.validate_native_mcp(parsed, runtime, config)
    return dict(zip(verifier.CONFIG_FILES, (runtime.encode(), home.encode(), yaml.encode())))


def stage(profile, policy_path, source):
    info = migration.regular_file(policy_path)
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600:
        raise ValueError('invalid policy permissions')
    policy = json.loads(migration.read_file(policy_path))
    original = {
        'config/runtime.env': migration.read_file(profile.root / 'config/runtime.env'),
        'home/.env': migration.read_file(source / '.env'),
        'home/config.yaml': migration.read_file(source / 'config.yaml'),
    }
    prepared = prepare(original, policy)
    relative = migration.stage_files(profile.root, profile.slug, original, prepared)
    verifier.verify(None, profile, config_root=profile.root / relative / 'staged')
    return relative


def install(profile, relative):
    staged, manifest, files = migration.load_stage(profile.root, profile.slug, relative)
    # The home was copied after draining the host. Reject drift and allow resuming
    # a stopped installation if an atomic replacement was interrupted.
    for name, digest in migration.file_hashes(migration.read_config(profile.root)).items():
        if digest not in (manifest['original'][name], manifest['staged'][name]):
            raise ValueError('configuration changed since preflight')
    verifier.verify(None, profile, config_root=staged)
    for name, raw in files.items():
        migration.replace_file(profile.root / name, raw, uid=profile.uid, gid=profile.gid, mode=0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--policy', type=Path, help='Private approved phone and group lists')
    mode.add_argument('--install', type=Path, help='Relative stage path after copying the stopped home')
    args = parser.parse_args()
    try:
        migration.require_root()
        profile = load_profile('doers')
        if args.policy:
            print(stage(profile, args.policy, STEVE_HOME))
        else:
            install(profile, args.install)
    except Exception as error:
        # Errors can include private paths, YAML values or Docker output.
        sys.exit(f'Migração do Steve interrompida ({type(error).__name__}). Mantenha o tenant parado.')


if __name__ == '__main__':
    main()
