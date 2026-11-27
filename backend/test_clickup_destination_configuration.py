"""Fixture coverage for owner-managed ClickUp task destinations."""
import json
import unittest
from uuid import uuid4

import httpx

from backend import clickup_office as clickup
from backend import integration_capabilities as access
from backend.operations import BrokerError
from backend.test_clickup_office import ClickUpOfficeAcceptanceTests, LIST_ID, PROFILE, ORG
from backend.test_platform import USER_B


class ClickUpDestinationConfigurationTests(ClickUpOfficeAcceptanceTests):
    WORKSPACE_ID = '901'
    SPACE_ID = '902'
    FOLDER_ID = '903'

    def provider(self, request):
        path = request.url.path.removeprefix('/api/v3.1')
        payload = json.loads(request.content) if request.content else {}
        if path == '/tools/execute/proxy' and payload.get('method') == 'GET':
            endpoint = payload['endpoint']
            if endpoint.endswith('/api/v2/team'):
                return httpx.Response(200, json={'status': 200, 'data': {'teams': [
                    {'id': self.WORKSPACE_ID, 'name': 'Doers'}]}})
            if endpoint.endswith('/list/9999'):
                return httpx.Response(200, json={'status': 200, 'data': {
                    'id': '9999', 'name': 'Posterior ao recorte', 'archived': False,
                    'space': {'id': self.SPACE_ID, 'name': 'Operações'},
                    'folder': {'id': self.FOLDER_ID, 'name': 'Clientes'},
                }})
            if endpoint.endswith('/list/999'):
                return httpx.Response(200, json={'status': 404, 'data': {}})
            if endpoint.endswith(f'/team/{self.WORKSPACE_ID}/space'):
                self.assertEqual(payload['parameters'], [
                    {'name': 'archived', 'value': 'false', 'type': 'query'}])
                return httpx.Response(200, json={'status': 200, 'data': {'spaces': [
                    {'id': self.SPACE_ID, 'name': 'Operações'}]}})
            if endpoint.endswith(f'/space/{self.SPACE_ID}/list'):
                self.assertEqual(payload['parameters'], [
                    {'name': 'archived', 'value': 'false', 'type': 'query'}])
                return httpx.Response(200, json={'status': 200, 'data': {'lists': [
                    {'id': LIST_ID, 'name': 'Equipe', 'archived': False}]}})
            if endpoint.endswith(f'/space/{self.SPACE_ID}/folder'):
                self.assertEqual(payload['parameters'], [
                    {'name': 'archived', 'value': 'false', 'type': 'query'}])
                return httpx.Response(200, json={'status': 200, 'data': {'folders': [
                    {'id': self.FOLDER_ID, 'name': 'Clientes'}]}})
            if endpoint.endswith(f'/folder/{self.FOLDER_ID}/list'):
                self.assertEqual(payload['parameters'], [
                    {'name': 'archived', 'value': 'false', 'type': 'query'}])
                return httpx.Response(200, json={'status': 200, 'data': {'lists': [
                    {'id': '456', 'name': 'Implantação', 'archived': False}]}})
        return super().provider(request)

    def destination(self):
        return self.request('GET', '/integrations/clickup/destination')

    def save_destination(self, body):
        return self.request('POST', '/integrations/clickup/destination', json=body)

    def revoke_destination(self, body):
        return self.request('POST', '/integrations/clickup/destination/revoke', json=body)

    def test_owner_discovers_selects_replays_and_projects_destination_to_steve(self):
        inherited = self.destination()
        self.assertEqual((inherited['state'], inherited['origin'], inherited['revision']),
                         ('selected', 'binding', 0))
        all_lists = self.request('GET', '/integrations/clickup/destination/lists')
        self.assertEqual([row['list_id'] for row in all_lists['lists']], [LIST_ID, '456'])
        self.assertEqual(all_lists['lists'][1]['folder_id'], self.FOLDER_ID)
        discovered = self.request('GET', '/integrations/clickup/destination/lists', params={'query': 'equipe'})
        self.assertEqual([row['list_id'] for row in discovered['lists']], [LIST_ID])
        self.assertFalse(discovered['truncated'])
        body = {'list_id': LIST_ID, 'expected_revision': 0, 'idempotency_key': str(uuid4())}
        selected = self.save_destination(body)
        self.assertEqual((selected['state'], selected['origin'], selected['revision']),
                         ('selected', 'owner', 1))
        self.assertEqual(self.save_destination(body), selected)
        capability = self.clickup_capability()
        self.assertEqual(capability['destination'], selected['destination'])
        self.assertEqual(capability['destination_revision'], 1)
        self.assertNotIn(self.clickup_account, json.dumps(capability))
        self.assertNotIn('PRIVATE_TOKEN_FIXTURE', json.dumps(selected))

    def test_tombstone_blocks_prepared_write_and_survives_disconnect_reconnect(self):
        selected = self.save_destination({'list_id': LIST_ID, 'expected_revision': 0,
                                          'idempotency_key': str(uuid4())})
        run, args = self.turn(), {'list_id': LIST_ID, 'name': 'Não criar'}
        prepared = self.tools.request(access.PREPARE_OPERATION, None, None,
            session_id=run['native_session'], profile_id=PROFILE, tool_name=clickup.CREATE, arguments=args)
        key = str(uuid4())
        self.approve_clickup(run, key, clickup.confirmation_text(
            prepared['sender'], prepared['account_ref'], clickup.CREATE, args))
        revoked = self.revoke_destination({'expected_revision': selected['revision'],
                                           'idempotency_key': str(uuid4())})
        self.assertEqual((revoked['state'], revoked['origin'], revoked['destination'], revoked['operations']),
                         ('revoked', 'revoked', None, []))
        with self.assertRaises(BrokerError) as denied:
            self.tools.request(access.WRITE_OPERATION, None, None, session_id=run['native_session'],
                profile_id=PROFILE, tool_name=clickup.CREATE, arguments=args,
                account_ref=prepared['account_ref'], sender=prepared['sender'], request_id=key)
        self.assertEqual(denied.exception.code, 'integration_authorization_required')
        self.assertEqual(self.clickup_writes, 0)
        self.request('POST', '/integrations/clickup/disconnect', json={'idempotency_key': str(uuid4())})
        self.clickup_account = self.connect_clickup()
        self.assertEqual((self.destination()['state'], self.destination()['origin']), ('revoked', 'revoked'))

    def test_selection_revalidates_exact_list_beyond_discovery_cut_and_explains_missing_id(self):
        selected = self.save_destination({'list_id': '9999', 'expected_revision': 0,
                                          'idempotency_key': str(uuid4())})
        self.assertEqual(selected['destination']['name'], 'Posterior ao recorte')
        self.assertEqual(selected['destination']['folder_id'], self.FOLDER_ID)
        missing = self.client.post(self.base_path + '/integrations/clickup/destination',
            headers=self.headers, params={'organization_id': ORG, 'profile_id': PROFILE}, json={
                'list_id': '999', 'expected_revision': 1, 'idempotency_key': str(uuid4())})
        self.assertEqual(missing.status_code, 409, missing.text)
        self.assertEqual(missing.json()['detail']['code'], 'clickup_destination_not_found')

    def test_roles_account_actor_and_multiple_legacy_lists_fail_closed(self):
        path = self.base_path + '/integrations/clickup/destination'
        query = {'organization_id': ORG, 'profile_id': PROFILE}
        for role in ('operator', 'viewer'):
            self.role = role
            read = self.client.get(path, headers=self.headers, params=query)
            self.assertEqual(read.status_code, 200, read.text)
            self.assertTrue(read.json()['read_only'])
            self.assertIsNone(read.json()['destination'])
            self.assertEqual(self.client.get(path + '/lists', headers=self.headers,
                                             params=query).status_code, 403)
            write = self.client.post(path, headers=self.headers, params=query, json={
                'list_id': LIST_ID, 'expected_revision': 0, 'idempotency_key': str(uuid4())})
            self.assertEqual(write.status_code, 403, write.text)
        self.role = 'owner'
        selected = self.save_destination({'list_id': LIST_ID, 'expected_revision': 0,
                                          'idempotency_key': str(uuid4())})
        self.request('POST', '/integrations/clickup/disconnect', json={'idempotency_key': str(uuid4())})
        self.clickup_account = self.connect_clickup()
        changed = self.destination()
        self.assertEqual((changed['state'], changed['destination']), ('account_changed', selected['destination']))
        other = self.integrations.request(access.CAPABILITY_OPERATION, ORG, changed['agent_id'],
            profile_id=PROFILE, actor_id=USER_B, context=access.OFFICE_CHAT, integration_id='clickup')
        self.assertIsNone(other.get('destination'))
        store = self.hosted.hosted.stores[PROFILE]
        store.db.execute('DELETE FROM composio_clickup_destinations WHERE scope=?', (store.scope_key,))
        store.clickup_lists = frozenset((LIST_ID, '456'))
        snapshot = self.destination()
        self.assertEqual((snapshot['state'], snapshot['origin'], snapshot['destination'], snapshot['operations']),
                         ('unselected', 'binding', None, []))


class ClickUpDestinationDiscoveryTests(unittest.TestCase):
    def test_exact_list_revalidation_accepts_optional_incomplete_hierarchy_only(self):
        def response(data):
            def proxy(_method, _path, _request):
                return {'status': 200, 'data': data}
            return proxy

        folderless = clickup.read_configured_list(response({
            'id': '123', 'name': 'Sem pasta', 'archived': False,
            'space': {'id': '902'}, 'folder': {'hidden': True, 'id': None, 'name': 'hidden'},
        }), 'ca', 'actor', '123')
        self.assertEqual(folderless, {'list_id': '123', 'name': 'Sem pasta', 'origin': 'owner'})
        partial = clickup.read_configured_list(response({
            'id': '123', 'name': 'Lista', 'archived': False,
            'space': {'id': '902', 'name': 'Operações'},
            'folder': {'hidden': True, 'id': 'folderless', 'name': ''},
        }), 'ca', 'actor', '123')
        self.assertEqual((partial['space_id'], partial.get('folder_id')), ('902', None))
        with self.assertRaises(BrokerError) as wrong:
            clickup.read_configured_list(response({'id': '456', 'name': 'Outra'}),
                                         'ca', 'actor', '123')
        self.assertEqual(wrong.exception.code, 'integration_response_invalid')

    def test_folderless_foldered_and_global_request_budget_are_explicit(self):
        calls = []

        def proxy(_method, _path, request):
            endpoint = request['endpoint']
            calls.append(endpoint)
            if endpoint.endswith('/team'):
                return {'status': 200, 'data': {'teams': [{'id': '1', 'name': 'Doers'}]}}
            if '/team/1/space' in endpoint:
                return {'status': 200, 'data': {'spaces': [
                    {'id': str(index + 10), 'name': f'Espaço {index}'} for index in range(50)]}}
            if endpoint.endswith('/folder'):
                return {'status': 200, 'data': {'folders': []}}
            if '/space/' in endpoint and endpoint.endswith('/list'):
                space = endpoint.split('/space/')[1].split('/')[0]
                return {'status': 200, 'data': {'lists': [
                    {'id': str(int(space) + 1000), 'name': 'Sem pasta', 'archived': False}]}}
            raise AssertionError(endpoint)

        result = clickup.discover_lists(proxy, 'ca', 'actor')
        self.assertTrue(result['truncated'])
        self.assertEqual(len(calls), clickup.MAX_DISCOVERY_REQUESTS)
        self.assertTrue(result['lists'])


if __name__ == '__main__':
    unittest.main()
