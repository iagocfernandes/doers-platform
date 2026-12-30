"""Edit the original Steve's native group intake configuration, pending gateway reload."""
import hashlib
import os
import re

from backend.operations import BrokerError
from backend.whatsapp_native_config import MAX_CONFIG_BYTES, edit_whatsapp_config, write_whatsapp_config
from backend.whatsapp_native_policy import CURRENT, LEGACY, PINS_108, read_regular, values

GROUP_JID = re.compile(r'[0-9]{5,30}(?:-[0-9]{1,20})?@g\.us')
REVISION = re.compile(r'[a-f0-9]{64}')
MAX_GROUPS = 100
GROUP_POLICY_ENV = 'WHATSAPP_GROUP_POLICY'
GROUP_GATE_PINS = {
    'gateway/platforms/_shared.py': '9c615a6cee35504c622612702854ffd8b4525d758b1ba7e1ba971b6ffb94880f',
    'scripts/whatsapp-bridge/allowlist.js': 'ac7b015ddbb2bfdfcb652d3c414dc626edcf62691740513916c5252a3487f27e',
}
# The 1.0.8 sets repeat the policy pins, so files of two releases are never accepted together.
GROUP_GATE_PINS_108 = {
    **PINS_108,
    'gateway/platforms/_shared.py': '9009a10d6e5e614cc6a8048c4348f92d356e829cb4be274dc9d307cbf7f4d0e7',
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
    return edit_whatsapp_config(raw, config,
        {'group_policy': 'allowlist', 'group_allow_from': sorted(groups)}, unsupported)

class NativeGroupRules:
    def __init__(self, observer, pins=None):
        self.observer = observer
        self.releases = {LEGACY: GROUP_GATE_PINS, CURRENT: GROUP_GATE_PINS_108} if pins is None else {LEGACY: pins}

    def read(self):
        native, rules, _, _ = self.current()
        return native, rules

    def current(self, observation=None):
        if observation is None:
            observation = self.observer.observe()
        native, raw, config, env, gateway, started = observation
        try:
            groups = self.editable_groups(raw, config, env, gateway, started)
        except (BrokerError, OSError, ValueError, TypeError, AttributeError, ImportError):
            return native, None, raw, config
        mode = env[GROUP_POLICY_ENV]
        revision = hashlib.sha256(raw + b'\0' + mode.encode() + b'\0' + ','.join(groups).encode()).hexdigest()
        return native, dict(revision=revision, group_ids=groups), raw, config

    def editable_groups(self, raw, config, env, gateway, started):
        self.observer.reviewed(self.releases, started)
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
        write_whatsapp_config(path, raw, candidate, self.observer.uid, '.whatsapp-groups-')
        return 'pending_restart'
