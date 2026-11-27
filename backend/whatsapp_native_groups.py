"""Edit the original Steve's native group intake configuration, pending gateway reload."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from backend.operations import BrokerError
from backend.whatsapp_native_policy import load_yaml, read_regular, values

GROUP_JID = re.compile(r'[0-9]{5,30}(?:-[0-9]{1,20})?@g\.us')
REVISION = re.compile(r'[a-f0-9]{64}')
MAX_GROUPS = 100
MAX_CONFIG_BYTES = 1024 * 1024
GROUP_POLICY_ENV = 'WHATSAPP_GROUP_POLICY'
GROUP_GATE_PINS = {
    'gateway/platforms/_shared.py': '9c615a6cee35504c622612702854ffd8b4525d758b1ba7e1ba971b6ffb94880f',
    'scripts/whatsapp-bridge/allowlist.js': 'ac7b015ddbb2bfdfcb652d3c414dc626edcf62691740513916c5252a3487f27e',
}


def group_id(value):
    return isinstance(value, str) and GROUP_JID.fullmatch(value) is not None


def validate_group_change(body):
    if (not isinstance(body, dict) or set(body) != {'revision', 'group_id', 'action', 'restrict_groups'} or
            not isinstance(body['revision'], str) or not REVISION.fullmatch(body['revision']) or
            not group_id(body['group_id']) or body['action'] not in ('allow', 'revoke') or
            type(body['restrict_groups']) is not bool or
            body['action'] == 'revoke' and body['restrict_groups']):
        raise BrokerError('invalid_change', 400)
    return body


def unsupported():
    raise BrokerError('policy_native_groups_unsupported', 409)


def group_config(raw, config, groups):
    """Change only the two native WhatsApp settings, preserving the rest of the file."""
    import yaml

    text = raw.decode('utf-8')
    if '\r' in text or not text.endswith('\n'):
        unsupported()
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    sections = [(key, value) for key, value in root.value if key.value == 'whatsapp']
    if len(sections) != 1:
        unsupported()
    section_key, section = sections[0]
    if (not isinstance(section, yaml.MappingNode) or section.flow_style or not section.value or
            section.start_mark.line <= section_key.end_mark.line or section_key.start_mark.column != 0):
        unsupported()
    edits, missing = [], []
    indent = section.value[0][0].start_mark.column
    changes = {'group_policy': 'allowlist', 'group_allow_from': sorted(groups)}
    for name, value in changes.items():
        old = [(key, node) for key, node in section.value if key.value == name]
        encoded = json.dumps(value)
        if not old:
            missing.append(f'{" " * indent}{name}: {encoded}\n')
            continue
        if len(old) != 1:
            unsupported()
        key, node = old[0]
        colon = key.end_mark.index
        start = node.start_mark.index
        end = node.end_mark.index
        if isinstance(node, yaml.SequenceNode) and not node.flow_style and node.value:
            if not all(isinstance(item, yaml.ScalarNode) for item in node.value):
                unsupported()
            end = node.value[-1].end_mark.index
        elif not isinstance(node, (yaml.SequenceNode, yaml.ScalarNode)):
            unsupported()
        if (text[colon:colon + 1] != ':' or start <= colon or end < start or
                text[colon + 1:start].strip() or
                '#' in text[colon + 1:end]):
            unsupported()
        edits.append((colon + 1, end, ' ' + encoded))
    if missing:
        start = section.start_mark.index - indent
        edits.append((start, start, ''.join(missing)))
    for start, end, replacement in sorted(edits, reverse=True):
        text = text[:start] + replacement + text[end:]
    expected = dict(config, whatsapp=dict(config['whatsapp'], **changes))
    result = text.encode('utf-8')
    if len(result) > MAX_CONFIG_BYTES or load_yaml(result) != expected:
        unsupported()
    return result


class NativeGroupRules:
    def __init__(self, observer, pins=None):
        self.observer = observer
        self.pins = GROUP_GATE_PINS if pins is None else pins

    def read(self):
        native, rules, _, _ = self.current()
        return native, rules

    def current(self):
        native, raw, config, env, gateway, started = self.observer.observe(edits_enabled=True)
        try:
            groups = self.editable_groups(raw, config, env, gateway, started)
        except (BrokerError, OSError, ValueError, TypeError, AttributeError, ImportError):
            return native, None, raw, config
        mode = env[GROUP_POLICY_ENV]
        revision = hashlib.sha256(raw + b'\0' + mode.encode() + b'\0' + ','.join(groups).encode()).hexdigest()
        return native, dict(revision=revision, group_ids=groups), raw, config

    def editable_groups(self, raw, config, env, gateway, started):
        for path, checksum in self.pins.items():
            content, modified = read_regular(self.observer.source / path, 2 * 1024 * 1024)
            if hashlib.sha256(content).hexdigest() != checksum or modified > started:
                unsupported()
        section = config['whatsapp']
        for nested in (config.get('platforms', {}), config.get('gateway', {}).get('platforms', {})):
            if isinstance(nested, dict) and 'whatsapp' in nested:
                unsupported()
        mode = env.get(GROUP_POLICY_ENV)
        if mode not in ('open', 'allowlist', 'disabled', 'pairing') or 'groupAllowFrom' in section:
            unsupported()
        groups = sorted(values(env.get('WHATSAPP_GROUP_ALLOWED_USERS', '')))
        if (len(groups) > MAX_GROUPS or not all(group_id(value) for value in groups) or
                'group_policy' in section and section['group_policy'] != mode or
                'group_allow_from' in section and values(section['group_allow_from']) != set(groups)):
            unsupported()
        if mode != 'allowlist':
            # Env policy beats YAML. Do not replace an operator's explicit override or
            # silently reactivate entries which do not currently grant group access.
            if groups or self.observer.environment(gateway, {GROUP_POLICY_ENV}).get(GROUP_POLICY_ENV):
                unsupported()
            dotenv = self.observer.home / '.env'
            if dotenv.exists() or dotenv.is_symlink():
                raw_env, modified = read_regular(dotenv, 1024 * 1024, self.observer.uid)
                explicit_policy = re.search(
                    rb'(?m)^\s*(?:export\s+)?[\x27\x22]?WHATSAPP_GROUP_POLICY[\x27\x22]?\s*(?:=|$)', raw_env)
                if modified > started or explicit_policy:
                    unsupported()
        path = self.observer.home / 'config.yaml'
        if not os.access(path.parent, os.W_OK) or path.stat().st_nlink != 1:
            unsupported()
        group_config(raw, config, groups)
        return groups

    def change(self, body):
        validate_group_change(body)
        native, rules, raw, config = self.current()
        if rules is None:
            unsupported()
        if body['revision'] != rules['revision']:
            raise BrokerError('policy_revision_conflict', 409)
        restricted = native['groups_access'] == 'allowlist'
        if not restricted and (body['action'] != 'allow' or not body['restrict_groups']):
            unsupported()
        groups = set(rules['group_ids'])
        target = body['group_id']
        if restricted and (target in groups) == (body['action'] == 'allow'):
            return 'applied'
        if body['action'] == 'allow':
            groups.add(target)
        else:
            groups.discard(target)
        if len(groups) > MAX_GROUPS:
            raise BrokerError('invalid_change', 400)
        path = self.observer.home / 'config.yaml'
        candidate = group_config(raw, config, groups)
        fd, tmp = tempfile.mkstemp(prefix='.whatsapp-groups-', dir=path.parent)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(candidate)
                os.fchmod(stream.fileno(), stat.S_IMODE(path.stat().st_mode))
                stream.flush()
                os.fsync(stream.fileno())
            current, _ = read_regular(path, MAX_CONFIG_BYTES, self.observer.uid)
            if current != raw:
                raise BrokerError('policy_revision_conflict', 409)
            os.replace(tmp, path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            Path(tmp).unlink(missing_ok=True)
        return 'pending_restart'
