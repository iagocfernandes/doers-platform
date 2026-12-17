"""Panel proposals remain inert drafts behind the existing Office ownership boundary."""
import json
import shutil
import subprocess
from pathlib import Path
import unittest
from uuid import uuid4

from backend.agent_profiles import DEFAULT_APPEARANCE
from backend.office_actions import (AGENT_SETUP_INSTRUCTIONS, MAX_AGENT_SETUP_OUTPUT, OfficeActions,
                                    PANEL_ASSISTANT_INSTRUCTIONS, PANEL_PAGES, panel_proposal)
from backend.operations import BrokerError
from backend import test_office_actions as office_fixtures
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


def fenced(value):
    return 'Revise antes de aplicar.\n```panel-config\n' + json.dumps(value) + '\n```'


def integration_draft(**overrides):
    return {'kind': 'integration_configuration_prepare', 'values': {
        'kind': 'api', 'name': 'API da equipe', 'auth_type': 'api_key',
        'settings': {'base_url': 'https://api.acme.com/v1', 'header_name': 'X-API-Key'}, **overrides,
    }}


PROFILE = dict(name='Ana', role='Analista', department='Comercial', soul='Ajude com propostas.\nConfirme os limites.')
PROPOSALS = (
    {'kind': 'profile_create', 'values': PROFILE},
    {'kind': 'profile_update', 'values': {'role': 'Analista', 'appearance': DEFAULT_APPEARANCE}},
    {'kind': 'routine_update', 'values': {'id': 'daily-report', 'changes': {'name': 'Relatório', 'schedule': {'expression': '0 9 * * 1-5', 'timezone': 'America/Sao_Paulo'}}}},
    {'kind': 'memory_update', 'values': {'id': 'memory:memory:0:aabbccddeeff', 'text': 'Preferir respostas curtas.\nConfirmar envios.'}},
    {'kind': 'integrations_update', 'values': {'integrations': [{'source_profile_id': 'default', 'server_name': 'calendar'}]}},
    {'kind': 'navigate', 'values': {'page': 'connections'}},
    integration_draft(),
)


class PanelProposalTests(unittest.TestCase):
    def assert_invalid(self, value):
        output = fenced(value)
        self.assertEqual(panel_proposal(output), (output, None))

    def test_all_kinds_and_navigation_pages(self):
        for proposal in PROPOSALS:
            with self.subTest(kind=proposal['kind']):
                self.assertEqual(panel_proposal(fenced(proposal)), ('Revise antes de aplicar.', proposal))
        for page in PANEL_PAGES:
            proposal = {'kind': 'navigate', 'values': {'page': page}}
            self.assertEqual(panel_proposal(fenced(proposal))[1], proposal)
        for values in ({'integrations': []}, {'integrations': [{'source_profile_id': 'sales', 'server_name': 'crm.v1'}]}):
            proposal = {'kind': 'integrations_update', 'values': values}
            self.assertEqual(panel_proposal(fenced(proposal))[1], proposal)
        memory = {'kind': 'memory_update', 'values': {'id': 'memory:memory:0:aabbccddeeff', 'text': '😀' * 12000}}
        self.assertEqual(panel_proposal(fenced(memory))[1], memory)
        for changes in ({'enabled': False}, {'enabled': True}, {'name': 'Nome'}, {'schedule': {'expression': 'x' * 100, 'timezone': 'x' * 100}}):
            proposal = {'kind': 'routine_update', 'values': {'id': 'x' * 256, 'changes': changes}}
            self.assertEqual(panel_proposal(fenced(proposal))[1], proposal)

    def test_profile_limits_and_existing_appearance_validation(self):
        for kind in ('profile_create', 'profile_update'):
            values = dict(name='N' * 120, role='R' * 180, department='D' * 120, soul='😀' * 12000)
            proposal = {'kind': kind, 'values': values}
            self.assertEqual(panel_proposal(fenced(proposal))[1], proposal)
            for key, maximum in (('name', 120), ('role', 180), ('department', 120), ('soul', 12000)):
                for value in (None, True, 1, [], {}, 'a' * (maximum + 1), 'a\x01', '\ud800'):
                    with self.subTest(kind=kind, key=key, value=repr(value)[:30]):
                        self.assert_invalid({'kind': kind, 'values': values | {key: value}})
                if key != 'soul':
                    self.assert_invalid({'kind': kind, 'values': values | {key: 'a\nb'}})
        for appearance in ({'outfit': 'unknown'}, {'shirt': 'red'}, {'accessory': 3}, {'provider': 'injected'},
                           {'gender': False}, {'jewelry': 'rings'}, {'makeup': 'unknown'}, [], None):
            self.assert_invalid({'kind': 'profile_update', 'values': {'appearance': appearance}})
        self.assertEqual(panel_proposal(fenced({'kind': 'profile_update', 'values': {'appearance': {'outfit': 'suit'}}}))[1]['values']['appearance'],
                         {'outfit': 'suit'})
        self.assertEqual(panel_proposal(fenced({'kind': 'profile_update', 'values': {'appearance': {'shirt': '#AABBCC'}}}))[1]['values']['appearance'],
                         {'shirt': '#aabbcc'})
        appearance = {'gender': 'feminine', 'hairstyle': 'waves', 'makeup': 'lipstick', 'jewelry': 'studs', 'outfit': 'blazer'}
        proposal = {'kind': 'profile_update', 'values': {'appearance': appearance}}
        self.assertEqual(panel_proposal(fenced(proposal))[1], proposal)

    def test_integration_draft_accepts_only_public_editor_fields_and_partial_settings(self):
        for proposal in (
            integration_draft(auth_type='basic', settings={}),
            integration_draft(kind='mcp', auth_type='none', settings={'url': 'https://mcp.acme.com/tools', 'transport': 'sse'}),
            integration_draft(kind='oauth2', auth_type='oauth2', settings={'resource_url': 'https://api.acme.com',
                              'authorization_url': 'https://accounts.acme.com/authorize', 'token_url': 'https://accounts.acme.com/token',
                              'client_id': 'public-id', 'scopes': '', 'redirect_uri': 'https://app.acme.com/callback'}),
        ):
            self.assertEqual(panel_proposal(fenced(proposal)), ('Revise antes de aplicar.', proposal))

        for url in ('http://api.acme.com', 'https://user:password@api.acme.com', 'https://api.acme.com?a=1',
                    'https://api.acme.com/#', 'https://api.localhost.com/', 'https://acme.internal/',
                    'https://127.0.0.1', 'https://169.254.169.254', 'https://[::1]', 'https://3232235777',
                    'https://server.home.arpa', 'https://api.acme.com:', 'https://api.acme.com/%2f'):
            with self.subTest(url=url):
                self.assert_invalid(integration_draft(settings={'base_url': url}))
        for changes in (
            {'name': ' '}, {'name': 'X' * 121}, {'name': 'ghp_00000000000000000000'}, {'name': 'a\nb'},
            {'kind': 'unknown'}, {'auth_type': 'unknown'}, {'auth_type': []}, {'auth_type': 'oauth2'},
            {'kind': 'oauth2', 'auth_type': 'api_key', 'settings': {}}, {'kind': 'mcp', 'auth_type': 'basic', 'settings': {}},
            {'settings': []}, {'settings': {'api_key': 'unsafe'}}, {'credentials': {}}, {'id': None},
            {'settings': {'header_name': 'Cookie'}}, {'settings': {'other': ''}}, {'settings': {'base_url': 1}},
            {'kind': 'mcp', 'auth_type': 'none', 'settings': {'transport': 'stdio'}},
            {'kind': 'oauth2', 'auth_type': 'oauth2', 'settings': {'client_id': 'X' * 257}},
            {'kind': 'oauth2', 'auth_type': 'oauth2', 'settings': {'client_id': 'Bearer never-a-client-id'}},
            {'kind': 'oauth2', 'auth_type': 'oauth2', 'settings': {'scopes': 'X' * 1001}},
        ):
            with self.subTest(changes=str(changes)[:90]):
                self.assert_invalid(integration_draft(**changes))

    def test_rejects_unknown_missing_proto_and_duplicate_fields_at_every_depth(self):
        for proposal in PROPOSALS:
            for key in ('kind', 'values'):
                self.assert_invalid({field: value for field, value in proposal.items() if field != key})
            if proposal['kind'] != 'profile_update':
                for key in proposal['values']:
                    self.assert_invalid(proposal | {'values': {field: value for field, value in proposal['values'].items() if field != key}})
            for key in ('id', 'profile_id', 'revision', 'url', 'command', 'token', '__proto__', 'constructor', 'prototype'):
                with self.subTest(kind=proposal['kind'], key=key):
                    self.assert_invalid(proposal | {key: 'injected'})
                    if key != 'id' or proposal['kind'] not in ('routine_update', 'memory_update'):
                        self.assert_invalid(proposal | {'values': proposal['values'] | {key: 'injected'}})
            for value in (None, [], '', 1, True, {}):
                self.assert_invalid(proposal | {'values': value})
            raw = json.dumps(proposal)
            duplicates = [raw[:-1] + ', "kind": "navigate"}', raw.replace('"values": {', '"values": {"constructor":{}, ', 1)]
            # Duplicate keys inside values and nested schedule/appearance/integration objects are rejected too.
            for field in proposal['values']:
                duplicates.append(raw.replace('"values": {', '"values": {' + json.dumps(field) + ': null, ', 1))
            for candidate in duplicates:
                output = '```panel-config\n' + candidate + '\n```'
                self.assertEqual(panel_proposal(output), (output, None))
        for raw in ('null', '[]', '1', '{bad', '{"kind":NaN,"values":{}}',
                    '{"kind":"routine_update","values":{"id":"job","changes":{"name":"A","name":"B"}}}',
                    '{"kind":"profile_update","values":{"appearance":{"outfit":"suit","outfit":"casual"}}}',
                    '{"kind":"integrations_update","values":{"integrations":[{"source_profile_id":"default","server_name":"a","server_name":"b"}]}}'):
            output = '```panel-config\n' + raw + '\n```'
            self.assertEqual(panel_proposal(output), (output, None))
        self.assert_invalid({'kind': [], 'values': {'page': 'overview'}})
        self.assert_invalid({'kind': 'unknown', 'values': {'page': 'overview'}})

    def test_resource_fields_and_integration_handles_are_bounded(self):
        for kind in ('routine_update', 'memory_update'):
            for identifier in (None, 1, True, {}, [], '', 'x' * 257, 'a\nb', '\ud800'):
                self.assert_invalid({'kind': kind, 'values': {'id': identifier, **({'changes': {'enabled': False}} if kind == 'routine_update' else {'text': 'Text'})}})
        for changes in ({}, {'enabled': 0}, {'enabled': 'false'}, {'enabled': False, 'name': 'Nome'},
                        {'enabled': True, 'schedule': {'expression': '* * * * *', 'timezone': 'UTC'}},
                        {'name': ''}, {'name': 'x' * 161},
                        {'schedule': {}}, {'schedule': {'expression': '* * * * *'}},
                        {'schedule': {'expression': 'x' * 101, 'timezone': 'UTC'}},
                        {'schedule': {'expression': '* * * * *', 'timezone': 'x' * 101}},
                        {'schedule': {'expression': '* * * * *', 'timezone': 1}},
                        {'schedule': {'expression': '* * * * *', 'timezone': 'UTC', '__proto__': {}}},
                        {'command': 'echo injected'}):
            self.assert_invalid({'kind': 'routine_update', 'values': {'id': 'job', 'changes': changes}})
        for value in (None, 1, True, {}, [], '', 'x' * 12001, '\ud800'):
            self.assert_invalid({'kind': 'memory_update', 'values': {'id': 'memory:memory:0:aabbccddeeff', 'text': value}})
        for integrations in (None, {}, [None], [{'source_profile_id': '../home', 'server_name': 'a'}],
                             [{'source_profile_id': 'default', 'server_name': 'https://example.com'}],
                             [{'source_profile_id': 'default', 'server_name': 'a', 'command': 'echo injected'}],
                             [{'source_profile_id': 'default', 'server_name': 'a'}] * 2,
                             [{'source_profile_id': 'default', 'server_name': str(i)} for i in range(25)]):
            self.assert_invalid({'kind': 'integrations_update', 'values': {'integrations': integrations}})
        for page in (None, True, [], {}, '', 'https://example.com', 'settings'):
            self.assert_invalid({'kind': 'navigate', 'values': {'page': page}})

    def work_schema_cases(self):
        task_id, property_id = str(uuid4()), str(uuid4())
        valid = [
            {'kind': 'work_open', 'values': {'id': task_id}},
            {'kind': 'work_update', 'values': {'id': task_id, 'changes': {
                'title': 'Tarefa', 'status': 'waiting', 'priority': 'high', 'assignee_profile_id': 'default',
                'project_id': None, 'due_at': '2026-11-16T12:00:00-03:00', 'expected_delivery': 'Documento',
                'outcome': '', 'property_values': {property_id: ['Uma', 'Duas']}}}},
            {'kind': 'work_update', 'values': {'id': task_id, 'changes': {'due_at': None, 'assignee_profile_id': None, 'property_values': {}}}},
            {'kind': 'work_update', 'values': {'id': task_id, 'changes': {'assignee_user_id': str(uuid4())}}},
        ]
        invalid = [{'kind': 'work_open', 'values': {'id': 'foreign'}},
                   {'kind': 'work_open', 'values': {'id': task_id, 'revision': 1}}]
        for changes in ({}, {'revision': 1}, {'description': 'Replace document'}, {'document': {}},
                        {'title': ''}, {'title': 'x' * 161}, {'title': 'a\x01b'}, {'status': 'running'}, {'status': ['todo']}, {'priority': ['high']},
                        {'priority': 'critical'}, {'assignee_profile_id': '../home'}, {'assignee_profile_id': []},
                        {'assignee_user_id': 'bad'}, {'assignee_user_id': []},
                        {'assignee_user_id': str(uuid4()), 'assignee_profile_id': 'default'},
                        {'project_id': 'bad'}, {'due_at': '2026-02-30'}, {'due_at': '2026-02-30T12:00:00Z'}, {'due_at': '2026-11-15T24:00:00Z'}, {'due_at': '2026-11-15T12:00:00'},
                        {'property_values': []}, {'property_values': {'bad': True}},
                        {'property_values': {property_id: {'nested': 'no'}}},
                        {'property_values': {property_id: 1e16}}, {'property_values': {property_id: 10 ** 400}}, {'property_values': {property_id: ['same', 'same']}},
                        {'property_values': {property_id: 'x' * 2001}}):
            invalid.append({'kind': 'work_update', 'values': {'id': task_id, 'changes': changes}})
        return valid, invalid

    def test_work_schema_remains_bounded(self):
        valid, invalid = self.work_schema_cases()
        for proposal in valid:
            self.assertEqual(panel_proposal(fenced(proposal))[1], proposal)
        for proposal in invalid:
            self.assert_invalid(proposal)

    @unittest.skipUnless(shutil.which('node'), 'Browser schema parity requires Node; the runtime image is Python-only')
    def test_work_schema_matches_browser(self):
        valid, invalid = self.work_schema_cases()
        browser = subprocess.check_output(['node', '--input-type=module', '-e',
            "import {validatePanelProposal} from './dist/panel-assistant.js'; let input=''; for await (const chunk of process.stdin) input+=chunk; console.log(JSON.stringify(JSON.parse(input).map(value=>!!validatePanelProposal(value))));"],
            input=json.dumps(valid + invalid).encode(), cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(json.loads(browser), [True] * len(valid) + [False] * len(invalid))

    def test_protocol_requires_one_complete_block_and_bounds_raw_output(self):
        output = fenced(PROPOSALS[0])
        for candidate in (output + '\n' + output, output + '\n```panel-config\n', output[:-3],
                          output + 'x' * MAX_AGENT_SETUP_OUTPUT, '```panel-config\n' + '[' * 1500 + '\n```'):
            self.assertEqual(panel_proposal(candidate), (candidate, None))
        self.assertEqual(panel_proposal(output.replace('\n', '\r\n'))[1], PROPOSALS[0])


class PanelAssistantTests(unittest.TestCase):
    setUp = office_fixtures.OfficeActionTests.setUp
    tearDown = office_fixtures.OfficeActionTests.tearDown
    request = office_fixtures.OfficeActionTests.request
    create = office_fixtures.OfficeActionTests.create
    detail = office_fixtures.OfficeActionTests.detail

    def test_purpose_contract_idempotency_and_ownership_survive_restart(self):
        body, created = self.create(purpose='panel_assistant')
        cid = created['conversation_id']
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.assertEqual(self.detail(cid)['purpose'], 'panel_assistant')
        self.assertIsNone(self.detail(cid)['panel_proposal'])
        self.assertEqual(self.request('office_create', body=body)['conversation_id'], cid)
        for kind, profiles in (('task', ['default']), ('meeting', ['default', 'comercial']), ('chat', ['comercial'])):
            with self.subTest(kind=kind), self.assertRaises(BrokerError):
                self.create(kind=kind, profiles=profiles, purpose='panel_assistant')
        for changed in (body | {'purpose': 'agent_setup'}, {key: value for key, value in body.items() if key != 'purpose'}):
            with self.assertRaises(BrokerError) as error:
                self.request('office_create', body=changed)
            self.assertEqual(error.exception.code, 'idempotency_conflict')
        self.office.bindings[(ORG_B, AGENT_B)] = frozenset({'default'})
        self.office.bindings[(ORG_A, AGENT_B)] = frozenset({'default'})
        for org, agent, actor in ((ORG_B, AGENT_B, USER_A), (ORG_A, AGENT_B, USER_A), (ORG_A, AGENT_A, USER_B)):
            for operation, kwargs in (('office_get', {}), ('office_message', {'body': {'message': 'Continue', 'idempotency_key': str(uuid4())}})):
                with self.subTest(operation=operation, actor=actor), self.assertRaises(BrokerError) as error:
                    self.office.request(operation, org, agent, actor_id=actor, conversation_id=cid, **kwargs)
                self.assertEqual(error.exception.code, 'not_found')
        with self.assertRaises(BrokerError):
            self.request('office_message', conversation_id=cid, body={'message': 'Continue', 'purpose': 'panel_assistant', 'idempotency_key': str(uuid4())})

    def test_native_instructions_and_context_are_preserved_for_followups(self):
        context = 'Contexto da tela: {"page":"memory","profile_id":"comercial"}\nPedido: Ajude a revisar.'
        _, created = self.create(purpose='panel_assistant', message=context)
        cid = created['conversation_id']
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.office.tick()
        first = next(call for call in self.native.calls if call[1] == 'POST' and call[2] is None)
        self.assertEqual(first[0], 'default')
        self.assertEqual(first[4]['input'], context)
        self.assertIn(PANEL_ASSISTANT_INSTRUCTIONS, first[4]['instructions'])
        self.assertNotIn(AGENT_SETUP_INSTRUCTIONS, first[4]['instructions'])
        self.assertNotIn('text_to_speech', first[4]['instructions'])
        self.native.complete('Qual texto você quer revisar?')
        self.office.tick()
        followup = 'Contexto da tela: {"page":"routines","profile_id":"comercial"}\nPedido: Pause esta rotina.'
        self.request('office_message', conversation_id=cid, body={'message': followup, 'idempotency_key': str(uuid4())})
        self.office.tick()
        submissions = [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]
        self.assertEqual(submissions[-1][4]['input'], followup)
        self.assertIn(PANEL_ASSISTANT_INSTRUCTIONS, submissions[-1][4]['instructions'])
        self.assertEqual(first[4]['session_id'], submissions[-1][4]['session_id'])

    def test_work_update_output_does_not_mutate_tasks(self):
        task = self.request('office_work_create', body={'title': 'Original', 'idempotency_key': str(uuid4())})['item']
        proposal = {'kind': 'work_update', 'values': {'id': task['id'], 'changes': {'title': 'Suggestion'}}}
        _, created = self.create(purpose='panel_assistant')
        self.office.tick()
        self.native.complete(fenced(proposal))
        self.office.tick()
        self.assertEqual(self.detail(created['conversation_id'])['panel_proposal'], proposal)
        current = self.request('office_work_get', work_id=task['id'])['item']
        self.assertEqual((current['title'], current['revision']), ('Original', 1))

    def test_integration_suggestion_is_a_draft_and_invalid_fields_are_discarded_before_storage(self):
        _, created = self.create(purpose='panel_assistant')
        cid = created['conversation_id']
        self.office.tick()
        self.native.complete(fenced(integration_draft()))
        self.office.tick()
        detail = self.detail(cid)
        self.assertEqual(detail['panel_proposal'], integration_draft())
        self.assertEqual(detail['runs'][0]['output'], 'Revise antes de aplicar.')

        self.request('office_message', conversation_id=cid, body={'message': 'Reconsidere.', 'idempotency_key': str(uuid4())})
        self.office.tick()
        self.native.complete(fenced(integration_draft(credentials={'api_key': 'private-value-for-test'})))
        self.office.tick()
        detail = self.detail(cid)
        self.assertIsNone(detail['panel_proposal'])
        self.assertEqual(detail['messages'][-1]['text'], 'Revise antes de aplicar.')
        self.assertNotIn('private-value-for-test', '\n'.join(row[0] for row in self.office.db.execute('SELECT output FROM office_runs')))
        self.assertNotIn('private-value-for-test', '\n'.join(row[0] for row in self.office.db.execute('SELECT text FROM office_messages')))
        self.assertTrue(all(call[2] is None for call in self.native.calls if call[1] == 'POST'))

    def test_latest_completed_output_only_and_drafts_never_dispatch_writes(self):
        _, created = self.create(purpose='panel_assistant')
        cid = created['conversation_id']
        self.office.tick()
        self.native.complete(fenced(PROPOSALS[2]))
        self.office.tick()
        detail = self.detail(cid)
        self.assertEqual(detail['panel_proposal'], PROPOSALS[2])
        self.assertIsNone(detail['agent_proposal'])
        self.assertEqual(detail['messages'][-1]['text'], 'Revise antes de aplicar.')
        self.assertEqual(detail['runs'][0]['output'], 'Revise antes de aplicar.')
        self.assertIn('```panel-config', self.office.db.execute('SELECT output FROM office_runs').fetchone()[0])
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.assertEqual(self.detail(cid)['panel_proposal'], PROPOSALS[2])
        self.request('office_message', conversation_id=cid, body={'message': 'Reconsidere.', 'idempotency_key': str(uuid4())})
        self.office.tick()
        self.assertEqual(self.detail(cid)['panel_proposal'], PROPOSALS[2])
        self.native.complete('Qual resultado você prefere?')
        self.office.tick()
        self.assertIsNone(self.detail(cid)['panel_proposal'])
        self.assertEqual(self.office.bindings[(ORG_A, AGENT_A)], frozenset(self.config['bindings'][0]['profiles']))
        self.assertTrue(all(call[2] is not None or set(call[4]) == {'input', 'session_id', 'instructions'}
                            for call in self.native.calls if call[1] == 'POST'))

    def test_invalid_or_failed_blocks_remain_visible(self):
        for status, output in (('completed', fenced({'kind': 'profile_update', 'values': {'token': 'invalid'}})),
                               ('failed', fenced(PROPOSALS[0])), ('cancelled', fenced(PROPOSALS[1]))):
            _, created = self.create(purpose='panel_assistant')
            self.office.tick()
            for run in self.native.runs.values():
                if run['status'] == 'running':
                    run.update(status=status, output=output)
            self.office.tick()
            detail = self.detail(created['conversation_id'])
            self.assertIsNone(detail['panel_proposal'])
            self.assertEqual(detail['messages'][-1]['text'], output)
            self.assertEqual(detail['runs'][0]['output'], output)

    def test_large_escaped_soul_roundtrips_and_normal_chat_is_unchanged(self):
        _, created = self.create(purpose='panel_assistant')
        proposal = {'kind': 'profile_create', 'values': PROFILE | {'soul': '😀' * 12000}}
        self.office.tick()
        self.native.complete(fenced(proposal))
        self.office.tick()
        self.assertEqual(self.detail(created['conversation_id'])['panel_proposal'], proposal)
        _, normal = self.create()
        self.office.tick()
        submission = next(call for call in reversed(self.native.calls) if call[1] == 'POST' and call[2] is None)
        self.assertNotIn(PANEL_ASSISTANT_INSTRUCTIONS, submission[4]['instructions'])
        output = fenced(PROPOSALS[0])
        self.native.complete(output)
        self.office.tick()
        detail = self.detail(normal['conversation_id'])
        self.assertIsNone(detail['panel_proposal'])
        self.assertEqual(detail['messages'][-1]['text'], output)


if __name__ == '__main__':
    unittest.main()
