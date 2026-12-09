import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from scripts.communication_fixture import (
    AgentIdentity, AgentSession, BINDING_ID, CommunicationFixture, EDITOR, OPERATOR, OTHER_AGENT, OTHER_BINDING_ID,
    OTHER_ORG, PILOT_ORG,
)


create_fixture_app = import_module('scripts.serve-communication-fixture').create_fixture_app
CONTEXT_PATH = '/api/communication/context'


def conversation(data):
    return next(item for item in data['conversations'] if item['id'] == 'canal-geral')


def root_message(data):
    return next(item for item in conversation(data)['messages'] if item['id'] == 'msg-roteiro')


def version(resource):
    return {'id': resource['id'], 'revision': resource['revision']}


class CommunicationFixtureTests(unittest.TestCase):
    def setUp(self):
        self.gate = self.enterContext(patch.dict(os.environ, {'DOERS_CONVERSATIONS_PILOT_ORGS': PILOT_ORG}))
        self.fixture = CommunicationFixture()
        self.client = self.enterContext(TestClient(create_fixture_app(self.fixture), base_url='http://127.0.0.1:8765'))

    def context(self, org=PILOT_ORG):
        return self.client.get(CONTEXT_PATH, params={'organization_id': org})

    def post(self, operation, command, org=PILOT_ORG):
        return self.client.post('/api/communication/commands/' + operation, params={'organization_id': org}, json=command)

    def query_agent(self, identity):
        return self.fixture.invoke_chat_tool(self.fixture.open_agent_session(identity), 'doers_chat_query', {'operation': 'context.get'})

    def agent_command(self, identity, operation, command):
        session = self.fixture.open_agent_session(identity)
        return self.fixture.invoke_chat_tool(session, 'doers_chat_execute', dict(command, operation=operation))

    def reply(self, snapshot, *, key='reply-1', text='Abertura revisada.'):
        return {'target': {'conversation_id': conversation(snapshot)['id'], 'message_id': root_message(snapshot)['id']},
                'payload': {'text': text}, 'idempotency_key': key,
                'expected_revision': {'conversation': version(conversation(snapshot)), 'root': version(root_message(snapshot))}}

    def test_context_listing_and_revocation_apply_same_gate(self):
        organizations = self.client.get('/api/organizations').json()['organizations']
        self.assertEqual({org['id']: org['communication_pilot'] for org in organizations}, {PILOT_ORG: True, OTHER_ORG: False})
        first = self.context()
        self.assertEqual((first.status_code, first.headers['cache-control']), (200, 'no-store'))
        self.assertEqual(first.json()['organization']['id'], PILOT_ORG)
        self.assertEqual(self.context(OTHER_ORG).json()['detail']['code'], 'module_disabled')
        self.assertEqual(self.post('thread.reply', {}, org=OTHER_ORG).status_code, 404)
        with self.assertRaises(HTTPException) as denied:
            self.query_agent(OTHER_AGENT.agent)
        self.assertEqual(denied.exception.detail['code'], 'module_disabled')

        command = self.reply(first.json())
        accepted = self.post('thread.reply', command).json()
        self.gate['DOERS_CONVERSATIONS_PILOT_ORGS'] = OTHER_ORG
        self.assertEqual(self.context().status_code, 404)
        self.assertEqual(self.post('thread.reply', command).status_code, 404)
        with self.assertRaises(HTTPException) as denied:
            self.agent_command(OPERATOR.agent, 'thread.reply', command)
        self.assertEqual(denied.exception.detail['code'], 'module_disabled')
        self.assertEqual(self.context(OTHER_ORG).status_code, 200)
        self.assertEqual(len(root_message(self.context(OTHER_ORG).json())['replies']), 0)
        self.assertEqual(self.query_agent(OTHER_AGENT.agent)['organization']['id'], OTHER_ORG)

        self.gate['DOERS_CONVERSATIONS_PILOT_ORGS'] = PILOT_ORG
        self.assertEqual(self.context().json(), accepted)
        self.assertEqual(len(self.fixture.audit), 1)

    def test_recipient_catalog_uses_only_members_visible_to_the_current_actor(self):
        recipients = self.context().json()['recipients']
        self.assertIn({'id': 'pessoa-caio', 'name': 'Caio Mendes'}, recipients)
        self.assertNotIn('pessoa-lia', {item['id'] for item in recipients})
        self.assertEqual(len({item['id'] for item in recipients}), len(recipients))

        self.gate['DOERS_CONVERSATIONS_PILOT_ORGS'] = f'{PILOT_ORG},{OTHER_ORG}'
        self.assertEqual(self.context(OTHER_ORG).json()['recipients'], [{'id': 'perfil-operacoes', 'name': 'Ari (operacoes)'}])
        self.assertNotIn(OPERATOR.id, {item['id'] for item in self.query_agent(OPERATOR.agent)['recipients']})

    def test_human_and_exact_agent_sessions_share_command_result_and_keep_actor_scope(self):
        response = self.context().json()
        human = self.reply(response)
        self.assertEqual(self.post('thread.reply', human).status_code, 200)

        for principal in (OPERATOR, EDITOR):
            snapshot = self.query_agent(principal.agent)
            self.assertEqual(snapshot['actor'], principal.display())
            self.assertNotIn('dm-marina', [item['id'] for item in snapshot['conversations']])
            self.assertNotIn('unread_from', conversation(snapshot))
            agent_command = self.reply(snapshot, text='Ari conferiu o roteiro.')
            result = self.agent_command(principal.agent, 'thread.reply', agent_command)
            self.assertEqual(root_message(result)['replies'][-1]['author'], principal.display())
            self.assertEqual(self.agent_command(principal.agent, 'thread.reply', agent_command), result)
            with self.assertRaises(HTTPException) as conflict:
                self.agent_command(principal.agent, 'thread.reply', dict(agent_command, payload={'text': 'Alterado'}))
            self.assertEqual(conflict.exception.detail['code'], 'idempotency_conflict')

        admitted = root_message(self.context().json())['replies'][-3:]
        self.assertEqual([message['author']['id'] for message in admitted], [response['actor']['id'], OPERATOR.id, EDITOR.id])
        self.assertEqual([(entry['organization_id'], entry['binding_id'], entry['profile_id']) for entry in self.fixture.audit],
                         [(PILOT_ORG, None, None), (PILOT_ORG, BINDING_ID, 'operacoes'), (PILOT_ORG, BINDING_ID, 'editorial')])
        self.assertNotIn('Ari conferiu', str(self.fixture.audit))
        for identity in (AgentIdentity(PILOT_ORG, BINDING_ID, 'default'),
                         AgentIdentity(PILOT_ORG, OTHER_BINDING_ID, 'operacoes'),
                         AgentIdentity(OTHER_ORG, BINDING_ID, 'operacoes'),
                         AgentIdentity(OTHER_ORG, OTHER_BINDING_ID, 'editorial')):
            with self.assertRaises(HTTPException) as denied:
                self.query_agent(identity)
            self.assertEqual(denied.exception.status_code, 404)
        with self.assertRaises(HTTPException) as forged:
            self.fixture.invoke_chat_tool(AgentSession(OPERATOR.agent), 'doers_chat_query', {'operation': 'context.get'})
        self.assertEqual(forged.exception.status_code, 404)

    def test_revision_conflicts_replay_and_concurrent_commands(self):
        snapshot = self.context().json()
        command = self.reply(snapshot)
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda _: self.fixture.human_command(PILOT_ORG, 'thread.reply', command), range(4)))
        self.assertEqual(len(self.fixture.audit), 1)
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(len(root_message(results[0])['replies']), len(root_message(snapshot)['replies']) + 1)

        # Simulate a distinct edit advancing the root revision between snapshot and retry.
        root_message({'conversations': self.fixture._conversations[PILOT_ORG]})['revision'] += 1
        replay = self.post('thread.reply', command)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(root_message(replay.json())['revision'], root_message(snapshot)['revision'] + 1)
        stale = self.post('thread.reply', dict(command, idempotency_key='new-key'))
        self.assertEqual((stale.status_code, stale.json()['detail']['code']), (409, 'revision_conflict'))
        missing = self.post('thread.reply', {k: v for k, v in command.items() if k != 'expected_revision'})
        self.assertEqual(missing.status_code, 422)
        missing_root = self.post('thread.reply', dict(command, idempotency_key='no-root',
                                 expected_revision={'conversation': command['expected_revision']['conversation']}))
        self.assertEqual(missing_root.status_code, 422)
        self.assertEqual(len(self.fixture.audit), 1)

    def test_reaction_set_is_scoped_to_each_actor_and_message_post_uses_conversation_revision(self):
        snapshot = self.context().json()
        conv = conversation(snapshot)
        message = root_message(snapshot)
        reaction = {'target': {'conversation_id': conv['id'], 'message_id': message['id']},
                    'expected_revision': {'conversation': version(conv), 'message': version(message)},
                    'payload': {'emoji': '👍', 'active': True}, 'idempotency_key': 'react-1'}
        activated = root_message(self.post('reaction.set', reaction).json())['reactions']
        self.assertEqual(activated, [{'emoji': '👍', 'count': 3, 'active': True}])
        self.assertEqual(root_message(self.query_agent(EDITOR.agent))['reactions'], [{'emoji': '👍', 'count': 3, 'active': False}])
        reaction['payload']['active'] = False
        reaction['idempotency_key'] = 'react-2'
        cleared = root_message(self.post('reaction.set', reaction).json())['reactions']
        self.assertEqual(cleared, [{'emoji': '👍', 'count': 2, 'active': False}])
        reply = message['replies'][0]
        nested_reaction = {'target': dict(reaction['target'], root_id=message['id'], message_id=reply['id']),
                           'expected_revision': dict(reaction['expected_revision'], root=version(message), message=version(reply)),
                           'payload': {'emoji': '👍', 'active': True}, 'idempotency_key': 'react-to-reply'}
        nested_result = self.agent_command(OPERATOR.agent, 'reaction.set', nested_reaction)
        self.assertEqual(root_message(nested_result)['replies'][0]['reactions'], [{'emoji': '👍', 'count': 1, 'active': True}])
        posted = self.post('message.post', {'target': {'conversation_id': conv['id']},
                           'expected_revision': {'conversation': version(conv)}, 'payload': {'text': 'Nova mensagem.'},
                           'idempotency_key': 'post-1'}).json()
        self.assertEqual(conversation(posted)['messages'][-1]['text'], 'Nova mensagem.')
        self.assertEqual(conversation(posted)['revision'], conv['revision'])
