"""Private Office roster and native profile customization.

All IDs originate in server bindings or this registry. Secrets never enter the public
schema or SQLite. Profile tool selection applies to the api_server platform only;
named profiles still share their OS account and Hermes root provider fallback.
"""
import contextlib
import copy
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import threading
import time
from uuid import UUID, uuid4

from backend.operations import BrokerError
from backend.agent_behavior import (default_soul, install_agent_behavior, runtime_soul,
                                    persona_soul, has_behavior, behavior_context_limit)

PROFILE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
SERVER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\Z')
ENV_REF = re.compile(r'\$\{([A-Za-z_][A-Za-z0-9_]*)\}')
FIELDS = {'name', 'role', 'department', 'soul', 'appearance', 'visible', 'integrations'}
EXISTING_EDITABLE_FIELDS = ('name', 'role', 'department', 'soul', 'appearance')
SHIRTS = ('#4e8d88', '#a080a8', '#c08b57', '#6e8cac', '#859867', '#b77d77', '#7b85a9', '#ae9a62', '#67968b', '#9d86a0')
SKINS = ('#d5a17d', '#c08b69', '#e0b899', '#a77658', '#bd8d72')
HAIRS = ('#403b34', '#5d4838', '#342e2a', '#79604b', '#453b34')
APPEARANCE_COLORS = ('skin', 'hair', 'shirt', 'pants', 'shoe_color')
AVATAR_STYLE_FIELDS = ('gender', 'makeup', 'jewelry')
AVATAR_WARDROBE_OPTIONS = {
    'sleeves': ('original', 'short', 'long', 'rolled', 'sleeveless'),
    'arm_accessory': ('none', 'watch', 'bracelet', 'tattoo'),
    'bottom': ('original', 'jeans', 'chinos', 'shorts', 'cargo', 'leggings'),
    'footwear': ('original', 'sneakers', 'high_tops', 'loafers', 'boots'),
}
AVATAR_WARDROBE_FIELDS = (*AVATAR_WARDROBE_OPTIONS, 'shoe_color')
AVATAR_WARDROBE_OUTFITS = ('streetwear', 'sport', 'denim', 'linen', 'turtleneck', 'blouse', 'knit')
APPEARANCE_OPTIONS = {
    'outfit': ('casual', 'suit', 'hoodie', 'polo', 'jacket', 'vest', 'overalls',
               'dress', 'blazer', 'cardigan', 'skirt', 'scrubs', *AVATAR_WARDROBE_OUTFITS),
    'hairstyle': ('short', 'long', 'bald', 'curly', 'bob', 'ponytail', 'mohawk', 'bun', 'braids', 'waves'),
    'accessory': ('none', 'glasses', 'sunglasses', 'headphones'),
    'headwear': ('none', 'cap', 'beanie'),
    'beard': ('none', 'stubble', 'short', 'full'),
    'gender': ('classic', 'feminine', 'masculine', 'neutral'),
    'makeup': ('none', 'blush', 'lipstick', 'eyeliner'),
    'jewelry': ('none', 'studs', 'hoops', 'necklace'),
    **AVATAR_WARDROBE_OPTIONS,
}


def default_appearance(index):
    return dict(skin=SKINS[index % 5], hair=HAIRS[index % 5], shirt=SHIRTS[index % 10],
                pants='#4e5757' if index % 3 == 0 else '#565959', hairstyle='long' if index in (1, 4, 9) else 'short',
                accessory='glasses' if index == 0 else 'none', outfit='casual', headwear='none', beard='none')


DEFAULT_APPEARANCE = default_appearance(0)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def checked_id(value):
    if not isinstance(value, str) or not PROFILE.fullmatch(value):
        raise BrokerError('not_found', 404)
    return value


def text(value, maximum, empty=False, multiline=False):
    if (not isinstance(value, str) or len(value) > maximum or (not empty and not value.strip()) or
            any(ord(c) < 32 and not (multiline and c in '\n\r\t') for c in value)):
        raise BrokerError('invalid_change', 400)
    return value if multiline else value.strip()


def appearance(value, *, previous=None):
    """Validate appearance without materializing optional defaults in storage."""
    if not isinstance(value, dict) or set(value) - (set(APPEARANCE_COLORS) | APPEARANCE_OPTIONS.keys()):
        raise BrokerError('invalid_change', 400)
    result = dict(DEFAULT_APPEARANCE, **value)
    # Older clients omit these optional attributes. Preserve their saved values.
    if previous is not None:
        for key in (*AVATAR_STYLE_FIELDS, *AVATAR_WARDROBE_FIELDS):
            if key in previous:
                result.setdefault(key, previous[key])
    for key in APPEARANCE_COLORS:
        if key in result:
            if not isinstance(result[key], str) or not re.fullmatch(r'#[a-fA-F0-9]{6}', result[key]):
                raise BrokerError('invalid_change', 400)
            result[key] = result[key].lower()
    for key, choices in APPEARANCE_OPTIONS.items():
        if key in result and result[key] not in choices:
            raise BrokerError('invalid_change', 400)
    return result


def references(values):
    if not isinstance(values, list) or len(values) > 24:
        raise BrokerError('invalid_change', 400)
    result, names = [], set()
    for entry in values:
        if (not isinstance(entry, dict) or set(entry) != {'source_profile_id', 'server_name'} or
                not isinstance(entry.get('server_name'), str) or not SERVER.fullmatch(entry['server_name'])):
            raise BrokerError('invalid_change', 400)
        source = checked_id(entry.get('source_profile_id'))
        # Same target server name cannot silently replace another selected connection.
        if entry['server_name'] in names:
            raise BrokerError('invalid_change', 400)
        names.add(entry['server_name'])
        result.append(dict(source_profile_id=source, server_name=entry['server_name']))
    return sorted(result, key=lambda r: (r['server_name'], r['source_profile_id']))


def read_private(path, maximum=128 * 1024, *, encoding='utf-8-sig', missing=''):
    """Read a bounded regular file; never follow the leaf symlink."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > maximum:
                raise ValueError('Invalid native file')
            raw = stream.read(maximum + 1)
        if len(raw) > maximum:
            raise ValueError('Invalid native file')
        return raw.decode(encoding)
    except FileNotFoundError:
        return missing


class NativeAgentProfiles:
    """Runs only inside the bound, correctly configured control broker process."""
    def __init__(self, home, port=8642, *, existing_homes=None):
        self.home = Path(home).absolute()
        self.port = port
        self.existing_homes = None
        if existing_homes is not None:
            if not isinstance(existing_homes, dict) or not 1 <= len(existing_homes) <= 32:
                raise ValueError('Invalid existing profile homes')
            paths = {}
            for profile_id, value in existing_homes.items():
                path = Path(value)
                if not isinstance(profile_id, str) or not PROFILE.fullmatch(profile_id) or not path.is_absolute() or '..' in path.parts:
                    raise ValueError('Invalid existing profile home')
                paths[profile_id] = path
            if paths.get('default') != self.home or len(set(paths.values())) != len(paths):
                raise ValueError('Invalid existing profile roots')
            self.existing_homes = paths

    def path(self, profile_id):
        checked_id(profile_id)
        if self.existing_homes is not None:
            path = self.existing_homes.get(profile_id)
            if path is None:
                raise BrokerError('not_found', 404)
            if (not path.is_dir() or path.resolve() != path or
                    any((path / leaf).is_symlink() for leaf in ('config.yaml', 'SOUL.md', 'profile.yaml'))):
                raise BrokerError('profile_unavailable', 503)
            return path
        path = self.home if profile_id == 'default' else self.home / 'profiles' / profile_id
        for parent in (self.home, self.home / 'profiles', path):
            if parent.is_symlink():
                raise BrokerError('profile_unavailable', 503)
        if path.exists() and (not path.is_dir() or path.resolve() != path):
            raise BrokerError('profile_unavailable', 503)
        for leaf in ('config.yaml', 'SOUL.md', 'AGENTS.md', '.env', 'profile.yaml'):
            if (path / leaf).is_symlink():
                raise BrokerError('profile_unavailable', 503)
        return path

    @contextlib.contextmanager
    def scope(self, profile_id):
        from hermes_constants import get_process_hermes_home, set_hermes_home_override, reset_hermes_home_override
        from agent.secret_scope import (build_profile_secret_scope, set_secret_scope, reset_secret_scope,
                                        set_multiplex_context, reset_multiplex_context)
        if Path(get_process_hermes_home()).resolve() != self.home:
            raise BrokerError('profile_unavailable', 503)
        path = self.path(profile_id)
        if (path / '.env').is_symlink():
            raise BrokerError('profile_unavailable', 503)
        token = set_hermes_home_override(path)
        multiplex = set_multiplex_context(True)
        secret_scope = None
        try:
            secret_scope = set_secret_scope(build_profile_secret_scope(path), profile_home=str(path))
            yield
        finally:
            if secret_scope is not None:
                reset_secret_scope(secret_scope)
            reset_multiplex_context(multiplex)
            reset_hermes_home_override(token)

    def config(self, profile_id):
        from hermes_cli.config import read_raw_config_readonly
        with self.scope(profile_id):
            result = read_raw_config_readonly()
        if not isinstance(result, dict):
            raise BrokerError('profile_unavailable', 503)
        return result

    def observe(self, profile_id):
        path = self.path(profile_id)
        if not path.is_dir():
            raise BrokerError('profile_unavailable', 503)
        soul = read_private(path / 'SOUL.md', 64 * 1024)
        config_path = path / 'config.yaml'
        if self.existing_homes is not None:
            if not config_path.is_file():
                raise BrokerError('profile_unavailable', 503)
            _, metadata = self._parse_existing_meta(read_private(path / 'profile.yaml'))
            identity = {}
            for field, native_key, maximum in (('name', 'display_name', 120), ('role', 'description', 180)):
                try:
                    identity[field] = text(metadata.get(native_key), maximum)
                except BrokerError:
                    continue
            return dict(soul=persona_soul(soul), native_revision=digest([soul, identity]),
                        integrations=[], identity=identity)
        info = config_path.stat() if config_path.exists() else None
        # File metadata, never a public fingerprint of a native credential value.
        version = [info.st_ino, info.st_size, info.st_mtime_ns] if info else []
        cfg = self.config(profile_id)
        servers = cfg.get('mcp_servers', {})
        own = [dict(source_profile_id=profile_id, server_name=name) for name, entry in
               (servers.items() if isinstance(servers, dict) else ())
               if isinstance(name, str) and SERVER.fullmatch(name) and isinstance(entry, dict) and entry.get('enabled') is not False]
        return dict(soul=persona_soul(soul), native_revision=digest([soul, version]), integrations=references(own))

    @staticmethod
    def _parse_existing_meta(content):
        from hermes_yaml import roundtrip_yaml
        yaml = roundtrip_yaml()
        metadata = yaml.load(content.removeprefix('\ufeff'))
        if metadata is None:
            metadata = {}
        if not isinstance(metadata, dict):
            raise BrokerError('profile_unavailable', 503)
        return yaml, metadata

    def _existing_writes(self, profile_id, record, changed):
        path = self.path(profile_id)
        writes = []
        if changed & {'name', 'role'}:
            target = path / 'profile.yaml'
            maximum = 128 * 1024
            original = read_private(target, maximum, encoding='utf-8', missing=None)
            yaml, metadata = self._parse_existing_meta(original or '')
            if 'name' in changed:
                metadata['display_name'] = record['name']
            if 'role' in changed:
                metadata['description'] = record['role']
                metadata['description_auto'] = False
            output = io.StringIO()
            yaml.dump(metadata, output)
            prefix = '\ufeff' if original and original.startswith('\ufeff') else ''
            writes.append((target, maximum, original, prefix + output.getvalue()))
        if 'soul' in changed:
            target = path / 'SOUL.md'
            maximum = 64 * 1024
            original = read_private(target, maximum, encoding='utf-8', missing=None)
            previous = original or ''
            # Keep the installed communication baseline byte-for-byte.
            persona = persona_soul(previous.removeprefix('\ufeff'))
            prefix = previous[:len(previous) - len(persona)]
            writes.append((target, maximum, original, prefix + record['soul']))
        return writes

    @contextlib.contextmanager
    def edit_existing(self, profile_id, record, changed):
        attempted = []
        try:
            from utils import atomic_write_text
            for target, maximum, original, content in self._existing_writes(profile_id, record, changed):
                if len(content.encode()) > maximum:
                    raise BrokerError('invalid_change', 400)
                if original == content:
                    continue
                self.path(profile_id)
                if read_private(target, maximum, encoding='utf-8', missing=None) != original:
                    raise BrokerError('stale_revision', 409)
                attempted.append((target, maximum, original, content))
                atomic_write_text(target, content, preserve_mode=True, create_mode=0o600)
            native_fields = changed & {'name', 'role', 'soul'}
            if native_fields:
                observed = self.observe(profile_id)
                verified = observed['identity'] | {'soul': observed['soul']}
                if any(verified.get(field) != record[field] for field in native_fields):
                    raise BrokerError('profile_unavailable', 503)
            yield
        except Exception as exc:
            restored = True
            for target, maximum, original, content in reversed(attempted):
                try:
                    self.path(profile_id)
                    current = read_private(target, maximum, encoding='utf-8', missing=None)
                    if current == original:
                        continue
                    if current != content:
                        restored = False
                        continue
                    if original is None:
                        target.unlink()
                    else:
                        atomic_write_text(target, original, preserve_mode=True, create_mode=0o600)
                    if read_private(target, maximum, encoding='utf-8', missing=None) != original:
                        restored = False
                except Exception:
                    restored = False
            if not restored:
                raise BrokerError('pending_command', 409) from None
            if isinstance(exc, BrokerError):
                raise
            raise BrokerError('profile_unavailable', 503) from None

    def catalog(self, profile_ids):
        result = []
        for profile_id in profile_ids:
            try:
                servers = self.config(profile_id).get('mcp_servers', {})
                for name, entry in (servers.items() if isinstance(servers, dict) else ()):
                    if not isinstance(name, str) or not SERVER.fullmatch(name) or not isinstance(entry, dict):
                        continue
                    # OAuth session/cache ownership is not transferable by copying configuration.
                    oauth = bool(entry.get('oauth') or entry.get('auth') == 'oauth')
                    result.append(dict(source_profile_id=profile_id, server_name=name, label=name,
                                       importable=not oauth, reason='authorization_required' if oauth else None))
            except Exception:
                # One unavailable legacy profile cannot reveal its errors or hide the roster.
                continue
        return result

    def _imports(self, target_id, selected, allowed_ids):
        """Resolve only existing, server-owned connection handles; never accept native config."""
        from agent.secret_scope import load_env_file
        configs, env = {}, {}
        for ref in selected:
            source, name = ref['source_profile_id'], ref['server_name']
            if source not in allowed_ids:
                raise BrokerError('not_found', 404)
            server = self.config(source).get('mcp_servers', {}).get(name)
            if not isinstance(server, dict) or server.get('oauth') or server.get('auth') == 'oauth':
                raise BrokerError('integration_authorization_required', 409)
            raw = json.dumps(server)
            needed = set(ENV_REF.findall(raw)) - {'workspaceFolder', 'workspaceFolderBasename', 'userHome'}
            source_env = load_env_file(self.path(source) / '.env')
            # Only the selected connector's referenced variables are copied, under target-private names.
            for original in sorted(needed):
                if original not in source_env:
                    raise BrokerError('integration_authorization_required', 409)
                if source == target_id:
                    continue
                renamed = 'DOERS_MCP_' + digest([target_id, source, name, original])[:20].upper()
                env[renamed] = source_env[original]
                raw = raw.replace('${' + original + '}', '${' + renamed + '}')
            configs[name] = json.loads(raw)
            configs[name]['enabled'] = True
        return configs, env

    def _policy(self, cfg, servers):
        """Restrict API tools without changing channels, provider, or global tool suppression."""
        from hermes_cli.tools_config import _get_effective_configurable_toolsets, _get_plugin_toolset_keys, _get_platform_tools
        candidate = copy.deepcopy(cfg)
        candidate['mcp_servers'] = servers
        names = sorted(servers)
        from toolsets import TOOLSETS
        reserved = set(TOOLSETS) | {row[0] for row in _get_effective_configurable_toolsets()} | _get_plugin_toolset_keys() | {'no_mcp'}
        if set(names) & reserved:
            raise BrokerError('integration_policy_unsupported', 409)
        candidate.setdefault('platform_toolsets', {})['api_server'] = names or ['no_mcp']
        candidate.setdefault('known_builtin_toolsets', {})['api_server'] = [row[0] for row in _get_effective_configurable_toolsets()]
        candidate.setdefault('known_plugin_toolsets', {})['api_server'] = sorted(_get_plugin_toolset_keys())
        # The native resolver may add platform tools; refuse a wider policy before writing it.
        actual = set(_get_platform_tools(candidate, 'api_server'))
        if actual != set(names):
            raise BrokerError('integration_policy_unsupported', 409)
        return candidate

    def create(self, profile_id, record, allowed_ids, *, resume=False):
        from hermes_cli.profiles import create_profile
        path = self.path(profile_id)
        if path.exists():
            # Only AgentProfiles may grant this after matching a persisted command.
            if not resume or not path.is_dir():
                raise BrokerError('pending_command', 409)
        else:
            with self.scope('default'):
                created = create_profile(name=profile_id, no_alias=True, no_skills=True,
                                         description=record['role'], soul=record['soul'])
            if Path(created) != path:
                raise BrokerError('profile_unavailable', 503)
        # Every profile owns its instructions and skill; never copy the root's
        # private persona, skill tree, authentication or conversation state.
        install_agent_behavior(path)
        self.apply(profile_id, record, {'soul', 'name', 'role', 'integrations'}, allowed_ids,
                   notify=False, initialize_behavior=True)
        from hermes_cli.config import save_env_value_secure
        with self.scope(profile_id):
            if not self.profile_key(profile_id):
                save_env_value_secure('API_SERVER_KEY', secrets.token_urlsafe(32))
        self.notify(profile_id)

    def apply(self, profile_id, record, changed, allowed_ids, *, notify=True, initialize_behavior=False):
        if not changed & {'integrations', 'soul', 'name', 'role'}:
            return
        if self.existing_homes is not None:
            if 'integrations' in changed or initialize_behavior:
                raise BrokerError('invalid_change', 400)
            with self.edit_existing(profile_id, record, changed):
                pass
            return
        from hermes_cli.config import atomic_config_replace, get_config_path, save_env_value_secure, remove_env_value
        from hermes_cli.profiles import write_profile_meta
        from utils import atomic_write_text
        path = self.path(profile_id)
        if not path.is_dir():
            raise BrokerError('profile_unavailable', 503)
        with self.scope(profile_id):
            candidate, env, unused = None, {}, set()
            if 'integrations' in changed:
                servers, env = self._imports(profile_id, record['integrations'], allowed_ids)
                original = self.config(profile_id)
                candidate = self._policy(original, servers)
                unused = {name for name in ENV_REF.findall(json.dumps(original)) if name.startswith('DOERS_MCP_')}
                unused -= set(ENV_REF.findall(json.dumps(candidate)))
            managed = initialize_behavior or has_behavior(read_private(path / 'SOUL.md', 64 * 1024))
            if initialize_behavior:
                candidate = candidate if candidate is not None else copy.deepcopy(self.config(profile_id))
                candidate.setdefault('display', {})['language'] = 'pt'
            if managed and 'soul' in changed:
                candidate = candidate if candidate is not None else copy.deepcopy(self.config(profile_id))
                limit = candidate.get('context_file_max_chars')
                minimum = behavior_context_limit()
                if not isinstance(limit, (int, float)) or limit < minimum:
                    candidate['context_file_max_chars'] = minimum
            # Validate every import and policy before touching any native file.
            if candidate is not None:
                for key, value in env.items():
                    save_env_value_secure(key, value)
                atomic_config_replace(get_config_path(), candidate)
                for key in sorted(unused):
                    remove_env_value(key)
            if 'soul' in changed:
                content = runtime_soul(record['soul']) if managed else record['soul']
                atomic_write_text(path / 'SOUL.md', content, preserve_mode=True, create_mode=0o600)
            if changed & {'name', 'role'}:
                write_profile_meta(path, display_name=record['name'], description=record['role'], description_auto=False)
        if candidate is not None and notify:
            self.notify(profile_id)

    def notify(self, profile_id):
        from hermes_cli.gateway_multiplex_served import notify_multiplexer_profiles_changed
        with self.scope('default'):
            # The gateway also rescans periodically. A slow refresh must not consume
            # the control broker's entire request deadline after files were saved.
            notify_multiplexer_profiles_changed(profile_id, timeout=.5)

    def profile_key(self, profile_id):
        from agent.secret_scope import load_env_file
        key = load_env_file(self.path(profile_id) / '.env').get('API_SERVER_KEY')
        if not isinstance(key, str) or not 16 <= len(key) <= 512 or any(c.isspace() for c in key):
            return None
        return key

    def verify(self, profile_id):
        """Native GET confirms built-in API restriction; MCP connection readiness stays unknown."""
        key = self.profile_key(profile_id)
        if not key:
            return dict(builtin_policy='pending', mcp_connections='not_verified')
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=.6)
        try:
            conn.request('GET', f'/p/{profile_id}/v1/toolsets', headers={'Authorization': 'Bearer ' + key})
            response = conn.getresponse()
            raw = response.read(128 * 1024 + 1)
            if response.status != 200 or len(raw) > 128 * 1024:
                raise ValueError('Unavailable')
            rows = json.loads(raw).get('data')
            if not isinstance(rows, list):
                raise ValueError('Unavailable')
            enabled = [r.get('name') for r in rows if isinstance(r, dict) and r.get('enabled') is True]
            return dict(builtin_policy='verified' if not enabled else 'pending', mcp_connections='not_verified')
        except (OSError, ValueError, http.client.HTTPException):
            return dict(builtin_policy='pending', mcp_connections='not_verified')
        finally:
            conn.close()


class AgentProfiles:
    def __init__(self, home, database, profiles, native=None, *, existing_homes=None):
        self.home = Path(home).absolute()
        self.scope_id = digest(str(self.home))
        self.native = native or NativeAgentProfiles(self.home, existing_homes=existing_homes)
        self.existing_ids = frozenset(existing_homes) if existing_homes is not None else None
        self.required_soul_markers = {}
        self.existing_roles = {}
        self.lock = threading.RLock()
        self.database = str(database)
        self.db = sqlite3.connect(database, timeout=5, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS agent_profile_records (
            scope TEXT NOT NULL, id TEXT NOT NULL, metadata TEXT NOT NULL, managed INTEGER NOT NULL,
            policy_set INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL, PRIMARY KEY(scope,id));
          CREATE TABLE IF NOT EXISTS agent_profile_commands (
            scope TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL, actor TEXT NOT NULL,
            operation TEXT NOT NULL, profile TEXT NOT NULL, status TEXT NOT NULL, updated REAL NOT NULL,
            PRIMARY KEY(scope,key));
          CREATE TABLE IF NOT EXISTS agent_profile_preferences (
            scope TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(scope,key));
        ''')
        if self.existing_ids is not None:
            fallback = {initial['id']: initial for initial in profiles}
            if len(fallback) != len(profiles) or fallback.keys() - self.existing_ids:
                raise ValueError('Invalid existing profile metadata')
            self.required_soul_markers = {pid: text(initial['required_soul_marker'], 120) for pid, initial in fallback.items()
                                          if 'required_soul_marker' in initial}
            profiles = [dict(id=pid, name=path.name.replace('-', ' ').replace('_', ' ').capitalize(),
                             role='Assistente da organização') | fallback.get(pid, {})
                        for pid, path in self.native.existing_homes.items()]
        ids = set()
        for index, initial in enumerate(profiles):
            pid = checked_id(initial['id'])
            if pid in ids:
                raise ValueError('Duplicate bound profile')
            ids.add(pid)
            role = text(initial['role'], 180, empty=True)
            if self.existing_ids is not None:
                role = role or 'Assistente da organização'
                self.existing_roles[pid] = role
            metadata = dict(name=text(initial['name'], 120), role=role,
                            department=text(initial.get('department', ''), 120, empty=True),
                            appearance=appearance(initial.get('appearance', default_appearance(index))), visible=True)
            self.db.execute('INSERT OR IGNORE INTO agent_profile_records VALUES(?,?,?,?,?,?)',
                            (self.scope_id, pid, json.dumps(metadata), 0, 0, time.time()))
        if self.database != ':memory:':
            for suffix in ('', '-wal', '-shm'):
                path = Path(self.database + suffix)
                if path.exists():
                    path.chmod(0o600)

    def _rows(self):
        rows = self.db.execute('SELECT * FROM agent_profile_records WHERE scope=? ORDER BY id', (self.scope_id,)).fetchall()
        return [row for row in rows if row['id'] in self.existing_ids] if self.existing_ids is not None else rows

    def ids(self, visible_only=False):
        with self.lock:
            return [r['id'] for r in self._rows() if self.existing_ids is not None or not visible_only or
                    json.loads(r['metadata']).get('visible', True)]

    def _get(self, profile_id):
        profile_id = checked_id(profile_id)
        if self.existing_ids is not None and profile_id not in self.existing_ids:
            raise BrokerError('not_found', 404)
        row = self.db.execute('SELECT * FROM agent_profile_records WHERE scope=? AND id=?', (self.scope_id, profile_id)).fetchone()
        if row is None:
            raise BrokerError('not_found', 404)
        metadata = json.loads(row['metadata'])
        available = True
        try:
            observation = self.native.observe(profile_id)
        except Exception:
            available, observation = False, dict(soul='', integrations=[], native_revision='unavailable')
        result = dict(id=profile_id, **{k: v for k, v in metadata.items() if k != 'integrations'},
                      soul=observation['soul'], managed=bool(row['managed']),
                      legacy=not bool(row['managed']), integrations=metadata.get('integrations', observation.get('integrations', [])),
                      applies_to='future_sessions', integration_status='pending' if row['policy_set'] else 'legacy',
                      available=available)
        if not available:
            result['integration_status'] = 'unavailable'
        result['revision'] = digest([metadata, bool(row['managed']), row['policy_set'], observation['native_revision']])
        result['capabilities'] = dict(edit=available, integrations=available and profile_id != 'default',
                                      avatar_styles=True, avatar_wardrobe=True)
        if self.existing_ids is not None:
            result.update(visible=True, managed=False, legacy=True, integrations=[],
                          integration_status='legacy' if available else 'unavailable',
                          editable_fields=list(EXISTING_EDITABLE_FIELDS) if available else [])
            result['role'] = result['role'] or self.existing_roles[profile_id]
            result.update(observation.get('identity', {}))
            result['capabilities'].update(integrations=False, visibility=False, chat=False)
            marker = self.required_soul_markers.get(profile_id)
            if marker is not None:
                result['required_soul_marker'] = marker
        return result

    def get(self, profile_id):
        with self.lock:
            return self._get(profile_id)

    def list(self):
        with self.lock:
            profiles = [self._get(pid) for pid in self.ids()]
            profiles.sort(key=lambda p: (p['id'] != 'default', p['name'].casefold(), p['id']))
            if self.existing_ids is not None:
                return dict(profiles=profiles, revision=digest([(p['id'], p['revision']) for p in profiles]),
                            capabilities=dict(create=False, edit=True, integrations=False, visibility=False, chat=False,
                                              avatar_styles=True, avatar_wardrobe=True),
                            chat_unavailable='O chat da Fazenda ainda precisa de autorização e configuração de IA.',
                            team_mode='all', integration_catalog=[], source='hermes-profile-management')
            active = self.db.execute("SELECT 1 FROM agent_profile_preferences WHERE scope=? AND key='visible_before_steve_only'", (self.scope_id,)).fetchone()
            return dict(profiles=profiles, revision=digest([[(p['id'], p['revision']) for p in profiles], bool(active)]),
                        capabilities=dict(create=True, edit=True, integrations=True, avatar_styles=True, avatar_wardrobe=True),
                        team_mode='steve_only' if active else 'all',
                        integration_catalog=self.native.catalog(self.ids()), source='hermes-profile-management')

    def office_profiles(self):
        return [{key: p[key] for key in ('id', 'name', 'role', 'department')} for p in self.list()['profiles'] if p['visible']]

    def summary(self):
        """Renderer metadata only; no SOUL or native credential configuration."""
        return [{key: p[key] for key in ('id', 'name', 'role', 'department', 'appearance', 'visible', 'managed')}
                for p in self.list()['profiles']]

    def private_keys(self):
        """Only for trusted Unix broker consumers; never merge into public list responses."""
        if self.existing_ids is not None:
            return {}
        with self.lock:
            return {row['id']: key for row in self._rows() if row['managed'] and
                    (key := self.native.profile_key(row['id']))}

    @contextlib.contextmanager
    def _exclusive(self):
        with self.lock:
            if self.database == ':memory:':
                yield
                return
            import fcntl
            fd = os.open(self.database + '.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

    def _command(self, operation, profile_id, body, actor_id, *, resume_create=False):
        try:
            key = str(UUID(body.get('idempotency_key', '')))
            actor = str(UUID(actor_id))
            if key != body['idempotency_key'] or actor != actor_id:
                raise ValueError('Noncanonical')
        except (ValueError, TypeError, AttributeError, KeyError):
            raise BrokerError('invalid_change', 400) from None
        value = digest([operation, profile_id, body, actor])
        prior = self.db.execute('SELECT * FROM agent_profile_commands WHERE scope=? AND key=?', (self.scope_id, key)).fetchone()
        if prior:
            if prior['digest'] != value:
                raise BrokerError('idempotency_conflict', 409)
            if prior['status'] != 'applied':
                if not (resume_create and operation == prior['operation'] == 'create' and
                        prior['status'] == 'pending' and prior['actor'] == actor and
                        re.fullmatch(r'agent-[a-f0-9]{16}', prior['profile'])):
                    raise BrokerError('pending_command', 409)
            return key, prior['profile']
        return key, None

    def _start(self, key, operation, profile_id, body, actor_id, *, assigned_profile=None):
        self.db.execute('INSERT INTO agent_profile_commands VALUES(?,?,?,?,?,?,?,?)',
                        (self.scope_id, key, digest([operation, profile_id, body, actor_id]), actor_id,
                         operation, assigned_profile or profile_id, 'pending', time.time()))

    def _done(self, key):
        self.db.execute("UPDATE agent_profile_commands SET status='applied',updated=? WHERE scope=? AND key=?", (time.time(), self.scope_id, key))

    def _validate(self, body, create=False, *, previous_appearance=None):
        if not isinstance(body, dict) or set(body) - (FIELDS | {'revision', 'idempotency_key'}):
            raise BrokerError('invalid_change', 400)
        if not isinstance(body.get('revision'), str) or not re.fullmatch(r'[a-f0-9]{64}', body['revision']):
            raise BrokerError('invalid_change', 400)
        changed = set(body) & FIELDS
        if not changed or (create and not {'name', 'role', 'soul'} <= changed):
            raise BrokerError('invalid_change', 400)
        values = {}
        for key, maximum in (('name', 120), ('role', 180), ('department', 120), ('soul', 12000)):
            if key in changed:
                values[key] = text(body[key], maximum, empty=key != 'name', multiline=key == 'soul')
        if 'appearance' in changed:
            values['appearance'] = appearance(body['appearance'], previous=previous_appearance)
        if 'integrations' in changed:
            values['integrations'] = references(body['integrations'])
            if any(ref['source_profile_id'] not in self.ids() for ref in values['integrations']):
                raise BrokerError('not_found', 404)
        if 'visible' in changed:
            if type(body['visible']) is not bool:
                raise BrokerError('invalid_change', 400)
            values['visible'] = body['visible']
        return values, changed

    def create(self, body, actor_id):
        if self.existing_ids is not None:
            raise BrokerError('invalid_change', 400)
        with self._exclusive():
            values, _ = self._validate(body, create=True)
            key, prior = self._command('create', '', body, actor_id, resume_create=True)
            command = self.db.execute('SELECT * FROM agent_profile_commands WHERE scope=? AND key=?',
                                      (self.scope_id, key)).fetchone()
            if prior and command['status'] == 'applied':
                return self._get(prior)
            if not prior and body['revision'] != self.list()['revision']:
                raise BrokerError('stale_revision', 409)
            pid = prior or 'agent-' + uuid4().hex[:16]
            registered = self.db.execute('SELECT * FROM agent_profile_records WHERE scope=? AND id=?',
                                         (self.scope_id, pid)).fetchone()
            # A pending command is already authorized. Roster changes do not make its
            # original revision current, but current capacity still limits registration.
            if not registered and len(self.ids()) >= 32:
                raise BrokerError('profile_limit', 409)
            if not registered and values.get('visible', True) and len(self.ids(visible_only=True)) >= 10:
                raise BrokerError('profile_limit', 409)
            if prior and not registered and 'appearance' not in values and body['revision'] != self.list()['revision']:
                # Older commands did not persist implicit appearance defaults. Do not
                # invent a different default after unrelated roster changes.
                raise BrokerError('pending_command', 409)
            initial_appearance = (json.loads(registered['metadata']).get('appearance') if registered
                                  else default_appearance(len(self.ids())))
            record = dict(name=values.pop('name'), role=values.pop('role'), department='', soul='',
                          appearance=initial_appearance, visible=True, integrations=[])
            record.update(values)
            if not record['soul'].strip():
                record['soul'] = default_soul(record['name'], record['role'])
            metadata = {k: v for k, v in record.items() if k != 'soul'}
            if registered:
                # A crash may occur after insertion and before _done. Never overwrite
                # an existing row or silently repair a different registered profile.
                if not (prior and registered['managed'] and registered['policy_set'] and
                        json.loads(registered['metadata']) == metadata):
                    raise BrokerError('pending_command', 409)
            if not prior:
                # Persist the assigned ID atomically with the command, before native I/O.
                self._start(key, 'create', '', body, actor_id, assigned_profile=pid)
            try:
                if not registered:
                    if prior:
                        self.native.create(pid, record, set(self.ids()), resume=True)
                    else:
                        self.native.create(pid, record, set(self.ids()))
                observed = self.native.observe(pid)
                if observed['soul'] != record['soul'] or not self.native.profile_key(pid):
                    raise BrokerError('profile_unavailable', 503)
                if not registered:
                    self.db.execute('INSERT INTO agent_profile_records VALUES(?,?,?,?,?,?)',
                                    (self.scope_id, pid, json.dumps(metadata), 1, 1, time.time()))
                self._done(key)
                result = self._get(pid)
                result['verification'] = self.native.verify(pid)
                return result
            except BrokerError:
                raise
            except Exception:
                raise BrokerError('profile_unavailable', 503) from None

    def patch(self, profile_id, body, actor_id):
        with self._exclusive():
            current = self._get(profile_id)
            values, changed = self._validate(body, previous_appearance=current['appearance'])
            if self.existing_ids is not None and changed - set(EXISTING_EDITABLE_FIELDS):
                raise BrokerError('invalid_change', 400)
            if self.existing_ids is not None and 'role' in changed and not values['role']:
                raise BrokerError('invalid_change', 400)
            marker = self.required_soul_markers.get(profile_id)
            if marker is not None and 'soul' in changed and marker not in values['soul']:
                raise BrokerError('profile_soul_identity_required', 400)
            key, prior = self._command('patch', profile_id, body, actor_id)
            if prior:
                return self._get(prior)
            if body['revision'] != current['revision']:
                raise BrokerError('stale_revision', 409)
            if profile_id == 'default' and ('integrations' in changed or values.get('visible') is False):
                raise BrokerError('invalid_change', 400)
            if not current['available']:
                raise BrokerError('profile_unavailable', 503)
            if values.get('visible') is True and not current['visible'] and len(self.ids(visible_only=True)) >= 10:
                raise BrokerError('profile_limit', 409)
            record = {k: current[k] for k in FIELDS}
            record.update(values)
            self._start(key, 'patch', profile_id, body, actor_id)
            if self.existing_ids is not None:
                return self._patch_existing(key, profile_id, record, changed)
            try:
                self.native.apply(profile_id, record, changed, set(self.ids()))
                metadata = {k: v for k, v in record.items() if k != 'soul'}
                if current['integration_status'] == 'legacy' and 'integrations' not in changed:
                    metadata.pop('integrations', None)
                self.db.execute('UPDATE agent_profile_records SET metadata=?,updated=?,policy_set=CASE WHEN ? THEN 1 ELSE policy_set END WHERE scope=? AND id=?',
                                (json.dumps(metadata), time.time(), int('integrations' in changed), self.scope_id, profile_id))
                self._done(key)
                result = self._get(profile_id)
                if 'integrations' in changed:
                    result['verification'] = self.native.verify(profile_id)
                return result
            except BrokerError:
                raise
            except Exception:
                raise BrokerError('profile_unavailable', 503) from None

    def _patch_existing(self, key, profile_id, record, changed):
        metadata = {field: record[field] for field in EXISTING_EDITABLE_FIELDS if field != 'soul'} | {'visible': True}
        try:
            with self.native.edit_existing(profile_id, record, changed):
                self.db.execute('BEGIN IMMEDIATE')
                try:
                    self.db.execute('UPDATE agent_profile_records SET metadata=?, updated=? WHERE scope=? AND id=?',
                                    (json.dumps(metadata), time.time(), self.scope_id, profile_id))
                    result = self._get(profile_id)
                    if not result['available'] or any(result[field] != record[field] for field in changed):
                        raise BrokerError('profile_unavailable', 503)
                    self._done(key)
                    self.db.execute('COMMIT')
                except Exception:
                    if self.db.in_transaction:
                        self.db.execute('ROLLBACK')
                    raise
            return result
        except BrokerError as exc:
            if exc.code != 'pending_command':
                # No files changed or the previous bytes were restored. The same request can retry.
                self.db.execute("DELETE FROM agent_profile_commands WHERE scope=? AND key=? AND status='pending'",
                                (self.scope_id, key))
            raise

    def set_visibility(self, body, actor_id):
        if self.existing_ids is not None:
            raise BrokerError('invalid_change', 400)
        with self._exclusive():
            if not isinstance(body, dict) or set(body) != {'mode', 'revision', 'idempotency_key'} or body.get('mode') not in ('steve_only', 'all'):
                raise BrokerError('invalid_change', 400)
            key, prior = self._command('visibility', '', body, actor_id)
            if prior is not None:
                return self.list()
            if body['revision'] != self.list()['revision']:
                raise BrokerError('stale_revision', 409)
            previous = self.db.execute("SELECT value FROM agent_profile_preferences WHERE scope=? AND key='visible_before_steve_only'", (self.scope_id,)).fetchone()
            restored = set(json.loads(previous['value'])) if previous else set(self.ids())
            if body['mode'] == 'all' and len(restored | {'default'}) > 10:
                raise BrokerError('profile_limit', 409)
            self._start(key, 'visibility', '', body, actor_id)
            self.db.execute('BEGIN IMMEDIATE')
            try:
                if body['mode'] == 'steve_only' and previous is None:
                    self.db.execute("INSERT OR REPLACE INTO agent_profile_preferences VALUES(?,'visible_before_steve_only',?)",
                                    (self.scope_id, json.dumps(self.ids(visible_only=True))))
                for row in self._rows():
                    metadata = json.loads(row['metadata'])
                    metadata['visible'] = row['id'] == 'default' or (body['mode'] == 'all' and row['id'] in restored)
                    self.db.execute('UPDATE agent_profile_records SET metadata=?,updated=? WHERE scope=? AND id=?',
                                    (json.dumps(metadata), time.time(), self.scope_id, row['id']))
                if body['mode'] == 'all':
                    self.db.execute("DELETE FROM agent_profile_preferences WHERE scope=? AND key='visible_before_steve_only'", (self.scope_id,))
                self._done(key)
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            return self.list()
