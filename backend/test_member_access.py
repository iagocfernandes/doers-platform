"""Work that starts without a session still depends on the access of who asked for it."""
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from fastapi import HTTPException

from backend.member_access import OPERATION, REVOKED, UNAVAILABLE, MemberAccessClient, OfficeMemberAccess
from backend.office_actions import OfficeActions
from backend.office_connected_tools import OfficeConnectedTools
from backend.office_provider_service import OfficeProviderBroker
from backend.operations import BrokerError
from backend.platform import Settings, SupabaseGateway
from backend.provider_service import ProviderError, serve
from backend.tenant_runtime_service import ProviderServer, serve as tenant_serve
from backend.test_office_actions import FakeNative
from backend.test_platform import AGENT_A, AGENT_B, KEY, ORG_A, ORG_B, USER_A, USER_B

CREDENTIAL = 'test-only-credential-' + 'x' * 22


def wait_for_listener(path):
    """The socket file appears at bind, before the service listens; wait for a real connection."""
    deadline = time.time() + 5
    while True:
        try:
            with socket.socket(socket.AF_UNIX) as probe:
                return probe.connect(str(path))
        except (FileNotFoundError, ConnectionRefusedError):
            if time.time() >= deadline:
                raise
            time.sleep(.01)


class People:
    """The provider service as Office sees it: current roles, or an outage."""
    def __init__(self):
        self.roles = {(ORG_A, USER_A): 'owner', (ORG_A, USER_B): 'operator'}
        self.down = False
        self.asked = []

    def request(self, operation, organization, agent, *, actor_id):
        self.asked.append((operation, organization, agent, actor_id))
        if self.down:
            raise BrokerError('broker_unavailable')
        return {'organization_id': organization, 'agent_id': agent, 'actor_id': actor_id,
                'role': self.roles.get((organization, actor_id), 'none')}


class OfficeAccessTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = str(Path(directory.name) / 'office.sqlite')
        self.native, self.people, self.now = FakeNative(), People(), 0.0
        self.office = OfficeActions({'bindings': [
            {'organization_id': ORG_A, 'agent_id': AGENT_A, 'profiles': ['default', 'comercial']},
            {'organization_id': ORG_B, 'agent_id': AGENT_B, 'profiles': ['default']}]}, self.path, native=self.native)
        self.addCleanup(self.office.db.close)
        self.office.member_access = OfficeMemberAccess(self.people, clock=lambda: self.now)

    def request(self, operation, actor=USER_A, organization=ORG_A, agent=AGENT_A, **kwargs):
        return self.office.request(operation, organization, agent, actor_id=actor, **kwargs)

    def task(self, profile='comercial', **scope):
        return self.request('office_work_create', body={'title': 'Relatório', 'description': 'Preparar rascunho.',
            'assignee_profile_id': profile, 'idempotency_key': str(uuid4())}, **scope)['item']

    def approve(self, task, action='run_now', actor=USER_A, organization=ORG_A, agent=AGENT_A, **extra):
        return self.request('office_work_execute', actor, organization, agent, work_id=task['id'], body={
            'action': action, 'expected_revision': task['revision'], 'idempotency_key': str(uuid4())} | extra)['item']

    def read(self, task, actor=USER_A):
        return self.request('office_work_get', actor, work_id=task['id'])['item']

    def chat(self, message='Resuma este texto.', role=None):
        context = {'role': role, 'members': [{'id': USER_B, 'name': 'Colega'}], 'members_complete': True} if role else None
        return self.request('office_create', body={'kind': 'chat', 'profile_ids': ['default'], 'message': message,
                                                   'idempotency_key': str(uuid4())}, chat_work_context=context)['conversation_id']

    def last_run(self):
        return self.office.db.execute('SELECT * FROM office_runs ORDER BY created DESC LIMIT 1').fetchone()

    def submissions(self):
        return [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]

    def test_scheduled_work_of_a_removed_person_does_not_run_and_a_colleague_can_approve_it(self):
        at = time.time() + 3600
        task = self.approve(self.task(), 'schedule', timezone='UTC',
                            execute_at=datetime.fromtimestamp(at, timezone.utc).isoformat())
        self.people.roles.pop((ORG_A, USER_A))
        with patch('backend.office_work_execution.time.time', return_value=at + 5):
            self.office.tick()
        self.assertEqual(self.submissions(), [])
        blocked = self.read(task, USER_B)
        self.assertEqual((blocked['execution']['state'], blocked['execution']['error'], blocked['status']),
                         ('failed', REVOKED, 'waiting'))
        # Giving the access back does not revive the old approval.
        self.people.roles[ORG_A, USER_A] = 'owner'
        with patch('backend.office_work_execution.time.time', return_value=at + 10):
            self.office.tick()
        self.assertEqual(self.submissions(), [])
        again = self.approve(blocked, actor=USER_B)
        self.assertEqual(again['execution']['approved_by'], USER_B)
        self.office.tick()
        self.assertEqual([call[0] for call in self.submissions()], ['comercial'])

    def test_viewer_can_no_longer_start_what_was_approved_as_operator(self):
        task = self.approve(self.task())
        self.people.roles[ORG_A, USER_A] = 'viewer'
        self.office.tick()
        self.assertEqual(self.submissions(), [])
        self.assertEqual(self.read(task)['execution']['error'], REVOKED)

    def test_removal_between_admission_and_submission_reaches_the_task(self):
        task = self.approve(self.task())
        self.office.work_execution.admit()
        self.assertEqual(self.read(task)['execution']['state'], 'queued')
        self.people.roles.pop((ORG_A, USER_A))
        self.office.tick()
        self.assertEqual(self.submissions(), [])
        blocked = self.read(task, USER_B)
        self.assertEqual((blocked['execution']['state'], blocked['execution']['error']), ('failed', REVOKED))
        self.approve(blocked, actor=USER_B)
        self.office.tick()
        self.assertEqual(len(self.submissions()), 1)

    def test_without_the_private_socket_nothing_changes(self):
        self.office.member_access = None
        self.people.roles.clear()
        self.approve(self.task())
        self.office.tick()
        self.assertEqual((len(self.submissions()), self.people.asked), (1, []))

    def test_outage_waits_without_losing_or_duplicating_the_work(self):
        task = self.approve(self.task())
        self.people.down = True
        self.office.tick()
        waiting = self.read(task)['execution']
        self.assertEqual((waiting['state'], waiting['error']), ('pending', UNAVAILABLE))
        self.people.down = False
        self.office.tick()
        self.assertEqual(self.submissions(), [], 'the failure is remembered for a short interval')
        self.now += 11
        self.office.tick()
        self.office.tick()
        self.assertEqual(len(self.submissions()), 1)
        self.assertIsNone(self.read(task)['execution']['error'])

    def test_removal_in_one_company_does_not_stop_the_other(self):
        self.people.roles.pop((ORG_A, USER_A))
        self.people.roles[ORG_B, USER_A] = 'operator'
        self.approve(self.task())
        self.approve(self.task('default', organization=ORG_B, agent=AGENT_B), organization=ORG_B, agent=AGENT_B)
        self.office.tick()
        self.assertEqual([call[0] for call in self.submissions()], ['default'])
        self.assertIn((OPERATION, ORG_B, AGENT_B, USER_A), self.people.asked)

    def test_queued_message_is_checked_again_before_reaching_the_agent(self):
        conversation = self.chat()
        self.people.roles.pop((ORG_A, USER_A))
        self.office.tick()
        self.assertEqual(self.submissions(), [])
        run = self.request('office_get', conversation_id=conversation)['conversations'][0]['runs'][0]
        self.assertEqual((run['status'], run['error_code']), ('failed', REVOKED))
        self.assertIn('não foi iniciado', run['error_message'])

    def test_queued_message_waits_for_the_answer_about_access(self):
        self.chat()
        self.people.down = True
        self.office.tick()
        self.assertEqual((self.submissions(), self.last_run()['status'], self.last_run()['error']), ([], 'queued', UNAVAILABLE))
        self.people.down, self.now = False, 11
        self.office.tick()
        self.office.tick()
        self.assertEqual((len(self.submissions()), self.last_run()['error']), (1, None))

    def lost_submission(self):
        self.native.lose_acceptance = True
        self.office.tick()
        self.assertEqual(len(self.submissions()), 1)
        self.people.roles.pop((ORG_A, USER_A))

    def test_uncertain_submission_ends_without_repeating_or_blocking_colleagues(self):
        self.chat()
        self.lost_submission()
        self.office.tick()
        run = self.last_run()
        self.assertEqual((run['status'], run['error']), ('interrupted', REVOKED))
        shown = self.request('office_get', conversation_id=run['conversation'])['conversations'][0]['runs'][0]
        self.assertIn('confira se a execução chegou a começar', shown['error_message'])
        # Giving the access back never sends it again.
        self.people.roles[ORG_A, USER_A] = 'owner'
        self.office.tick()
        self.assertEqual(len(self.submissions()), 1)
        self.approve(self.task('default'), actor=USER_B)
        self.office.tick()
        self.assertEqual(len(self.submissions()), 2, 'the agent is free for a colleague')

    def test_uncertain_task_returns_for_a_new_decision(self):
        task = self.approve(self.task())
        self.lost_submission()
        self.office.tick()
        held = self.read(task, USER_B)
        self.assertEqual((held['execution']['state'], held['execution']['error'], held['status']), ('interrupted', REVOKED, 'waiting'))
        self.approve(held, actor=USER_B)
        self.office.tick()
        self.assertEqual(len({call[5] for call in self.submissions()}), 2)

    def test_cancellation_by_a_colleague_survives_an_outage_of_the_agent(self):
        task = self.approve(self.task())
        self.lost_submission()
        original, self.native.request = self.native.request, Mock(side_effect=BrokerError('native_office_unavailable'))
        current = self.read(task, USER_B)
        self.approve(current, 'cancel', actor=USER_B)
        self.office.tick()
        self.assertEqual(self.read(task, USER_B)['execution']['state'], 'stopping')
        self.native.request = original
        self.office.tick()
        self.office.tick()
        self.assertEqual([row['status'] for row in self.native.runs.values()], ['cancelled'])
        self.assertEqual(self.read(task, USER_B)['execution']['state'], 'cancelled')
        self.assertEqual(len({call[5] for call in self.submissions()}), 1)

    def test_stop_recovers_a_lost_submission_even_without_access(self):
        self.chat()
        self.lost_submission()
        run = self.last_run()
        self.request('office_stop', run_id=run['id'], body={})
        self.assertEqual({call[5] for call in self.submissions()}, {'office:' + run['id']})
        self.assertEqual([row['status'] for row in self.native.runs.values()], ['cancelled'])

    def test_one_agent_without_an_answer_does_not_stop_the_others(self):
        self.people.roles[ORG_B, USER_A] = 'operator'
        original = self.people.request

        def request(operation, organization, agent, **kwargs):
            if organization == ORG_A:
                raise BrokerError('not_found', 404)
            return original(operation, organization, agent, **kwargs)
        self.people.request = request
        self.approve(self.task())
        self.approve(self.task('default', organization=ORG_B, agent=AGENT_B), organization=ORG_B, agent=AGENT_B)
        self.office.tick()
        self.assertEqual([call[0] for call in self.submissions()], ['default'])

    def work_reply(self):
        values = {'intent': 'create', 'title': 'Nova tarefa', 'description': 'Preparar.', 'expected_delivery': 'Resumo.',
                  'assignee_profile_id': None, 'assignee_user_id': USER_B, 'due_at': None, 'execute_at': None,
                  'timezone': 'America/Sao_Paulo'}
        return 'Certo.\n```work-action\n' + json.dumps(values) + '\n```'

    def created(self):
        action = self.office.db.execute('SELECT state,error FROM office_chat_work_actions').fetchone()
        return tuple(action), self.office.db.execute('SELECT count(*) FROM office_work_items').fetchone()[0]

    def test_reply_creates_work_only_while_the_person_still_has_access(self):
        for role, expected in (('owner', (('created', None), 1)), (None, (('failed', 'operator_required'), 0))):
            with self.subTest(role=role):
                self.office.db.executescript('DELETE FROM office_chat_work_actions; DELETE FROM office_work_items;')
                self.people.roles[ORG_A, USER_A] = 'owner'
                self.native.calls.clear()
                self.chat('Crie uma tarefa.', role='owner')
                self.office.tick()
                self.assertEqual(len(self.submissions()), 1)
                if role is None:
                    self.people.roles.pop((ORG_A, USER_A))
                self.native.complete(self.work_reply())
                self.office.tick()
                self.assertEqual(self.last_run()['status'], 'completed')
                self.assertEqual(self.created(), expected)

    def test_reply_with_work_is_kept_until_access_is_confirmed(self):
        self.chat('Crie uma tarefa.', role='owner')
        self.office.tick()
        self.native.complete(self.work_reply())
        self.people.down = True
        self.office.tick()
        self.assertEqual(self.last_run()['error'], UNAVAILABLE)
        self.assertIsNone(self.office.db.execute('SELECT 1 FROM office_chat_work_actions').fetchone())
        self.people.down, self.now = False, 11
        self.office.tick()
        self.assertEqual((self.last_run()['status'], self.created()), ('completed', (('created', None), 1)))

    def test_connected_tool_is_refused_before_the_account_is_used(self):
        self.chat()
        self.office.db.execute('UPDATE office_runs SET attempts=1')
        session = self.last_run()['native_session']
        provider = Mock()
        provider.request.return_value = {'tools': []}
        tools = OfficeConnectedTools(self.path, lambda *_: provider, self.office.member_access)
        ask = lambda: tools.request('integration_read_tools', None, None, session_id=session)
        self.assertEqual(ask(), {'tools': []})
        provider.reset_mock()
        self.people.roles.pop((ORG_A, USER_A))
        with self.assertRaises(BrokerError) as refused:
            ask()
        self.assertEqual(refused.exception.code, REVOKED)
        self.people.down = True
        with self.assertRaises(BrokerError) as unknown:
            ask()
        self.assertEqual(unknown.exception.code, UNAVAILABLE)
        provider.request.assert_not_called()


class AccessAnswerTests(unittest.TestCase):
    def setUp(self):
        self.seen, self.answer = [], httpx.Response(200, json='operator')

        def upstream(request):
            self.seen.append(request)
            return self.answer
        settings = Settings(mode='supabase', supabase_url='https://test.supabase.co', supabase_key=KEY)
        self.gateway = SupabaseGateway(settings, httpx.MockTransport(upstream))
        directory = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.home, self.state = self.root / 'home', self.root / 'state'
        self.home.mkdir()
        self.state.mkdir()

    def broker(self, credential=CREDENTIAL):
        broker = OfficeProviderBroker([dict(organization_id=ORG_A, agent_id=AGENT_A, hermes_home=str(self.home),
            allow_provider_changes=True, provider_subscription_only=False)], self.state,
            registry=lambda *_: {'default'}, native=Mock(), gateway=self.gateway, access_credential=credential)
        self.addCleanup(broker.close)
        return broker

    def test_question_carries_only_identifiers_and_keeps_the_credential_out_of_the_address(self):
        self.assertEqual(self.gateway.member_role(ORG_A, USER_A, CREDENTIAL), 'operator')
        [request] = self.seen
        self.assertEqual((request.method, request.url.path, request.url.query), ('POST', '/rest/v1/rpc/member_access_check', b''))
        self.assertEqual(json.loads(request.content), {'target_organization_id': ORG_A, 'target_user_id': USER_A,
                                                       'credential': CREDENTIAL})
        self.assertNotIn('authorization', request.headers)

    def test_anything_but_an_explicit_role_is_an_outage_and_never_a_removal(self):
        for answer in (httpx.Response(200, json=None), httpx.Response(200, json='admin'), httpx.Response(200, json=['owner']),
                       httpx.Response(200, text=''), httpx.Response(401, json='none'), httpx.Response(403), httpx.Response(500)):
            self.answer = answer
            with self.assertRaises(HTTPException) as error:
                self.gateway.member_role(ORG_A, USER_A, CREDENTIAL)
            self.assertEqual(error.exception.status_code, 503)

    def test_service_answers_only_for_its_binding_and_without_extra_fields(self):
        broker = self.broker()
        self.assertEqual(broker.request(OPERATION, ORG_A, AGENT_A, actor_id=USER_A),
                         {'organization_id': ORG_A, 'agent_id': AGENT_A, 'actor_id': USER_A, 'role': 'operator'})
        self.seen.clear()
        for organization, agent in ((ORG_B, AGENT_B), (ORG_A, AGENT_B)):
            with self.assertRaises(ProviderError):
                broker.request(OPERATION, organization, agent, actor_id=USER_A)
        for extra in ({'profile_id': 'default'}, {'requester_token': 'token-a'}, {'body': {}}):
            with self.assertRaises(ProviderError):
                broker.request(OPERATION, ORG_A, AGENT_A, actor_id=USER_A, **extra)
        self.assertEqual(self.seen, [])

    def test_missing_credential_is_an_outage_and_a_malformed_one_stops_the_service(self):
        with self.assertRaises(ProviderError) as error:
            self.broker(None).request(OPERATION, ORG_A, AGENT_A, actor_id=USER_A)
        self.assertEqual(error.exception.code, UNAVAILABLE)
        with self.assertRaises(ValueError):
            self.broker('short')

    def test_swapped_answer_is_not_accepted(self):
        client = Mock()
        client.request.return_value = {'organization_id': ORG_A, 'agent_id': AGENT_A, 'actor_id': USER_B, 'role': 'owner'}
        with self.assertRaises(BrokerError) as error:
            OfficeMemberAccess(client).role(ORG_A, AGENT_A, USER_A)
        self.assertEqual(error.exception.code, UNAVAILABLE)

    @unittest.skipUnless(hasattr(socket, 'SO_PEERCRED'), 'the private socket needs Linux peer credentials')
    def test_office_asks_through_the_real_private_socket(self):
        path = self.root / 'provider.sock'
        threading.Thread(target=serve, args=(self.broker(), str(path), os.getuid()), daemon=True).start()
        wait_for_listener(path)
        access = OfficeMemberAccess(MemberAccessClient(path))
        self.assertEqual(access.role(ORG_A, AGENT_A, USER_A), 'operator')
        self.answer = httpx.Response(200, json='none')
        self.assertEqual(access.role(ORG_A, AGENT_A, USER_A), 'none')
        self.answer = httpx.Response(500)
        with self.assertRaises(BrokerError):
            access.role(ORG_A, AGENT_A, USER_A)

    @unittest.skipUnless(hasattr(socket, 'SO_PEERCRED'), 'the private socket needs Linux peer credentials')
    def test_slow_operation_in_a_client_does_not_hold_the_answer(self):
        path, release = self.root / 'tenant.sock', threading.Event()
        self.addCleanup(release.set)
        broker = self.broker()
        original = broker.request
        broker.request = lambda operation, *args, **kwargs: (release.wait(5) and {}) if operation == 'slow' else original(operation, *args, **kwargs)
        threading.Thread(target=tenant_serve, args=(broker, str(path), os.getuid(), ProviderServer), daemon=True).start()
        wait_for_listener(path)
        with socket.socket(socket.AF_UNIX) as slow:
            slow.connect(str(path))
            slow.sendall(b'{"operation":"slow"}\n')
            time.sleep(.1)
            self.assertEqual(OfficeMemberAccess(MemberAccessClient(path)).role(ORG_A, AGENT_A, USER_A), 'operator')


if __name__ == '__main__':
    unittest.main()
