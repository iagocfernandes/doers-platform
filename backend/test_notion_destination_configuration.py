"""Fixture coverage for owner-managed Notion task destinations."""
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend import integration_capabilities as access
from backend import notion_office as notion
from backend.operations import BrokerError
from backend.test_notion_office_flow import (
    NotionOfficeAcceptanceTests, DATA_SOURCE_ID, DATABASE_ID, PROFILE, ORG,
)
from backend.test_platform import USER_B


class NotionDestinationConfigurationTests(NotionOfficeAcceptanceTests):
    def destination(self):
        return self.request('GET', '/integrations/notion/destination')

    def save_destination(self, body):
        return self.request('POST', '/integrations/notion/destination', json=body)

    def revoke_destination(self, body):
        return self.request('POST', '/integrations/notion/destination/revoke', json=body)

    def test_owner_discovers_selects_replays_and_projects_destination_to_steve(self):
        inherited = self.destination()
        self.assertEqual((inherited['state'], inherited['origin'], inherited['revision']),
                         ('selected', 'binding', 0))
        self.assertEqual(inherited['destination']['source_id'], DATA_SOURCE_ID)
        self.assertEqual([row['id'] for row in inherited['operations']], [notion.CREATE, notion.UPDATE])
        discovered = self.request('GET', '/integrations/notion/destination/sources',
                                  params={'query': 'Projetos'})
        self.assertEqual(len(discovered['sources']), 1)
        self.assertEqual(discovered['sources'][0]['database_id'], DATABASE_ID)
        self.assertFalse(discovered['truncated'])
        body = {'source_id': DATA_SOURCE_ID, 'expected_revision': 0,
                'idempotency_key': str(uuid4())}
        selected = self.save_destination(body)
        self.assertEqual((selected['state'], selected['origin'], selected['revision']),
                         ('selected', 'owner', 1))
        self.assertEqual(self.save_destination(body), selected)
        capability = self.notion_capability()
        self.assertEqual(capability['destination'], selected['destination'])
        self.assertEqual(capability['destination_revision'], 1)
        self.assertNotIn(self.notion_account, json.dumps(capability))
        self.assertNotIn('PRIVATE_TOKEN_FIXTURE', json.dumps(selected))

    def test_revocation_tombstones_binding_and_blocks_existing_confirmation(self):
        selected = self.save_destination({'source_id': DATA_SOURCE_ID, 'expected_revision': 0,
                                          'idempotency_key': str(uuid4())})
        run = self.turn()
        args = self.create_args('Não criar após revogação')
        prepared = self.tools.request(access.PREPARE_OPERATION, None, None,
            session_id=run['native_session'], profile_id=PROFILE, tool_name=notion.CREATE, arguments=args)
        key = str(uuid4())
        self.approve_notion(run, key, notion.confirmation_text(
            prepared['sender'], prepared['account_ref'], notion.CREATE, args))
        revoked = self.revoke_destination({'expected_revision': selected['revision'],
                                           'idempotency_key': str(uuid4())})
        self.assertEqual((revoked['state'], revoked['origin'], revoked['destination']),
                         ('revoked', 'revoked', None))
        self.assertEqual(revoked['operations'], [])
        self.assertEqual(self.destination()['state'], 'revoked')
        capability = self.notion_capability()
        self.assertIsNone(capability['destination'])
        self.assertTrue({notion.CREATE, notion.UPDATE, 'notion_read_source'}.isdisjoint(
            row['id'] for row in capability['actions']))
        with self.assertRaises(BrokerError) as raised:
            self.tools.request(access.WRITE_OPERATION, None, None, session_id=run['native_session'],
                profile_id=PROFILE, tool_name=notion.CREATE, arguments=args,
                account_ref=prepared['account_ref'], sender=prepared['sender'], request_id=key)
        self.assertIn(raised.exception.code, ('integration_access_denied', 'integration_authorization_required'))
        self.assertEqual(self.notion_writes, 0)

    def test_roles_redaction_account_change_and_office_boundary_fail_closed(self):
        path = self.base_path + '/integrations/notion/destination'
        query = {'organization_id': ORG, 'profile_id': PROFILE}
        for role in ('operator', 'viewer'):
            self.role = role
            read = self.client.get(path, headers=self.headers, params=query)
            self.assertEqual(read.status_code, 200, read.text)
            self.assertTrue(read.json()['read_only'])
            self.assertIsNone(read.json()['destination'])
            self.assertEqual(read.json()['operations'], [])
            sources = self.client.get(path + '/sources', headers=self.headers, params=query)
            self.assertEqual(sources.status_code, 403, sources.text)
            response = self.client.post(path, headers=self.headers, params=query, json={
                'source_id': DATA_SOURCE_ID, 'expected_revision': 0,
                'idempotency_key': str(uuid4()),
            })
            self.assertEqual(response.status_code, 403, response.text)
            self.assertEqual(response.json()['detail']['code'], 'owner_required')
        self.role = 'owner'
        selected = self.save_destination({'source_id': DATA_SOURCE_ID, 'expected_revision': 0,
                                          'idempotency_key': str(uuid4())})
        self.request('POST', '/integrations/notion/disconnect', json={'idempotency_key': str(uuid4())})
        self.notion_account = self.connect_notion()
        changed = self.destination()
        self.assertEqual(changed['state'], 'account_changed')
        self.assertEqual(changed['destination'], selected['destination'])
        self.assertEqual(changed['operations'], [])
        changed_capability = self.notion_capability()
        self.assertIsNone(changed_capability['destination'])
        other_actor = self.integrations.request(access.CAPABILITY_OPERATION, ORG,
            changed['agent_id'], profile_id=PROFILE, actor_id=USER_B,
            context=access.OFFICE_CHAT, integration_id='notion')
        self.assertIsNone(other_actor.get('destination'))
        with self.assertRaises(BrokerError) as office:
            self.tools.request('notion_destination_save', None, None,
                session_id=self.turn()['native_session'], profile_id=PROFILE,
                source_id=DATA_SOURCE_ID, expected_revision=1, idempotency_key=str(uuid4()))
        self.assertEqual(office.exception.code, 'invalid_change')

    def test_disconnected_owner_can_revoke_and_binding_stays_tombstoned_after_reconnect(self):
        selected = self.save_destination({'source_id': DATA_SOURCE_ID, 'expected_revision': 0,
                                          'idempotency_key': str(uuid4())})
        self.request('POST', '/integrations/notion/disconnect', json={'idempotency_key': str(uuid4())})
        revoked = self.revoke_destination({'expected_revision': selected['revision'],
                                           'idempotency_key': str(uuid4())})
        self.assertEqual((revoked['state'], revoked['origin']), ('revoked', 'revoked'))
        self.notion_account = self.connect_notion()
        restored = self.destination()
        self.assertEqual((restored['state'], restored['origin'], restored['operations']),
                         ('revoked', 'revoked', []))

    def test_multiple_legacy_sources_fail_closed_until_owner_selects_one(self):
        other = '44444444-4444-4444-4444-444444444444'
        self.hosted.hosted.stores[PROFILE].notion_sources = frozenset((DATA_SOURCE_ID, other))
        snapshot = self.destination()
        self.assertEqual((snapshot['state'], snapshot['origin'], snapshot['destination'], snapshot['operations']),
                         ('unselected', 'binding', None, []))
        revoked = self.revoke_destination({'expected_revision': 0, 'idempotency_key': str(uuid4())})
        self.assertEqual((revoked['state'], revoked['origin'], revoked['destination'], revoked['operations']),
                         ('revoked', 'revoked', None, []))
        self.assertEqual(self.destination()['state'], 'revoked')

    def test_unexpected_executor_failure_rolls_back_lock_and_preserves_uncertain_receipt(self):
        selected = self.save_destination({'source_id': DATA_SOURCE_ID, 'expected_revision': 0,
                                          'idempotency_key': str(uuid4())})
        run, args = self.turn(), self.create_args('Falha inesperada')
        prepared = self.tools.request(access.PREPARE_OPERATION, None, None,
            session_id=run['native_session'], profile_id=PROFILE, tool_name=notion.CREATE, arguments=args)
        key = str(uuid4())
        self.approve_notion(run, key, notion.confirmation_text(
            prepared['sender'], prepared['account_ref'], notion.CREATE, args))
        kwargs = dict(session_id=run['native_session'], profile_id=PROFILE, tool_name=notion.CREATE,
                      arguments=args, account_ref=prepared['account_ref'], sender=prepared['sender'],
                      request_id=key)
        with patch('backend.tenant_integrations.notion.execute', side_effect=RuntimeError('fixture')):
            with self.assertRaises(BrokerError) as failure:
                self.tools.request(access.WRITE_OPERATION, None, None, **kwargs)
        self.assertEqual(failure.exception.code, 'integration_execution_uncertain')
        store = self.hosted.hosted.stores[PROFILE]
        self.assertFalse(store.db.in_transaction)
        with self.assertRaises(BrokerError) as replay:
            self.tools.request(access.WRITE_OPERATION, None, None, **kwargs)
        self.assertEqual(replay.exception.code, 'integration_execution_uncertain')
        revoked = self.revoke_destination({'expected_revision': selected['revision'],
                                           'idempotency_key': str(uuid4())})
        self.assertEqual(revoked['state'], 'revoked')


class NotionDestinationDiscoveryTests(unittest.TestCase):
    def test_incompatible_source_is_filtered_but_provider_failure_is_not_hidden(self):
        compatible_id = DATA_SOURCE_ID
        incompatible_id = '44444444-4444-4444-4444-444444444444'
        calls = []

        def proxy(_method, _path, request):
            calls.append(request['endpoint'])
            endpoint = request['endpoint']
            if endpoint.endswith('/search'):
                return {'status': 200, 'data': {'results': [
                    {'object': 'data_source', 'id': compatible_id},
                    {'object': 'data_source', 'id': incompatible_id},
                ], 'has_more': False}}
            if endpoint.endswith(compatible_id):
                return {'status': 200, 'data': NotionOfficeAcceptanceTests.data_source()}
            return {'status': 200, 'data': {
                'object': 'data_source', 'id': incompatible_id,
                'parent': {'type': 'database_id', 'database_id': DATABASE_ID},
                'title': [{'plain_text': 'Sem status'}],
                'properties': {'Name': {'name': 'Name', 'type': 'title', 'title': {}}},
            }}

        result = notion.discover_sources(proxy, 'ca_fixture', 'doers_fixture')
        self.assertEqual([row['source_id'] for row in result['sources']], [compatible_id])
        self.assertEqual(len(calls), 3)

        def unavailable(_method, _path, request):
            if request['endpoint'].endswith('/search'):
                return proxy(_method, _path, request)
            return {'status': 503, 'data': {}}

        with self.assertRaises(BrokerError) as error:
            notion.discover_sources(unavailable, 'ca_fixture', 'doers_fixture')
        self.assertEqual(error.exception.code, 'integration_response_invalid')


if __name__ == '__main__':
    unittest.main()
