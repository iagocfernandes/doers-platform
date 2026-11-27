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
                 clock=time.time, pins=None):
        self.home, self.source = Path(home), Path(source)
        self.node, self.session, self.port = str(node), str(session), port
        self.uid, self.proc, self.clock = uid, Path(proc), clock
        self.pins = dict(PINS if pins is None else pins)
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

    def bridge(self, gateway):
        expected = [self.node, str(self.source / 'scripts/whatsapp-bridge/bridge.js'), '--port', str(self.port),
                    '--session', self.session, '--mode', 'bot']
        matches = []
        for path in self.proc.iterdir():
            if not path.name.isdigit():
                continue
            try:
                if path.stat().st_uid != self.uid:
                    continue
                args = (path / 'cmdline').read_bytes().split(b'\0')
                if [value.decode() for value in args if value] != expected:
                    continue
                candidate = current = self.process(int(path.name))
                if str((path / 'exe').resolve()) != str(Path(self.node).resolve()):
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
            for name, digest in self.pins.items():
                content, modified = read_regular(self.source / name, 2 * 1024 * 1024)
                if hashlib.sha256(content).hexdigest() != digest or modified > start:
                    unavailable()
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
            result = self.project(config, section, env)
            if self.process(gateway['pid']) != gateway or self.process(bridge['pid']) != bridge:
                unavailable()
            return result, raw, config, env, gateway, start
        except BrokerError:
            raise
        except Exception:
            unavailable()

    def project(self, config, section, env):
        # The child carries the adapter-resolved access policy and allowlists.
        dm_policy, group_policy = env.get('WHATSAPP_DM_POLICY'), env.get('WHATSAPP_GROUP_POLICY')
        contacts = values(env.get('WHATSAPP_ALLOWED_USERS', ''))
        groups = values(env.get('WHATSAPP_GROUP_ALLOWED_USERS', ''))
        opened = boolean(env.get('WHATSAPP_ALLOW_ALL_USERS', 'false')) or boolean(env.get('GATEWAY_ALLOW_ALL_USERS', 'false')) or '*' in contacts
        dm = ('all' if dm_policy == 'allowlist' and '*' in contacts else 'allowlist' if dm_policy == 'allowlist'
              else 'blocked' if dm_policy == 'disabled' else 'all' if dm_policy in ('open', 'pairing') and opened
              else 'pairing' if dm_policy == 'pairing' else 'allowlist' if dm_policy == 'open' and contacts else 'unknown')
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
