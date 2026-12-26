import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from backend.office_actions import OfficeActions
from backend.office_actions import OFFICIAL_RULES_INSTRUCTIONS
from backend.office_work_proposals import MAX_WORK_OUTPUT, TIMEZONE, WORK_INSTRUCTIONS, work_proposal
from backend.operations import BrokerError
from backend.test_office_actions import FakeNative
from backend.test_platform import ORG_A, ORG_B, AGENT_A, USER_A, USER_B


def draft(**changes):
    values = dict(title='Preparar relatório', description='Analisar os dados enviados.',
                  expected_delivery='Resumo na conversa de execução.', assignee_profile_id='comercial',
                  due_at=None, execute_at='2026-11-16T09:30:00-03:00', timezone=TIMEZONE)
    return values | changes


def block(values, **options):
    return 'Revise a tarefa.\n```work-task\n' + json.dumps(values, **options) + '\n```'


class WorkProposalParserTests(unittest.TestCase):
    def test_valid_bounded_escaped_unicode_and_offset_dates(self):
        values = draft(title='🚀' * 160, description='🚀' * 4000, expected_delivery='🚀' * 2000,
                       due_at='2026-11-17T12:00:00Z')
        output = block(values, ensure_ascii=True)
        self.assertGreater(len(output), 12000)
        prose, result = work_proposal(output, {'comercial'})
        self.assertEqual(prose, 'Revise a tarefa.')
        self.assertEqual(result, values | {'due_at': '2026-11-17T12:00:00+00:00'})

    def test_invalid_contract_remains_visible(self):
        values = draft()
        cases = [block(values | {'extra': 'no'}), block({k: v for k, v in values.items() if k != 'title'}),
                 block(draft(title=' ')), block(draft(title='x' * 161)),
                 block(draft(description='x' * 4001)), block(draft(expected_delivery='x' * 2001)),
                 block(draft(assignee_profile_id='unbound')), block(draft(assignee_profile_id=None)),
                 block(draft(timezone='UTC')), block(draft(timezone=[])),
                 block(draft(description='bad\x00text')), block(draft(description='\ud800')),
                 block(draft(description=float('nan'))), block(draft(description=float('inf'))),
                 block([]), block(None), block(values) + '\n' + block(values),
                 block(values).replace('"title":', '"title":"duplicate", "title":', 1),
                 block(values)[:-3], 'x' * MAX_WORK_OUTPUT + block(values)]
        for name in ('due_at', 'execute_at'):
            for value in ('2026-11-16', '2026-11-16T09:00:00', '2026-15-40T09:00:00Z',
                          'tomorrow', True, {}, '2026-11-16T09:00:00+99:00'):
                cases.append(block(draft(**{name: value})))
        for output in cases:
            with self.subTest(output=output[:120]):
                self.assertEqual(work_proposal(output, {'comercial'}), (output, None))

    def test_both_dates_nullable(self):
        values = draft(execute_at=None)
        self.assertEqual(work_proposal(block(values), {'comercial'}), ('Revise a tarefa.', values))


class OfficeManagedChatTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / 'office.sqlite')
        self.config = {'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A,
                                     'profiles': ['default', 'comercial']}]}
        self.native = FakeNative()
        self.office = OfficeActions(self.config, self.path, native=self.native)

    def tearDown(self):
        self.office.db.close()
        self.temp.cleanup()

    def request(self, operation, **kwargs):
        return self.office.request(operation, ORG_A, AGENT_A, actor_id=USER_A, **kwargs)

    def create(self, profile='comercial', kind='chat', **extra):
        profiles = ['comercial', 'default'] if kind == 'meeting' else [profile]
        result = self.request('office_create', body=dict(kind=kind, profile_ids=profiles,
                              message='Prepare um relatório daqui a duas horas.', idempotency_key=str(uuid4()), **extra))
        return result['conversation_id']

    def detail(self, cid):
        return self.request('office_get', conversation_id=cid)['conversations'][0]

    def complete(self, output):
        self.office.tick()
        self.native.complete(output)
        self.office.tick()

    def test_nondefault_profile_gets_trusted_clock_each_turn_after_restart(self):
        cid = self.create()
        stamp = 1794774000
        with patch('backend.office_actions.time.time', return_value=stamp):
            self.office.tick()
        first = next(c for c in self.native.calls if c[1] == 'POST' and c[2] is None)
        instructions = first[4]['instructions']
        self.assertIn(WORK_INSTRUCTIONS, instructions)
        context = json.loads(instructions.rsplit('\n', 1)[1])
        self.assertEqual(context['current_time'], datetime.fromtimestamp(stamp, timezone.utc).isoformat())
        self.assertEqual(context['current_profile_id'], 'comercial')
        self.assertEqual(context['authorized_profile_ids'], ['comercial', 'default'])
        self.assertEqual(context['verified_external_managers'], [])
        self.assertEqual(first[0], 'comercial')
        self.native.complete('Qual é a entrega?')
        self.office.tick()
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.request('office_message', conversation_id=cid,
                     body={'message': 'Um resumo.', 'idempotency_key': str(uuid4())})
        with patch('backend.office_actions.time.time', return_value=stamp + 60):
            self.office.tick()
        last = [c for c in self.native.calls if c[1] == 'POST' and c[2] is None][-1]
        self.assertEqual(first[4]['session_id'], last[4]['session_id'])
        self.assertEqual(last[0], 'comercial')
        self.assertIn(datetime.fromtimestamp(stamp + 60, timezone.utc).isoformat(), last[4]['instructions'])

    def test_profile_added_through_authorized_runtime_inherits_policy(self):
        class Controls:
            def request(self, *args, **kwargs):
                return {'profiles': ['default', 'comercial', 'agent-0123456789abcdef'],
                        'api_keys': {'agent-0123456789abcdef': 'fixture-private-api-key'}}
        self.office.profile_controls = Controls()
        cid = self.create(profile='agent-0123456789abcdef')
        self.office.tick()
        submitted = next(c for c in self.native.calls if c[1] == 'POST' and c[2] is None)
        self.assertEqual(submitted[0], 'agent-0123456789abcdef')
        self.assertIn(WORK_INSTRUCTIONS, submitted[4]['instructions'])
        self.assertIn(OFFICIAL_RULES_INSTRUCTIONS, submitted[4]['instructions'])
        self.assertIn('agent-0123456789abcdef', submitted[4]['instructions'])
        self.native.complete(block(draft(assignee_profile_id='agent-0123456789abcdef')))
        self.office.tick()
        self.assertEqual(self.detail(cid)['work_proposal']['values']['assignee_profile_id'], submitted[0])

    def test_lost_admission_replays_same_trusted_clock_after_restart(self):
        self.create()
        self.native.lose_acceptance = True
        with patch('backend.office_actions.time.time', return_value=1794774000):
            self.office.tick()
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        with patch('backend.office_actions.time.time', return_value=1794775000):
            self.office.tick()
        submissions = [c for c in self.native.calls if c[1] == 'POST' and c[2] is None]
        self.assertEqual(len(submissions), 2)
        self.assertEqual(submissions[0], submissions[1])
        self.assertEqual(len(self.native.runs), 1)

    def test_proposal_has_server_owned_source_and_never_writes_work(self):
        cid = self.create()
        values = draft(description='🚀' * 4000, expected_delivery='🚀' * 2000)
        self.complete(block(values, ensure_ascii=True))
        entry = self.detail(cid)
        run = self.office.db.execute('SELECT id,output FROM office_runs WHERE conversation=?', (cid,)).fetchone()
        self.assertEqual(entry['work_proposal'], {'values': values, 'conversation_id': cid, 'result_id': run['id']})
        self.assertEqual(entry['messages'][-1]['text'], 'Revise a tarefa.')
        self.assertEqual(entry['runs'][0]['output'], 'Revise a tarefa.')
        self.assertIn('```work-task', run['output'])
        self.assertEqual(self.request('office_list')['conversations'][0]['work_proposal'], entry['work_proposal'])
        for table in ('office_work_items', 'office_work_executions', 'office_work_requests'):
            self.assertEqual(self.office.db.execute('SELECT count(*) FROM ' + table).fetchone()[0], 0)
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.assertEqual(self.detail(cid)['work_proposal'], entry['work_proposal'])

    def test_new_turn_clears_old_proposal_even_when_failed(self):
        cid = self.create()
        self.complete(block(draft()))
        self.assertIsNotNone(self.detail(cid)['work_proposal'])
        self.request('office_message', conversation_id=cid,
                     body={'message': 'Reconsidere.', 'idempotency_key': str(uuid4())})
        self.assertIsNone(self.detail(cid)['work_proposal'])
        self.office.tick()
        active = self.office.db.execute("SELECT native_run FROM office_runs WHERE status NOT IN ('completed','failed','cancelled','interrupted')").fetchone()['native_run']
        self.native.runs[active].update(status='failed', output=block(draft(title='Failed draft')))
        self.office.tick()
        self.assertIsNone(self.detail(cid)['work_proposal'])
        self.assertIn('```work-task', self.detail(cid)['messages'][-1]['text'])

    def test_plain_latest_answer_clears_draft_and_invalid_protocol_stays_visible(self):
        cid = self.create()
        self.complete(block(draft()))
        self.request('office_message', conversation_id=cid,
                     body={'message': 'Como funciona?', 'idempotency_key': str(uuid4())})
        self.complete('Esta é uma resposta comum.')
        self.assertIsNone(self.detail(cid)['work_proposal'])
        self.request('office_message', conversation_id=cid,
                     body={'message': 'Nova tentativa.', 'idempotency_key': str(uuid4())})
        invalid = block(draft(assignee_profile_id='not-authorized'))
        self.complete(invalid)
        self.assertIsNone(self.detail(cid)['work_proposal'])
        self.assertEqual(self.detail(cid)['messages'][-1]['text'], invalid)

    def test_special_purposes_meetings_and_task_executions_excluded(self):
        for options in ({'profile': 'default', 'purpose': 'agent_setup'},
                        {'kind': 'task'}, {'kind': 'meeting'}):
            with self.subTest(options=options):
                before = len(self.native.calls)
                cid = self.create(**options)
                self.office.tick()
                submissions = [c for c in self.native.calls[before:] if c[1] == 'POST' and c[2] is None]
                self.assertTrue(submissions)
                for submitted in submissions:
                    self.assertNotIn(WORK_INSTRUCTIONS, submitted[4]['instructions'])
                self.native.complete(block(draft()))
                self.office.tick()
                # A meeting may enqueue Steve's consolidation; finish it too.
                self.native.complete(block(draft()))
                self.office.tick()
                self.assertIsNone(self.detail(cid)['work_proposal'])

    def test_panel_steve_can_prepare_tasks_and_existing_configuration_still_works(self):
        cid = self.create(profile='default', purpose='panel_assistant')
        self.office.tick()
        submitted = next(c for c in self.native.calls if c[1] == 'POST' and c[2] is None)
        self.assertIn(WORK_INSTRUCTIONS, submitted[4]['instructions'])
        self.native.complete(block(draft()))
        self.office.tick()
        entry = self.detail(cid)
        self.assertEqual(entry['work_proposal']['values'], draft())
        self.assertEqual(entry['messages'][-1]['text'], 'Revise a tarefa.')
        self.assertIsNone(entry['panel_proposal'])
        self.request('office_message', conversation_id=cid,
                     body={'message': 'Agora abra tarefas.', 'idempotency_key': str(uuid4())})
        panel = {'kind': 'navigate', 'values': {'page': 'work'}}
        self.complete('Abra a área.\n```panel-config\n' + json.dumps(panel) + '\n```')
        entry = self.detail(cid)
        self.assertEqual(entry['panel_proposal'], panel)
        self.assertIsNone(entry['work_proposal'])
        self.assertEqual(entry['messages'][-1]['text'], 'Abra a área.')

    def test_cross_owner_and_organization_cannot_read_proposal(self):
        cid = self.create()
        self.complete(block(draft()))
        for org, actor in ((ORG_A, USER_B), (ORG_B, USER_A)):
            with self.subTest(org=org, actor=actor), self.assertRaises(BrokerError) as error:
                self.office.request('office_get', org, AGENT_A, actor_id=actor, conversation_id=cid)
            self.assertEqual(error.exception.code, 'not_found')

    def test_response_stays_bounded_with_long_invalid_output(self):
        cid = self.create()
        self.complete('x' * (MAX_WORK_OUTPUT + 100) + block(draft()))
        output = self.office.db.execute('SELECT output FROM office_runs WHERE conversation=?', (cid,)).fetchone()[0]
        self.assertEqual(len(output), MAX_WORK_OUTPUT + 1)
        snapshot = self.request('office_get', conversation_id=cid)
        self.assertLess(len(json.dumps(snapshot).encode()), 1024 * 1024)
        self.assertIsNone(snapshot['conversations'][0]['work_proposal'])
        self.assertLessEqual(len(snapshot['conversations'][0]['messages'][-1]['text']), 12000)


if __name__ == '__main__':
    unittest.main()
