"""Read and edit the original Steve's strict native WhatsApp DM allowlist."""
import hashlib
import json
import os
from pathlib import Path
import re

from backend.operations import BrokerError
from backend.whatsapp_account import verified_number
from backend.whatsapp_native_config import MAX_CONFIG_BYTES, edit_whatsapp_config, write_whatsapp_config
from backend.whatsapp_native_groups import GROUP_GATE_PINS, GROUP_GATE_PINS_108, REVISION
from backend.whatsapp_native_policy import CURRENT, LEGACY, OPT_IN, read_regular, values

MAX_CONTACTS = 100
CONTACT_GATE_PINS = {
    **GROUP_GATE_PINS,
    'gateway/pairing.py': '478a22b66cca6f48f23c9c0a7bcbd731bd21ac25d25af54315732051d747790a',
    'gateway/whatsapp_identity.py': '6fd25a90f0b7d8a5544712376f4357fea71ea770537cee26ff26cad446e94072',
    'plugins/platforms/whatsapp/gateway_env.py': 'b226c99b88ff78a0a2da1277c2a76b992b28ebcb0bfcf2a2cbbc81867c73493e',
}
CONTACT_GATE_PINS_108 = {
    **GROUP_GATE_PINS_108,
    'gateway/pairing.py': '19a46efad0e268d81ee14617ebd41559123c47d3001b52929c9c6624b5a5a3e1',
    'gateway/whatsapp_identity.py': '0265fce071a739a46a6608ad64d06bcdedb2880dc73944e2e5560364d0145cc2',
    'plugins/platforms/whatsapp/gateway_env.py': 'b226c99b88ff78a0a2da1277c2a76b992b28ebcb0bfcf2a2cbbc81867c73493e',
}
LIST_ENV = frozenset(('WHATSAPP_ALLOWED_USERS', 'WHATSAPP_ALLOW_FROM'))
POLICY_CARRIERS = LIST_ENV | {
    'WHATSAPP_DM_POLICY', 'GATEWAY_ALLOWED_USERS', 'HERMES_CONFIG_BACKEND', 'HERMES_MANAGED_DIR',
}
NATIVE_PHONE = re.compile(r'\+?([1-9][0-9]{6,14})(?::[0-9]+(?=@))?(?:@s\.whatsapp\.net)?')
ALIAS = re.compile(r'[0-9]{1,30}')
READ_ONLY_STATES = frozenset(('groups_depend_on_contacts', 'configuration_read_only'))
UNAVAILABLE_STATES = frozenset(('policy_open', 'policy_pairing', 'policy_disabled', 'unverified'))
ALLOW_ALL_ENV = 'WHATSAPP_ALLOW_ALL_USERS'
ENV_DECLARATION = r"(?im)^[^\S\n]*(?:export[^\S\n]+)?['\"]?(?:{})['\"]?[^\S\n]*(?:=|$)"


def validate_contact_change(body):
    if (not isinstance(body, dict) or set(body) != {'revision', 'phone_number', 'action'} or
            not isinstance(body['revision'], str) or not REVISION.fullmatch(body['revision']) or
            verified_number(body['phone_number']) is None or body['action'] not in ('allow', 'revoke')):
        raise BrokerError('invalid_change', 400)
    return body


def unsupported():
    raise BrokerError('policy_native_contacts_unsupported', 409)


def phone_entries(raw):
    entries = {}
    for entry in values(raw):
        match = NATIVE_PHONE.fullmatch(entry)
        if not match or '+' + match[1] in entries:
            unsupported()
        entries['+' + match[1]] = entry
    if len(entries) > MAX_CONTACTS:
        unsupported()
    return entries


def absent(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


class NativeContactRules:
    def __init__(self, observer, pins=None, managed_home='/etc/hermes', *, edits_enabled=False, release=LEGACY):
        self.observer = observer
        self.releases = {LEGACY: CONTACT_GATE_PINS, CURRENT: CONTACT_GATE_PINS_108} if pins is None else {release: pins}
        self.managed_home = Path(managed_home)
        self.edits_enabled = edits_enabled

    def current(self, observation):
        policy = observation[3].get('WHATSAPP_DM_POLICY')
        if policy == 'allowlist' and observation[0]['dm_access'] == 'all':
            return dict(state='policy_open'), None
        if policy in ('open', 'pairing', 'disabled'):
            return dict(state='policy_' + policy), None
        try:
            return self.confirmed_list(observation)
        except (BrokerError, OSError, ValueError, TypeError, AttributeError, ImportError):
            return dict(state='unverified'), None

    def confirmed_list(self, observation):
        native, raw, config, env, gateway, started = observation
        if native['dm_access'] != 'allowlist':
            unsupported()
        release = self.observer.reviewed(self.releases, started)
        section = config['whatsapp']
        for nested in (config.get('platforms', {}), config.get('gateway', {}).get('platforms', {})):
            if isinstance(nested, dict) and 'whatsapp' in nested:
                unsupported()
        entries = phone_entries(env.get('WHATSAPP_ALLOWED_USERS', ''))
        if (section.get('dm_policy') != 'allowlist' or 'allowFrom' in section or
                'allow_from' not in section or phone_entries(section['allow_from']) != entries):
            unsupported()
        launch = self.observer.environment(gateway, POLICY_CARRIERS | {'WHATSAPP_ALLOW_ALL_USERS'})
        if (any(launch.get(key) for key in POLICY_CARRIERS) or config.get('secrets') or
                not absent(self.managed_home / 'config.yaml')):
            unsupported()
        declaration = re.compile(ENV_DECLARATION.format('|'.join(sorted(POLICY_CARRIERS))))
        allow_all_mark = re.compile(ENV_DECLARATION.format(ALLOW_ALL_ENV))
        literal_true = re.compile(r"""(?ix)[^\S\n]*(?:true|1|yes|'(?:true|1|yes)'|"(?:true|1|yes)")[^\S\n]*(?:\#.*)?$""")
        inherited_allow_all = launch.get(ALLOW_ALL_ENV, '').strip().lower()
        scoped_allow_all = False
        consistent_allow_all = not inherited_allow_all or inherited_allow_all in OPT_IN
        for path in (self.observer.home / '.env', self.observer.home / '.op.env',
                     self.observer.code() / '.env', self.managed_home / '.env'):
            if absent(path):
                continue
            content, modified = read_regular(path, MAX_CONFIG_BYTES)
            text = content.decode('utf-8-sig')
            if modified > started or declaration.search(text):
                unsupported()
            for line in text.splitlines():
                match = allow_all_mark.match(line)
                if match:
                    opted_in = literal_true.fullmatch(line[match.end():]) is not None
                    consistent_allow_all &= opted_in
                    scoped_allow_all |= opted_in and path in (self.observer.home / '.env', self.managed_home / '.env')
        groups_independent = (native['groups_access'] == 'blocked' or scoped_allow_all and
            consistent_allow_all and
            # Since 1.0 the bridge is not told about this opt-in; the profile's own files decide it.
            (release != LEGACY or env.get(ALLOW_ALL_ENV, '').strip().lower() in OPT_IN))
        aliases = set()
        for phone in entries:
            related = self.aliases(phone)
            if aliases & related:
                unsupported()
            aliases.update(related)
        path = self.observer.home / 'config.yaml'
        revision = None
        state = 'configuration_read_only' if groups_independent else 'groups_depend_on_contacts'
        if self.edits_enabled and groups_independent and os.access(path.parent, os.W_OK) and path.stat().st_nlink == 1:
            try:
                self.render(raw, config, entries)
            except BrokerError:
                pass
            else:
                # A different live policy/launch or changed linked-ID mappings can invalidate the selection.
                evidence = json.dumps([sorted(env.items()), sorted(launch.items()), sorted(aliases)],
                                      separators=(',', ':')).encode()
                revision = hashlib.sha256(raw + b'\0' + evidence).hexdigest()
                state = 'editable'
        return dict(state=state, revision=revision, phone_numbers=sorted(entries)), (entries, aliases)

    def aliases(self, phone):
        # Hermes/Baileys compare both a phone number and its linked identifiers.
        # Check only their mapping files, bounded and scoped to the observed session.
        sessions = {Path(self.observer.session), self.observer.home / 'whatsapp/session',
                    self.observer.home / 'platforms/whatsapp/session'}
        pending = [phone[1:]]
        known = set()
        while pending:
            identifier = pending.pop()
            if identifier in known:
                continue
            if len(known) >= 8:
                unsupported()
            known.add(identifier)
            for session in sessions:
                for suffix in ('', '_reverse'):
                    path = session / f'lid-mapping-{identifier}{suffix}.json'
                    if absent(path):
                        continue
                    content, _ = read_regular(path, 256, self.observer.uid)
                    target = json.loads(content.decode('utf-8-sig'))
                    if not isinstance(target, str) or not ALIAS.fullmatch(target):
                        unsupported()
                    if target not in known:
                        pending.append(target)
        return known

    @staticmethod
    def render(raw, config, entries):
        return edit_whatsapp_config(raw, config, {'allow_from': [entries[phone] for phone in sorted(entries)]}, unsupported)

    def change(self, body):
        validate_contact_change(body)
        if not self.edits_enabled:
            unsupported()
        observation = self.observer.observe()
        rules, details = self.current(observation)
        if rules['state'] != 'editable':
            unsupported()
        if rules['revision'] != body['revision']:
            raise BrokerError('policy_revision_conflict', 409)
        target, allow = body['phone_number'], body['action'] == 'allow'
        entries, aliases = details
        if target not in entries and self.aliases(target) & aliases:
            unsupported()
        if (target in entries) == allow:
            return 'applied'
        if allow:
            if len(entries) >= MAX_CONTACTS:
                raise BrokerError('invalid_change', 400)
            entries[target] = target
        else:
            del entries[target]
        _, raw, config, _, _, _ = observation
        candidate = self.render(raw, config, entries)
        write_whatsapp_config(self.observer.home / 'config.yaml', raw, candidate, self.observer.uid,
                              '.whatsapp-contacts-')
        return 'pending_restart'
