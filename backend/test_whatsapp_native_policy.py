from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from backend.operations import BrokerError
from backend.whatsapp_native_policy import NativePolicyObservation, load_yaml
from backend.whatsapp_native_contacts import CONTACT_GATE_PINS, NativeContactRules
from backend.whatsapp_native_groups import GROUP_GATE_PINS, NativeGroupRules


class NativeGatePinTests(unittest.TestCase):
    def test_native_gate_pins_are_complete_sha256_digests(self):
        for file, checksum in (GROUP_GATE_PINS | CONTACT_GATE_PINS).items():
            with self.subTest(file=file):
                self.assertRegex(checksum, r'^[0-9a-f]{64}$')


class NativeObservationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.home, self.source, self.proc = (self.root / name for name in ('home', 'source', 'proc'))
        for path in (self.home, self.source, self.proc): path.mkdir()
        self.node = self.root / 'node'; self.node.write_bytes(b'fixture executable identity')
        self.session = self.home / 'platforms/whatsapp/session'
        self.now = 1000010
        (self.proc / 'stat').write_text('btime 1000000\n')
        for pid, parent in ((100, 1), (101, 100)):
            path = self.proc / str(pid); path.mkdir()
            (path / 'stat').write_text(str(pid) + ' (fixture process) ' + ' '.join(['S', str(parent)] + ['0'] * 17 + ['100']))
        bridge = self.proc / '101'
        args = [str(self.node), str(self.source / 'scripts/whatsapp-bridge/bridge.js'), '--port', '3000',
                '--session', str(self.session), '--mode', 'bot']
        (bridge / 'cmdline').write_bytes(b'\0'.join(x.encode() for x in args) + b'\0')
        (bridge / 'exe').symlink_to(self.node)
        self.env = dict(HERMES_HOME=str(self.home), WHATSAPP_MODE='bot', WHATSAPP_DM_POLICY='pairing',
            WHATSAPP_GROUP_POLICY='open', WHATSAPP_ALLOW_ALL_USERS='true', WHATSAPP_ALLOWED_USERS='*',
            WHATSAPP_FORWARD_OWNER_MESSAGES='true', WHATSAPP_REQUIRE_MENTION='false', SECRET_CREDENTIAL='NEVER_RETURN')
        self.write_env()
        self.config = dict(whatsapp=dict(require_mention=True, mention_patterns=[], observe_unmentioned_groups=True),
                           platform_toolsets={'whatsapp': ['hermes-whatsapp', 'test-connector']})
        self.write_config()
        state = dict(pid=100, gateway_state='running', updated_at=datetime.fromtimestamp(self.now, timezone.utc).isoformat(),
                     platforms={'whatsapp': {'state': 'connected'}})
        p = self.home / 'gateway_state.json'; p.write_text(json.dumps(state)); p.chmod(0o600)
        p = self.source / 'scripts/whatsapp-bridge/bridge.js'; p.parent.mkdir(parents=True)
        p.write_text('audited fixture'); os.utime(p, (1000000, 1000000))
        self.pins = {'scripts/whatsapp-bridge/bridge.js': hashlib.sha256(p.read_bytes()).hexdigest()}
        self.reader = NativePolicyObservation(self.home, self.source, self.node, self.session,
            uid=os.getuid(), proc=self.proc, clock=lambda: self.now, pins=self.pins)

    def write_env(self):
        (self.proc / '101/environ').write_bytes(b'\0'.join((key + '=' + value).encode() for key, value in self.env.items()) + b'\0')

    def write_config(self):
        p = self.home / 'config.yaml'; p.write_text(json.dumps(self.config)); p.chmod(0o600)
        os.utime(p, (1000000, 1000000))

    def test_reads_actual_child_policy_and_root_override_without_private_data(self):
        before = (self.home / 'config.yaml').read_bytes()
        value = self.reader.read()
        self.assertEqual(value['dm_access'], 'all')  # pairing label does not override real wildcard/allow-all.
        self.assertEqual(value['groups_access'], 'all')
        self.assertEqual(value['group_trigger'], 'mention_reply_command')  # YAML wins over env false.
        self.assertEqual(value['observe_unmentioned'], 'unverified')
        self.assertEqual(value['tools_access'], 'agent_tools')
        self.assertFalse(value['per_sender_roles'])
        self.assertEqual(before, (self.home / 'config.yaml').read_bytes())
        for private in ('NEVER_RETURN', str(self.home), str(self.session), 'SECRET_CREDENTIAL'):
            self.assertNotIn(private, json.dumps(value))

    def test_source_drift_and_post_start_config_changes_cannot_claim_current_rules(self):
        p = self.source / 'scripts/whatsapp-bridge/bridge.js'; p.write_text('unreviewed code')
        with self.assertRaises(BrokerError): self.reader.read()
        p.write_text('audited fixture'); os.utime(p, (1000000, 1000000))
        os.utime(self.home / 'config.yaml', (self.now, self.now))
        with patch('backend.whatsapp_native_policy.load_yaml') as parse:
            self.assert_error('policy_native_pending_restart', self.reader.read)
            parse.assert_not_called()

    def test_foreign_home_bridge_executable_and_parent_do_not_select_another_gateway(self):
        self.env['HERMES_HOME'] = '/other/home'; self.write_env()
        with self.assertRaises(BrokerError): self.reader.read()
        self.env['HERMES_HOME'] = str(self.home); self.write_env()
        (self.proc / '101/exe').unlink(); (self.proc / '101/exe').symlink_to(self.root / 'other-node')
        with self.assertRaises(BrokerError): self.reader.read()

    def test_disabled_group_policy_is_never_made_open_by_a_wildcard(self):
        self.env.update(WHATSAPP_GROUP_POLICY='disabled', WHATSAPP_GROUP_ALLOWED_USERS='*'); self.write_env()
        self.assertEqual(self.reader.read()['groups_access'], 'blocked')

    def test_pairing_groups_are_blocked_and_unknown_policy_does_not_adopt_wildcard(self):
        self.env.update(WHATSAPP_GROUP_POLICY='pairing', WHATSAPP_GROUP_ALLOWED_USERS='12345@g.us'); self.write_env()
        self.assertEqual(self.reader.read()['groups_access'], 'blocked')
        self.env.update(WHATSAPP_GROUP_POLICY='unknown', WHATSAPP_GROUP_ALLOWED_USERS='*'); self.write_env()
        self.assertEqual(self.reader.read()['groups_access'], 'unknown')

    def test_missing_pattern_setting_does_not_hide_native_environment_fallback(self):
        self.config['whatsapp'].pop('mention_patterns'); self.write_config()
        self.env['WHATSAPP_MENTION_PATTERNS'] = 'Steve'; self.write_env()
        self.assertEqual(self.reader.read()['group_trigger'], 'unknown')

    def test_unreviewed_layout_and_user_command_overrides_are_not_presented_as_no_roles(self):
        for change in ({'extra': {'require_mention': False}}, {'user_allowed_commands': {'private': ['all']}}):
            self.config['whatsapp'].update(change); self.write_config()
            with self.assertRaises(BrokerError): self.reader.read()
            for key in change: self.config['whatsapp'].pop(key)

    def test_live_reaction_file_reports_only_valid_group_count(self):
        path = self.home / 'whatsapp/addressed-reactions.json'; path.parent.mkdir()
        data = dict(version=1, profileHome=str(self.home), groupIds=['12345@g.us'])
        path.write_text(json.dumps(data)); path.chmod(0o600)
        result = self.reader.read(); self.assertEqual((result['reaction'], result['reaction_groups']), ('selected_groups', 1))
        self.assertNotIn('12345@g.us', json.dumps(result))
        data['profileHome'] = '/another/home'; path.write_text(json.dumps(data))
        self.assertEqual(self.reader.read()['reaction'], 'disabled')

    def test_pid_identity_change_during_read_invalidates_observation(self):
        original = self.reader.project
        def raced(*args):
            result = original(*args)
            p = self.proc / '101/stat'; p.write_text(p.read_text().rsplit(' ', 1)[0] + ' 999')
            return result
        with patch.object(self.reader, 'project', side_effect=raced):
            with self.assertRaises(BrokerError): self.reader.read()

    def group_rules_fixture(self):
        self.session.mkdir(parents=True)
        credential = self.session / 'creds.json'
        credential.write_bytes(b'unchanged session fixture')
        (self.proc / '100/environ').write_bytes(b'HERMES_HOME=' + str(self.home).encode() + b'\0')
        path = self.home / 'config.yaml'
        path.write_text('# kept\nwhatsapp:\n  require_mention: true # kept too\n  mention_patterns: []\n'
                        'platform_toolsets:\n  whatsapp: [hermes-whatsapp]\n')
        os.utime(path, (1000000, 1000000))
        return path, credential, NativeGroupRules(self.reader, pins={})

    def assert_error(self, code, invoke, *args):
        with self.assertRaises(BrokerError) as error:
            invoke(*args)
        self.assertEqual(error.exception.code, code)

    def simulate_gateway_reload(self, path, ids):
        self.env.update(WHATSAPP_GROUP_POLICY='allowlist', WHATSAPP_GROUP_ALLOWED_USERS=','.join(ids))
        self.write_env()
        for pid in ('100', '101'):
            process = self.proc / pid / 'stat'
            process.write_text(process.read_text().rsplit(' ', 1)[0] + ' 500')
        # Process times and config mtime are synthetic. No gateway or socket is started.
        os.utime(path, (1000001, 1000001))

    def test_stage_reread_and_revoke_the_native_group_while_preserving_auth(self):
        path, credential, service = self.group_rules_fixture()
        original = load_yaml(path.read_bytes())
        native, rules = service.read()
        self.assertEqual(native['groups_access'], 'all')
        self.assertEqual(rules['group_ids'], [])
        group = '120363001234567890@g.us'
        allow = dict(revision=rules['revision'], group_id=group, action='allow', restrict_groups=True)
        self.assert_error('policy_native_groups_unsupported', service.change, dict(allow, restrict_groups=False))
        self.assertEqual(service.change(allow), 'pending_restart')
        self.assertIn('# kept', path.read_text())
        self.assertIn('require_mention: true # kept too', path.read_text())
        self.assertEqual(load_yaml(path.read_bytes()), dict(original, whatsapp=dict(
            original['whatsapp'], group_policy='allowlist', group_allow_from=[group])))
        self.assert_error('policy_native_pending_restart', service.read)
        self.assert_error('policy_native_pending_restart', service.change, allow)
        self.simulate_gateway_reload(path, [group])
        native, rules = service.read()
        self.assertEqual((native['groups_access'], native['allowed_groups'], rules['group_ids']), ('allowlist', 1, [group]))
        self.assertEqual(native['dm_access'], 'all')
        self.assertEqual(native['group_trigger'], 'mention_reply_command')
        self.assert_error('policy_revision_conflict', service.change, allow)
        self.assertEqual(service.change(dict(allow, revision=rules['revision'], restrict_groups=False)), 'applied')
        revoke = dict(revision=rules['revision'], group_id=group, action='revoke', restrict_groups=False)
        self.assertEqual(service.change(revoke), 'pending_restart')
        self.assert_error('policy_native_pending_restart', service.read)
        self.simulate_gateway_reload(path, [])
        native, rules = service.read()
        self.assertEqual((native['groups_access'], native['allowed_groups'], rules['group_ids']), ('allowlist', 0, []))
        self.assertEqual(credential.read_bytes(), b'unchanged session fixture')
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_no_edit_when_policy_is_explicit_in_dotenv_or_other_configuration_layout(self):
        path, _, service = self.group_rules_fixture()
        dotenv = self.home / '.env'
        dotenv.write_bytes(b'export WHATSAPP_GROUP_POLICY = open\nOTHER_SECRET=untouched\n')
        dotenv.chmod(0o600)
        os.utime(dotenv, (1000000, 1000000))
        self.assertEqual(service.read()[1], None)
        self.assertEqual(dotenv.read_bytes(), b'export WHATSAPP_GROUP_POLICY = open\nOTHER_SECRET=untouched\n')
        dotenv.unlink()
        with path.open('a') as stream:
            stream.write('platforms:\n  whatsapp:\n    enabled: true\n')
        os.utime(path, (1000000, 1000000))
        self.assertEqual(service.read()[1], None)

    def test_revoke_preserves_independent_group_and_rejects_unsupported_bridge(self):
        path, _, service = self.group_rules_fixture()
        first, second = '120363001234567890@g.us', '120363001234567891@g.us'
        with path.open('a') as stream:
            # A later section exercises editing an existing block list before another key.
            stream.write('whatsapp_extra_fixture: true\n')
        text = path.read_text().replace('  mention_patterns: []\n', f'  group_policy: allowlist\n'
            f'  group_allow_from:\n    - {first}\n    - {second}\n  mention_patterns: []\n')
        path.write_text(text)
        self.simulate_gateway_reload(path, [first, second])
        _, rules = service.read()
        self.assertEqual(rules['group_ids'], [first, second])
        incompatible = NativeGroupRules(self.reader, pins={'scripts/whatsapp-bridge/bridge.js': 'wrong'})
        self.assertEqual(incompatible.read()[1], None)
        self.assertEqual(service.change(dict(revision=rules['revision'], group_id=first,
                                            action='revoke', restrict_groups=False)), 'pending_restart')
        self.simulate_gateway_reload(path, [second])
        self.assertEqual(service.read()[1]['group_ids'], [second])
        self.assertTrue(load_yaml(path.read_bytes())['whatsapp_extra_fixture'])

    def contact_rules_fixture(self, *, group_policy='disabled', allow_all=False, edits_enabled=True):
        path, credential, group_rules = self.group_rules_fixture()
        self.env = {key: value for key, value in self.env.items() if key != 'WHATSAPP_ALLOW_ALL_USERS'}
        self.env.update(WHATSAPP_DM_POLICY='allowlist', WHATSAPP_ALLOWED_USERS='5511999990001',
                        WHATSAPP_GROUP_POLICY=group_policy, WHATSAPP_GROUP_ALLOWED_USERS='120363001234567890@g.us')
        if allow_all:
            self.env['WHATSAPP_ALLOW_ALL_USERS'] = 'true'
            dotenv = self.home / '.env'
            dotenv.write_text('WHATSAPP_ALLOW_ALL_USERS="true" # independent group authorization\n')
            dotenv.chmod(0o600)
            os.utime(dotenv, (1000000, 1000000))
        self.write_env()
        path.write_text(path.read_text().replace('whatsapp:\n', 'whatsapp:\n'
            '  dm_policy: allowlist # keep mode\n'
            '  allow_from: ["5511999990001"]\n'
            f'  group_policy: {group_policy}\n'
            '  group_allow_from: ["120363001234567890@g.us"]\n', 1))
        os.utime(path, (1000000, 1000000))
        service = NativeContactRules(self.reader, pins={}, managed_home=self.root / 'managed',
                                     edits_enabled=edits_enabled)
        return path, credential, service, group_rules

    def contact_snapshot(self, service):
        return service.current(self.reader.observe())[0]

    def reload_contacts(self, path, entries):
        self.env['WHATSAPP_ALLOWED_USERS'] = ','.join(entries)
        self.write_env()
        for pid in ('100', '101'):
            process = self.proc / pid / 'stat'
            process.write_text(process.read_text().rsplit(' ', 1)[0] + ' 500')
        os.utime(path, (1000001, 1000001))

    def test_owner_selects_one_number_and_rereads_after_reload_before_revocation(self):
        path, credential, service, group_rules = self.contact_rules_fixture(group_policy='allowlist', allow_all=True)
        original = load_yaml(path.read_bytes())
        initial = self.contact_snapshot(service)
        self.assertEqual(initial['phone_numbers'], ['+5511999990001'])
        self.assertEqual(initial['state'], 'editable')
        body = dict(revision=initial['revision'], phone_number='+5511999990002', action='allow')
        self.assertEqual(service.change(body), 'pending_restart')
        self.assert_error('policy_native_pending_restart', self.contact_snapshot, service)
        self.reload_contacts(path, ['5511999990001', '+5511999990002'])
        applied = self.contact_snapshot(service)
        self.assertEqual(applied['phone_numbers'], ['+5511999990001', '+5511999990002'])
        self.assertNotIn('+5511999990003', applied['phone_numbers'])
        self.assert_error('policy_revision_conflict', service.change, body)
        self.assertEqual(service.change(dict(body, revision=applied['revision'])), 'applied')
        self.assertEqual(service.change(dict(body, revision=applied['revision'], action='revoke')), 'pending_restart')
        self.reload_contacts(path, ['5511999990001'])
        self.assertEqual(self.contact_snapshot(service)['phone_numbers'], initial['phone_numbers'])
        self.assertEqual(load_yaml(path.read_bytes()), original)
        self.assertEqual(group_rules.read()[1]['group_ids'], ['120363001234567890@g.us'])
        self.assertEqual(credential.read_bytes(), b'unchanged session fixture')

    def test_revoking_the_last_number_keeps_native_allowlist_and_does_not_enable_pairing(self):
        path, _, service, _ = self.contact_rules_fixture()
        rule = self.contact_snapshot(service)
        self.assertEqual(service.change(dict(revision=rule['revision'], phone_number='+5511999990001',
                                            action='revoke')), 'pending_restart')
        self.reload_contacts(path, [])
        self.assertEqual(self.reader.read()['dm_access'], 'allowlist')
        self.assertEqual(self.contact_snapshot(service)['phone_numbers'], [])

    def test_group_sender_dependency_and_other_native_dm_modes_keep_original_bytes(self):
        path, _, service, _ = self.contact_rules_fixture(group_policy='allowlist')
        before = path.read_bytes()
        self.assertEqual(self.contact_snapshot(service), dict(state='groups_depend_on_contacts', revision=None,
                                                              phone_numbers=['+5511999990001']))
        body = dict(revision='a' * 64, phone_number='+5511999990002', action='allow')
        self.assert_error('policy_native_contacts_unsupported', service.change, body)
        for policy, state in (('open', 'policy_open'), ('pairing', 'policy_pairing'),
                              ('disabled', 'policy_disabled'), ('different', 'unverified')):
            with self.subTest(policy=policy):
                self.env.update(WHATSAPP_DM_POLICY=policy, WHATSAPP_ALLOWED_USERS='*')
                self.write_env()
                self.assertEqual(self.contact_snapshot(service), dict(state=state))
                self.assert_error('policy_native_contacts_unsupported', service.change, body)
        self.env.update(WHATSAPP_DM_POLICY='allowlist', WHATSAPP_ALLOWED_USERS='*')
        self.write_env()
        self.assertEqual(self.contact_snapshot(service), dict(state='policy_open'))
        self.assertEqual(path.read_bytes(), before)

    def test_disabled_editing_can_still_explain_and_read_current_policy(self):
        path, _, service, _ = self.contact_rules_fixture(edits_enabled=False)
        original = path.read_bytes()
        self.assertEqual(self.contact_snapshot(service), dict(state='configuration_read_only', revision=None,
                                                               phone_numbers=['+5511999990001']))
        self.env.update(WHATSAPP_DM_POLICY='pairing', WHATSAPP_ALLOWED_USERS='*')
        self.write_env()
        self.assertEqual(self.contact_snapshot(service), {'state': 'policy_pairing'})
        self.assert_error('policy_native_contacts_unsupported', service.change,
                          dict(revision='a' * 64, phone_number='+5511999990002', action='allow'))
        self.assertEqual(path.read_bytes(), original)

    def test_explicit_override_and_mismatched_child_fail_closed(self):
        path, _, service, _ = self.contact_rules_fixture()
        before = path.read_bytes()
        dotenv = self.home / '.env'
        dotenv.write_bytes(b"\xef\xbb\xbfexport 'WHATSAPP_ALLOWED_USERS' = '5511999990001'\n")
        dotenv.chmod(0o600)
        os.utime(dotenv, (1000000, 1000000))
        self.assertEqual(self.contact_snapshot(service), dict(state='unverified'))
        dotenv.unlink()
        self.env['WHATSAPP_ALLOWED_USERS'] = '5511999990099'
        self.write_env()
        self.assertEqual(self.contact_snapshot(service), dict(state='unverified'))
        self.assertEqual(path.read_bytes(), before)

    def test_known_linked_alias_cannot_be_added_as_another_number_or_misreported_as_revoked(self):
        path, _, service, _ = self.contact_rules_fixture()
        before = path.read_bytes()
        mapped = self.session / 'lid-mapping-5511999990001_reverse.json'
        mapped.write_text('"5511999990002"')
        mapped.chmod(0o600)
        rule = self.contact_snapshot(service)
        for action in ('allow', 'revoke'):
            self.assert_error('policy_native_contacts_unsupported', service.change,
                              dict(revision=rule['revision'], phone_number='+5511999990002', action=action))
        self.assertEqual(path.read_bytes(), before)


if __name__ == '__main__': unittest.main()
