"""Read-only observation of the audited original Steve WhatsApp gateway.

This is a versioned interpreter of existing gates, not a permission engine.
Unsupported code/configuration changes fail closed as an unavailable observation.
No environment, phone number, group ID, source path or private config is returned.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
from datetime import datetime, timezone

from backend.operations import BrokerError

PINS = {
    'gateway/authz_mixin.py': '221fc6c0aea9241492481127f766e424ef2f36d278dfe57fbdd7ab13bfd42c43',
    'gateway/platforms/whatsapp_common.py': '6f5f5d56ab7d115cd13b9b176dfa26e40d242a7fd5d19bf6c334ff47ba022711',
    'plugins/platforms/whatsapp/adapter.py': '18013f4aee8002a6ba048d252ddb7bb4b1b31a54dfb3f917c167167931712b1b',
    'gateway/config_loader.py': 'fbfb695529ff1e918e1f6cd6cdf72714b65a358d5c502cceecda7722a1c6d3db',
    'gateway/platforms/access_policy_mixin.py': '2339b034c61228af258010fdadbf448b2f777ad2b8994d43aa940db791369467',
    'scripts/whatsapp-bridge/addressed_reactions.js': 'f2021feed1789c5c7f7af8f4c039796d08e3445717c7baa05b122f4f3dbd00b1',
    'scripts/whatsapp-bridge/bridge.js': '9cf724d7898165d8471739b11d5ec4aee49716e459fa7c2ecf7e1be2cda7c80e',
}
# Hermes 1.0.8 (a6a70598) with the same bridge adjustment. Its child environment no longer
# carries the allow-all opt-ins, so the files which decide them are pinned as well.
PINS_108 = {
    'gateway/authz_mixin.py': 'b7d775c85e13f3c96cc81b2070858ecd569f5127d039d2b5de730597e2063057',
    'gateway/platforms/whatsapp_common.py': '4f26bee2ce40c140e943195feacd83fc20fdfabca4f81fecdd6cb24b7c0d042c',
    'plugins/platforms/whatsapp/adapter.py': 'f1a02a2996f8e33b4dbb7341ad89c48461b77c89461243c762073421645ea9b6',
    'gateway/config_loader.py': '2b4f8ca4d2f6cdb847498c18712f173ccd17664c8dec377969128ddffd776031',
    'gateway/platforms/access_policy_mixin.py': '47dba1b4d6a12b7400192a271f60aae7f297442c3e2c2b0be62792bf231a9cdf',
    'gateway/bridged_env.py': '3e2863f2b9494c8d5d9c1b1ae0ccc4ef76d330f3b7236faf1b21523a34314938',
    'hermes_cli/env_loader.py': '945811b95b923fca5a7710b3fac9250fdb5b5fea1c59e65ed63a9cce44857298',
    'hermes_cli/secret_snapshot.py': '0034f6dcdc2546e578e0402d6453cd137beb9dffeca80eaef34b40f47ef23100',
    'tui_gateway/launch_profile_policy.py': '83219b39e3f1f81cb4ddbbd5b9c5f34aea05bd22397fa16ff4f36002b9a7f905',
    'scripts/whatsapp-bridge/addressed_reactions.js': 'f2021feed1789c5c7f7af8f4c039796d08e3445717c7baa05b122f4f3dbd00b1',
    'scripts/whatsapp-bridge/bridge_auth.js': 'f02899c503da57731f09f9b2e914de5ee545667cbc8599235e0c56d1e77adaff',
    'scripts/whatsapp-bridge/bridge.js': 'b4f0ae20b022a6a7fb563adc6a263d5be053c71cd7851237c71506661914488e',
}
LEGACY, CURRENT = '0.23.1', '1.0.8'
ALLOW_ALL = ('WHATSAPP_ALLOW_ALL_USERS', 'GATEWAY_ALLOW_ALL_USERS')
GATEWAY_LIST = 'GATEWAY_ALLOWED_USERS'
RELOCATIONS = ('HERMES_CONFIG_BACKEND', 'HERMES_MANAGED_DIR')
OPT_IN = frozenset(('true', '1', 'yes'))
ENV_KEYS = frozenset(('HERMES_HOME', 'WHATSAPP_MODE', 'WHATSAPP_ALLOWED_USERS',
    'WHATSAPP_ALLOW_ALL_USERS', 'GATEWAY_ALLOW_ALL_USERS', 'WHATSAPP_DM_POLICY',
    'WHATSAPP_GROUP_POLICY', 'WHATSAPP_GROUP_ALLOWED_USERS', 'WHATSAPP_GROUP_ALLOW_FROM',
    'WHATSAPP_REQUIRE_MENTION', 'WHATSAPP_FREE_RESPONSE_CHATS', 'WHATSAPP_FORWARD_OWNER_MESSAGES'))


def unavailable():
    raise BrokerError('policy_native_unavailable', 503)


def read_regular(path, maximum, uid=None):
    path = Path(path)
    if any(value.is_symlink() for value in (path, *path.parents)):
        unavailable()
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(descriptor)
        if (not stat.S_ISREG(info.st_mode) or info.st_size > maximum or
                uid is not None and (info.st_uid != uid or info.st_mode & 0o022)):
            unavailable()
        with os.fdopen(descriptor, 'rb', closefd=False) as stream:
            value = stream.read(maximum + 1)
        if len(value) > maximum:
            unavailable()
        return value, info.st_mtime
    finally:
        os.close(descriptor)


def installed_path(path):
    """Resolve the one version link a Hermes swap creates (`source` -> `source-1.0.8`).

    Only a link to a sibling name is followed, once. Returns the real path and the link's own date.
    """
    current, linked = Path('/'), None
    for part in Path(path).parts[1:]:
        current = current / part
        if current.is_symlink():
            target = os.readlink(current)
            if linked is not None or '/' in target or target in ('', '.', '..'):
                unavailable()
            linked = current.lstat().st_mtime
            current = current.with_name(target)
            if current.is_symlink():
                unavailable()
    return current, linked


def bridge_script_hash(bridge):
    """The `scriptHash` this bridge.js reports. Since 1.0 it also covers the authentication helper."""
    bridge = Path(bridge)
    content, _ = read_regular(bridge, 2 * 1024 * 1024)
    helper = bridge.with_name('bridge_auth.js')
    if not os.path.lexists(helper):
        return hashlib.sha256(content).hexdigest()[:16]
    digest = hashlib.sha256()
    for path in (bridge, helper):
        digest.update(path.name.encode() + b'\0' + read_regular(path, 2 * 1024 * 1024)[0] + b'\0')
    return digest.hexdigest()[:16]


def declared(text, key):
    """Literal dotenv values of one key. None marks a declaration this reader cannot resolve."""
    found = []
    for line in text.splitlines():
        match = re.match(rf'''\s*(?:export\s+)?['"]?{key}['"]?\s*(=.*)?$''', line, re.IGNORECASE)
        if match:
            value = re.fullmatch(r'''=\s*(?:'([^'\\$]*)'|"([^"\\$]*)"|([^\s'"\\$#]*))(?:\s+\#.*)?\s*''', match[1] or '')
            found.append(next((x for x in value.groups() if x is not None), '').strip() if value else None)
    return found


def boolean(value):
    if type(value) is bool:
        return value
    if isinstance(value, str) and value.lower() in ('true', 'false', '1', '0', 'yes', 'no', 'on', 'off'):
        return value.lower() in ('true', '1', 'yes', 'on')
    unavailable()


def values(value):
    if isinstance(value, str):
        value = json.loads(value) if value.startswith('[') else value.split(',')
    if not isinstance(value, list) or len(value) > 1000 or not all(isinstance(x, str) and len(x) <= 256 for x in value):
        unavailable()
    return {x.strip() for x in value if x.strip()}


def yaml_module():
    try:
        import yaml
    except ImportError:
        # Ubuntu's host-managed PyYAML is independent of the Hermes runtime.
        system_packages = '/usr/lib/python3/dist-packages'
        if system_packages not in sys.path:
            sys.path.append(system_packages)
        import yaml
    return yaml


def load_yaml(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return yaml_module().safe_load(raw)


class NativePolicyObservation:
    def __init__(self, home, source, node, session, port=3000, *, uid=999, proc='/proc',
                 clock=time.time, pins=None, release=LEGACY, managed_home='/etc/hermes'):
        self.home, self.source = Path(home), Path(source)
        self.node, self.session, self.port = str(node), str(session), port
        self.uid, self.proc, self.clock = uid, Path(proc), clock
        self.releases = {LEGACY: PINS, CURRENT: PINS_108} if pins is None else {release: dict(pins)}
        self.managed_home = Path(managed_home)
        if not all(Path(p).is_absolute() and '..' not in Path(p).parts for p in (home, source, node, session, proc)):
            raise ValueError('Invalid native observation paths')

    def process(self, pid):
        if type(pid) is not int or pid <= 1:
            unavailable()
        path = self.proc / str(pid)
        if path.stat().st_uid != self.uid:
            unavailable()
        parts = (path / 'stat').read_text().rsplit(')', 1)[1].split()
        return dict(pid=pid, parent=int(parts[1]), ticks=int(parts[19]))

    def started(self, process):
        boot = next(int(line.split()[1]) for line in (self.proc / 'stat').read_text().splitlines() if line.startswith('btime '))
        return boot + process['ticks'] / os.sysconf('SC_CLK_TCK')

    def code(self):
        return installed_path(self.source)[0]

    def reviewed(self, releases, started):
        """Name the single reviewed release whose files are all installed and older than the process."""
        code, linked = installed_path(self.source)
        if linked is not None and linked > started:
            unavailable()
        seen = {}
        for name in {name for pins in releases.values() for name in pins}:
            try:
                content, modified = read_regular(code / name, 2 * 1024 * 1024)
            except FileNotFoundError:
                continue
            seen[name] = hashlib.sha256(content).hexdigest(), modified
        for release, pins in releases.items():
            if all(name in seen and seen[name][0] == digest and seen[name][1] <= started
                   for name, digest in pins.items()):
                return release
        unavailable()

    def bridge(self, gateway):
        script = 'scripts/whatsapp-bridge/bridge.js'
        node = installed_path(self.node)[0]
        nodes, scripts = {self.node, str(node)}, {str(self.source / script), str(self.code() / script)}
        expected = ['--port', str(self.port), '--session', self.session, '--mode', 'bot']
        matches = []
        for path in self.proc.iterdir():
            if not path.name.isdigit():
                continue
            try:
                if path.stat().st_uid != self.uid:
                    continue
                args = (path / 'cmdline').read_bytes().split(b'\0')
                args = [value.decode() for value in args if value]
                if args[2:] != expected or args[0] not in nodes or args[1] not in scripts:
                    continue
                candidate = current = self.process(int(path.name))
                if str((path / 'exe').resolve()) != str(node.resolve()):
                    continue
                for _ in range(8):
                    if current['parent'] == gateway['pid']:
                        matches.append(candidate); break
                    current = self.process(current['parent'])
            except (OSError, ValueError, IndexError, UnicodeError, BrokerError):
                continue
        if len(matches) != 1:
            unavailable()
        return matches[0]

    def environment(self, process, keys=ENV_KEYS):
        # Discard every non-policy entry before decoding its value; no credential lookup.
        selected = {}
        with (self.proc / str(process['pid']) / 'environ').open('rb') as stream:
            pending, total = b'', 0
            while True:
                chunk = stream.read(4096)
                if not chunk:
                    break
                total += len(chunk)
                if total > 2 * 1024 * 1024:
                    unavailable()
                entries = (pending + chunk).split(b'\0'); pending = entries.pop()
                for entry in entries:
                    key, separator, value = entry.partition(b'=')
                    if separator and key.decode('ascii', errors='ignore') in keys:
                        name = key.decode('ascii')
                        if name in selected or len(value) > 32768:
                            unavailable()
                        selected[name] = value.decode()
        if pending:
            unavailable()
        return selected

    def read(self):
        return self.observe()[0]

    def observe(self):
        try:
            raw, _ = read_regular(self.home / 'gateway_state.json', 32768, self.uid)
            state = json.loads(raw)
            updated = datetime.fromisoformat(state['updated_at'].replace('Z', '+00:00'))
            if (updated.tzinfo is None or not -5 <= self.clock() - updated.timestamp() <= 75 or
                    state.get('gateway_state') != 'running' or
                    state['platforms']['whatsapp']['state'] != 'connected'):
                unavailable()
            gateway = self.process(state['pid']); bridge = self.bridge(gateway)
            start = min(self.started(gateway), self.started(bridge))
            release = self.reviewed(self.releases, start)
            raw, modified = read_regular(self.home / 'config.yaml', 1024 * 1024, self.uid)
            if modified > start:
                raise BrokerError('policy_native_pending_restart', 409)
            config = load_yaml(raw)
            # The audited gateway uses a root section. Reject unreviewed extra/override layouts.
            section = config.get('whatsapp')
            if (not isinstance(section, dict) or section.get('extra') or section.get('channel_overrides') or
                    section.get('user_allowed_commands') or section.get('group_user_allowed_commands')):
                unavailable()
            for nested in (config.get('platforms', {}), config.get('gateway', {}).get('platforms', {})):
                if isinstance(nested, dict) and isinstance(nested.get('whatsapp'), dict) and nested['whatsapp'].get('extra'):
                    unavailable()
            env = self.environment(bridge)
            if env.get('HERMES_HOME') != str(self.home) or env.get('WHATSAPP_MODE') != 'bot':
                unavailable()
            allow_all = None if release == LEGACY else self.gateway_allow_all(config, gateway, start)
            result = self.project(config, section, env, allow_all)
            if self.process(gateway['pid']) != gateway or self.process(bridge['pid']) != bridge:
                unavailable()
            return result, raw, config, env, gateway, start
        except BrokerError:
            raise
        except Exception:
            unavailable()

    def gateway_allow_all(self, config, gateway, started):
        """Read the opt-ins where the 1.0.8 gateway itself does, since its bridge no longer has them.

        Returns WhatsApp-wide, gateway-wide and "a gateway-wide list exists". None means that the
        sources disagree or cannot be resolved here, never that access is closed.
        """
        keys = (*ALLOW_ALL, GATEWAY_LIST, *RELOCATIONS)
        launch = self.environment(gateway, frozenset(keys))
        found = {key: [launch[key]] if key in launch else [] for key in keys}
        for path in (self.home / '.env', self.home / '.op.env', self.code() / '.env', self.managed_home / '.env'):
            try:
                content, modified = read_regular(path, 1024 * 1024)
            except FileNotFoundError:
                continue
            if modified > started:
                raise BrokerError('policy_native_pending_restart', 409)
            text = content.decode('utf-8-sig')
            for key in keys:
                found[key] += declared(text, key)
        section = config.get('gateway')
        granted = config.get('allow_all_users')
        if granted is None and isinstance(section, dict):
            granted = section.get('allow_all_users')
        if str(granted).lower() in OPT_IN:
            found['GATEWAY_ALLOW_ALL_USERS'].append('true')
        sources = config.get('secrets') or {}
        elsewhere = (any(value != '' for key in RELOCATIONS for value in found[key]) or
                     os.path.lexists(self.managed_home / 'config.yaml') or not isinstance(sources, dict) or
                     any(not isinstance(value, dict) or value.get('enabled') for value in sources.values()))

        def verdict(key):
            answers = {None if value is None else value.strip().lower() in OPT_IN for value in found[key]}
            if elsewhere or None in answers or len(answers) > 1:
                return None
            return True in answers
        return (*map(verdict, ALLOW_ALL), any(value != '' for value in found[GATEWAY_LIST]))

    @staticmethod
    def direct_access(policy, contacts, allow_all):
        """Who reaches the agent in private: bridge intake first, then the gateway's own authorization."""
        whatsapp, everyone, listed = allow_all
        if policy == 'disabled':
            return 'blocked'
        if policy == 'allowlist':
            return 'all' if '*' in contacts else 'allowlist'
        if policy == 'open':
            if True not in (whatsapp, everyone):
                return 'unknown' if None in (whatsapp, everyone) else 'blocked'
            return 'all' if '*' in contacts else 'allowlist' if contacts else 'blocked'
        if policy != 'pairing':
            return 'unknown'
        if whatsapp or '*' in contacts:
            return 'all'
        if whatsapp is None or listed:
            return 'unknown'
        # The gateway-wide opt-in only applies when no list exists.
        return 'pairing' if contacts or everyone is False else 'all' if everyone else 'unknown'

    def project(self, config, section, env, allow_all=None):
        # The child carries the adapter-resolved access policy and allowlists.
        dm_policy, group_policy = env.get('WHATSAPP_DM_POLICY'), env.get('WHATSAPP_GROUP_POLICY')
        contacts = values(env.get('WHATSAPP_ALLOWED_USERS', ''))
        groups = values(env.get('WHATSAPP_GROUP_ALLOWED_USERS', ''))
        opened = boolean(env.get('WHATSAPP_ALLOW_ALL_USERS', 'false')) or boolean(env.get('GATEWAY_ALLOW_ALL_USERS', 'false')) or '*' in contacts
        dm = ('all' if dm_policy == 'allowlist' and '*' in contacts else 'allowlist' if dm_policy == 'allowlist'
              else 'blocked' if dm_policy == 'disabled' else 'all' if dm_policy in ('open', 'pairing') and opened
              else 'pairing' if dm_policy == 'pairing' else 'allowlist' if dm_policy == 'open' and contacts else 'unknown')
        if allow_all is not None:
            dm = self.direct_access(dm_policy, contacts, allow_all)
        group = ('blocked' if group_policy in ('disabled', 'pairing') else 'all' if group_policy == 'open'
                 else 'allowlist' if group_policy == 'allowlist' and '*' not in groups else 'unknown')
        required = boolean(section.get('require_mention', env.get('WHATSAPP_REQUIRE_MENTION', 'false')))
        free = values(section.get('free_response_chats', env.get('WHATSAPP_FREE_RESPONSE_CHATS', '')))
        patterns = section.get('mention_patterns')
        trigger = ('all' if not required else 'mention_reply_command'
                   if 'mention_patterns' in section and patterns == [] and not free else 'unknown')
        toolsets = config.get('platform_toolsets', {}).get('whatsapp', [])
        if not isinstance(toolsets, list) or len(toolsets) > 50 or not all(isinstance(x, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,80}', x) for x in toolsets):
            unavailable()
        tools = 'agent_tools' if toolsets and not config.get('agent', {}).get('disabled_toolsets') else 'unknown'
        reaction, reaction_count = self.reactions()
        return dict(dm_access=dm, allowed_contacts=None if dm == 'all' else len(contacts),
            groups_access=group, allowed_groups=None if group == 'all' else len(groups), group_trigger=trigger,
            owner_messages=boolean(env.get('WHATSAPP_FORWARD_OWNER_MESSAGES', 'false')),
            observe_unmentioned='unverified' if section.get('observe_unmentioned_groups') else 'unknown',
            reaction=reaction, reaction_groups=reaction_count, tools_access=tools, toolset_names=toolsets,
            per_sender_roles=False)

    def reactions(self):
        try:
            raw, _ = read_regular(self.home / 'whatsapp/addressed-reactions.json', 16384, self.uid)
            value = json.loads(raw)
            groups = value['groupIds']
            if (set(value) != {'version', 'profileHome', 'groupIds'} or type(value['version']) is not int or
                    value['version'] != 1 or value['profileHome'] != str(self.home) or not isinstance(groups, list) or
                    len(groups) > 64 or len(set(groups)) != len(groups) or
                    not all(isinstance(x, str) and re.fullmatch(r'\d+(?:-\d+)?@g\.us', x) for x in groups)):
                return 'disabled', 0
            return ('selected_groups', len(groups)) if groups else ('disabled', 0)
        except Exception:
            return 'disabled', 0
