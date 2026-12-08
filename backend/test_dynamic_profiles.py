"""Newly created profiles are usable immediately, without reusing old identities."""
import unittest
from pathlib import Path
import tempfile
from uuid import uuid4
from backend.office_actions import OfficeActions, NativeOfficeAPI
from backend.operations import BrokerError
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


class RuntimeCatalog:
    def __init__(self):
        self.ids = ['default']
        self.calls = []

    def request(self, operation, org, agent):
        self.calls.append((operation, org, agent))
        return {'profiles': list(self.ids), 'api_keys': {p: 'PRIVATE_NEW_KEY_' + p for p in self.ids if p != 'default'},
                'primary_profile_id': 'default'}


class DynamicProfilesTests(unittest.TestCase):
    def setUp(self):
        config = {'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A, 'profiles': ['default']}],
                  'api_keys': {'default': 'PRIVATE_ORIGINAL_KEY'}}
        self.office = OfficeActions(config, ':memory:')
        self.catalog = RuntimeCatalog()
        self.office.profile_controls = self.catalog

    def tearDown(self):
        self.office.db.close()

    def test_new_profile_is_immediately_available_for_work_and_chat(self):
        first = {'title': 'Original work', 'idempotency_key': str(uuid4())}
        self.office.request('office_work_create', ORG_A, AGENT_A, USER_A, body=first)
        self.catalog.ids.append('agent-new')
        work = self.office.request('office_work_create', ORG_A, AGENT_A, USER_A,
                                  body={'title': 'New work', 'assignee_profile_id': 'agent-new', 'idempotency_key': str(uuid4())})
        self.assertEqual(work['item']['assignee_profile_id'], 'agent-new')
        chat = self.office.request('office_create', ORG_A, AGENT_A, USER_A,
                                   body={'kind': 'chat', 'profile_ids': ['agent-new'], 'message': 'Hello', 'idempotency_key': str(uuid4())})
        self.assertEqual(chat['conversations'][0]['profile_ids'], ['agent-new'])
        self.assertNotIn('PRIVATE_', str(chat))
        self.assertEqual(self.office.native.keys['default'], 'PRIVATE_ORIGINAL_KEY')
        self.assertEqual(self.catalog.calls[-1], ('profiles_runtime', ORG_A, AGENT_A))

    def test_failed_refresh_keeps_existing_keys_and_cannot_authorize_unknown_profile(self):
        class Unavailable:
            def request(self, *args):
                raise BrokerError('broker_unavailable', 503)
        self.office.profile_controls = Unavailable()
        self.office.request('office_create', ORG_A, AGENT_A, USER_A,
                            body={'kind': 'chat', 'profile_ids': ['default'], 'message': 'Existing', 'idempotency_key': str(uuid4())})
        with self.assertRaises(BrokerError):
            self.office.request('office_create', ORG_A, AGENT_A, USER_A,
                                body={'kind': 'chat', 'profile_ids': ['forged'], 'message': 'No', 'idempotency_key': str(uuid4())})

    def test_panel_and_setup_route_only_to_server_resolved_primary_and_fail_closed(self):
        self.catalog.ids.append('agent-new')
        def runtime(operation, org, agent):
            self.catalog.calls.append((operation, org, agent))
            return {'profiles': list(self.catalog.ids), 'api_keys': {'agent-new': 'PRIVATE_NEW_KEY_agent-new'},
                    'primary_profile_id': 'agent-new'}
        self.catalog.request = runtime
        for purpose in ('panel_assistant', 'agent_setup'):
            result = self.office.request('office_create', ORG_A, AGENT_A, USER_A,
                body={'kind': 'chat', 'profile_ids': ['agent-new'], 'purpose': purpose,
                      'message': 'Ajude', 'idempotency_key': str(uuid4())})
            conversation = next(row for row in result['conversations'] if row['id'] == result['conversation_id'])
            self.assertEqual(conversation['profile_ids'], ['agent-new'])
            self.assertEqual(conversation['runs'][0]['profile_id'], 'agent-new')
            with self.assertRaises(BrokerError):
                self.office.request('office_create', ORG_A, AGENT_A, USER_A,
                    body={'kind': 'chat', 'profile_ids': ['default'], 'purpose': purpose,
                          'message': 'Falsificado', 'idempotency_key': str(uuid4())})
        self.office.profile_controls = type('Unavailable', (), {'request': lambda *_: (_ for _ in ()).throw(BrokerError('broker_unavailable', 503))})()
        with self.assertRaises(BrokerError) as caught:
            self.office.request('office_create', ORG_A, AGENT_A, USER_A,
                body={'kind': 'chat', 'profile_ids': ['agent-new'], 'purpose': 'panel_assistant',
                      'message': 'Sem confirmação', 'idempotency_key': str(uuid4())})
        self.assertEqual(caught.exception.code, 'profile_unavailable')

    def test_two_organizations_cannot_route_to_each_others_primary(self):
        config = {'bindings': [
            {'organization_id': ORG_A, 'agent_id': AGENT_A, 'profiles': ['default', 'agent-a']},
            {'organization_id': ORG_B, 'agent_id': AGENT_B, 'profiles': ['default', 'agent-b']}],
            'api_keys': {'default': 'PRIVATE_DEFAULT_KEY', 'agent-a': 'PRIVATE_AGENT_A_KEY',
                         'agent-b': 'PRIVATE_AGENT_B_KEY'}}
        with self.assertRaisesRegex(ValueError, 'dedicated'):
            OfficeActions(config, ':memory:')
        from backend.test_office_actions import FakeNative
        native = FakeNative()
        native.keys.update(config['api_keys'])
        office = OfficeActions(config, ':memory:', native=native)
        self.addCleanup(office.db.close)
        class ScopedCatalog:
            def request(self, operation, org, agent):
                profile = 'agent-a' if org == ORG_A else 'agent-b'
                return {'profiles': ['default', profile], 'api_keys': {profile: 'PRIVATE_KEY_FOR_' + profile},
                        'primary_profile_id': profile}
        office.profile_controls = ScopedCatalog()
        for org, agent, actor, profile in ((ORG_A, AGENT_A, USER_A, 'agent-a'),
                                            (ORG_B, AGENT_B, USER_B, 'agent-b')):
            created = office.request('office_create', org, agent, actor,
                body={'kind': 'chat', 'profile_ids': [profile], 'purpose': 'panel_assistant',
                      'message': 'Ajude', 'idempotency_key': str(uuid4())})
            self.assertEqual(created['conversations'][0]['runs'][0]['profile_id'], profile)
        with self.assertRaises(BrokerError):
            office.request('office_create', ORG_B, AGENT_B, USER_B,
                body={'kind': 'chat', 'profile_ids': ['agent-a'], 'purpose': 'panel_assistant',
                      'message': 'Cruze escopo', 'idempotency_key': str(uuid4())})

    def test_worker_sends_to_effective_profile_and_history_keeps_original_author(self):
        from backend.test_office_actions import FakeNative
        native = FakeNative()
        native.keys['default'] = 'PRIVATE_DEFAULT_KEY'
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        office = OfficeActions({'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A,
                                              'profiles': ['default']}]},
                               str(Path(temporary.name) / 'office.sqlite'), native=native)
        self.addCleanup(office.db.close)
        state = {'primary': 'default', 'profiles': ['default']}
        class Controls:
            def request(self, *_args):
                keys = {'agent-new': 'PRIVATE_NEW_AGENT_KEY'} if 'agent-new' in state['profiles'] else {}
                return {'profiles': list(state['profiles']), 'api_keys': keys,
                        'primary_profile_id': state['primary']}
        office.profile_controls = Controls()

        def ask(profile):
            result = office.request('office_create', ORG_A, AGENT_A, USER_A,
                body={'kind': 'chat', 'profile_ids': [profile], 'purpose': 'panel_assistant',
                      'message': 'Quem responde?', 'idempotency_key': str(uuid4())})
            office.tick()
            native.complete('Resposta de ' + profile)
            office.tick()
            return result['conversation_id']

        old_conversation = ask('default')
        state.update(primary='agent-new', profiles=['default', 'agent-new'])
        new_conversation = ask('agent-new')
        submissions = [call[0] for call in native.calls if call[1] == 'POST' and call[2] is None]
        self.assertEqual(submissions, ['default', 'agent-new'])
        old = office.request('office_get', ORG_A, AGENT_A, USER_A, conversation_id=old_conversation)
        new = office.request('office_get', ORG_A, AGENT_A, USER_A, conversation_id=new_conversation)
        self.assertEqual(old['conversations'][0]['messages'][-1]['profile_id'], 'default')
        self.assertEqual(new['conversations'][0]['messages'][-1]['profile_id'], 'agent-new')


if __name__ == '__main__':
    unittest.main()
