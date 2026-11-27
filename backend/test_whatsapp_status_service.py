from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from uuid import uuid4
from unittest.mock import Mock

from backend.operations import BrokerError, OperationClient
from backend.whatsapp_status_service import ExistingWhatsAppStatus, server


class Response:
    status = 200
    def __init__(self, data): self.raw = json.dumps(data).encode()
    def read(self, count): return self.raw[:count]


class Connection:
    def __init__(self, response): self.response, self.calls, self.closed = response, [], False
    def request(self, *args, **kwargs): self.calls.append((args, kwargs))
    def getresponse(self): return self.response
    def close(self): self.closed = True


class ExistingStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(); self.path = self.root / 'gateway_state.json'
        self.now = 1800000000
        self.org, self.agent, self.actor = (str(uuid4()) for _ in range(3))
        self.session = str(self.root / 'session')
        self.data = dict(gateway_state='running', updated_at=datetime.fromtimestamp(self.now, timezone.utc).isoformat(),
                         platforms={'whatsapp': {'state': 'connected'}})
        self.write()
        self.connection = Connection(Response(dict(status='connected', session=self.session,
                                                   private_field='NEVER_PUBLIC')))
        self.network = []
        def connect(*args, **kwargs):
            self.network.append((args, kwargs)); return self.connection
        self.observer = ExistingWhatsAppStatus(self.org, self.agent, self.path, self.session,
            clock=lambda: self.now, state_uid=os.getuid(), connection_factory=connect)

    def write(self):
        self.path.write_text(json.dumps(self.data)); self.path.chmod(0o600)

    def request(self, **kwargs):
        values = dict(operation='integration_status', organization_id=self.org,
                      agent_id=self.agent, profile_id='default', actor_id=self.actor)
        values.update(kwargs); return self.observer.request(**values)

    def test_connected_requires_fresh_gateway_and_own_live_bridge_without_side_effects(self):
        before = self.path.read_bytes()
        session = Path(self.session)
        session.mkdir()
        credentials = session / 'creds.json'
        credentials.write_text(json.dumps({'me': {'id': '12025550123:4@s.whatsapp.net'}}))
        credentials.chmod(0o600)
        result = self.request(); row = result['integrations'][0]
        self.assertEqual(row['state'], 'connected')
        self.assertEqual(row['connected_number'], '+12025550123')
        self.assertFalse(row['can_connect']); self.assertFalse(row['can_disconnect'])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.network, [(('127.0.0.1', 3000), {'timeout': 1.5})])
        self.assertEqual(self.connection.calls, [(('GET', '/health'), {})])
        self.assertTrue(self.connection.closed)
        self.assertNotIn('NEVER_PUBLIC', json.dumps(result))
        self.assertNotIn(self.session, json.dumps(result))
        self.assertNotIn(str(self.path), json.dumps(result))

    def test_foreign_session_status_auth_redirect_size_and_bad_json_never_confirm_connection(self):
        for data in (dict(status='connected', session='/other/session'),
                     dict(status='disconnected', session=self.session),
                     dict(status='connected', session=self.session, authenticated=False), []):
            self.connection.response = Response(data)
            self.assertEqual(self.request()['integrations'][0]['state'], 'error')
        self.connection.response = Response(dict(status='connected', session=self.session))
        self.connection.response.status = 302
        self.assertEqual(self.request()['integrations'][0]['state'], 'error')
        self.connection.response.status = 200; self.connection.response.raw = b'x' * 16385
        self.assertEqual(self.request()['integrations'][0]['state'], 'error')
        self.connection.response.raw = b'not json'
        self.assertEqual(self.request()['integrations'][0]['state'], 'error')
        for value in (None, 0, 'false', [], {}):
            self.connection.response = Response(dict(status='connected', session=self.session, authenticated=value))
            self.assertEqual(self.request()['integrations'][0]['state'], 'error')

    def test_gateway_stale_future_naive_and_absent_are_unknown_without_health_request(self):
        for stamp in (self.now - 76, self.now + 6):
            self.data['updated_at'] = datetime.fromtimestamp(stamp, timezone.utc).isoformat(); self.write()
            self.assertEqual(self.request()['integrations'][0]['reason_code'], 'stale_status')
        for value in ('2027-01-01', 'invalid', None):
            self.data['updated_at'] = value; self.write()
            self.assertEqual(self.request()['integrations'][0]['state'], 'error')
        self.path.unlink()
        self.assertEqual(self.request()['integrations'][0]['state'], 'error')
        self.assertEqual(self.network, [])

    def test_atomic_gateway_state_replacement_is_read_fresh(self):
        self.assertEqual(self.request()['integrations'][0]['state'], 'connected')
        self.data['platforms']['whatsapp']['state'] = 'disconnected'
        replacement = self.root / 'next.json'; replacement.write_text(json.dumps(self.data)); replacement.chmod(0o600)
        replacement.replace(self.path)
        self.assertEqual(self.request()['integrations'][0]['state'], 'disconnected')
        self.assertEqual(len(self.network), 1)

    def test_world_writable_wrong_owner_and_symlink_state_are_rejected(self):
        self.path.chmod(0o622)
        self.assertEqual(self.request()['integrations'][0]['state'], 'error')
        self.path.chmod(0o600); self.observer.state_uid = os.getuid() + 1
        self.assertEqual(self.request()['integrations'][0]['state'], 'error')
        self.observer.state_uid = os.getuid()
        real = self.root / 'real.json'; self.path.rename(real); self.path.symlink_to(real)
        self.assertEqual(self.request()['integrations'][0]['state'], 'error')
        self.assertEqual(self.network, [])

    def test_context_and_all_mutations_rejected_before_network(self):
        for changes in (dict(organization_id=str(uuid4())), dict(agent_id=str(uuid4())),
                        dict(profile_id='comercial'), dict(operation='whatsapp_connect'),
                        dict(operation='whatsapp_disconnect'), dict(operation='integration_catalog'),
                        dict(idempotency_key=str(uuid4())), dict(url='http://other'), dict(actor_id='bad')):
            with self.assertRaises(BrokerError): self.request(**changes)
        self.assertEqual(self.network, [])

    def test_native_observation_requires_matching_connected_session_and_remains_read_only(self):
        reader = Mock(); reader.read.return_value = {'per_sender_roles': False}
        self.observer.native_policy = reader
        result = self.request(operation='whatsapp_native_policy')
        self.assertEqual(result['mode'], 'native')
        self.assertEqual(result['capabilities'], dict(managed=False, can_edit=False, hot_reload=False))
        reader.read.assert_called_once()
        reader.reset_mock(); self.connection.response = Response(dict(status='connected', session='/other/session'))
        with self.assertRaises(BrokerError): self.request(operation='whatsapp_native_policy')
        reader.read.assert_not_called()

    def test_pairing_probe_requires_the_approved_running_bridge_hash_when_pinned(self):
        self.observer.bridge_hash = 'a' * 16
        self.connection.response = Response(dict(status='connected', session=self.session, scriptHash='b' * 16))
        self.assertEqual(self.request()['integrations'][0]['state'], 'error')
        self.connection.response = Response(dict(status='connected', session=self.session, scriptHash='a' * 16))
        self.assertEqual(self.request()['integrations'][0]['state'], 'connected')

    def test_group_change_requires_opt_in_and_exact_connected_session(self):
        operation = 'whatsapp_native_group_change'
        body = dict(revision='a' * 64, group_id='120363001234567890@g.us',
                    action='allow', restrict_groups=False)
        with self.assertRaises(BrokerError):
            self.request(operation=operation, body=body)
        self.assertEqual(self.network, [])
        group_rules = Mock()
        group_rules.change.return_value = 'pending_restart'
        self.observer.group_rules = group_rules
        with self.assertRaises(BrokerError):
            self.request(operation=operation, body=body, profile_id='another')
        self.assertEqual(self.network, [])
        self.assertEqual(self.request(operation=operation, body=body)['state'], 'pending_restart')
        group_rules.change.assert_called_once_with(body)
        self.connection.response = Response(dict(status='connected', session='/other/session'))
        with self.assertRaises(BrokerError):
            self.request(operation=operation, body=body)
        group_rules.change.assert_called_once()

    def test_contact_projection_shares_observation_and_write_requires_exact_session(self):
        operation = 'whatsapp_native_contact_change'
        body = dict(revision='a' * 64, phone_number='+5511999990001', action='allow')
        with self.assertRaises(BrokerError):
            self.request(operation=operation, body=body)
        self.assertEqual(self.network, [])
        self.observer.contact_rules = Mock()
        self.observer.group_rules = Mock()
        self.observer.native_policy = Mock()
        observation = ({'per_sender_roles': False}, b'config', {}, {}, {}, 0)
        self.observer.native_policy.observe.return_value = observation
        self.observer.group_rules.current.return_value = (observation[0], {'group_ids': ['120363001234567890@g.us']})
        rules = dict(state='editable', phone_numbers=[body['phone_number']], revision=body['revision'])
        self.observer.contact_rules.current.return_value = (rules, None)
        result = self.request(operation='whatsapp_native_policy')
        self.assertEqual(result['contact_rules'], rules)
        self.observer.native_policy.observe.assert_called_once_with()
        self.observer.group_rules.current.assert_called_once_with(observation)
        self.observer.contact_rules.current.assert_called_once_with(observation)
        self.observer.contact_rules.edits_enabled = False
        requests = len(self.network)
        with self.assertRaises(BrokerError):
            self.request(operation=operation, body=body)
        self.assertEqual(len(self.network), requests)
        self.observer.contact_rules.change.assert_not_called()
        self.observer.contact_rules.edits_enabled = True
        self.observer.contact_rules.change.return_value = 'pending_restart'
        self.assertEqual(self.request(operation=operation, body=body)['state'], 'pending_restart')
        self.connection.response = Response(dict(status='connected', session='/other/session'))
        with self.assertRaises(BrokerError):
            self.request(operation=operation, body=body)
        self.observer.contact_rules.change.assert_called_once_with(body)

    @unittest.skipUnless(hasattr(socket, 'SO_PEERCRED'), 'Linux Unix peer credentials')
    def test_real_unix_status_wire_and_rejected_mutation(self):
        path = self.root / 'broker.sock'
        with server(self.observer, path, os.getuid()) as listener:
            worker = threading.Thread(target=listener.serve_forever); worker.start()
            try:
                client = OperationClient(path)
                result = client.request('integration_status', self.org, self.agent, actor_id=self.actor)
                self.assertEqual(result['integrations'][0]['state'], 'connected')
                with self.assertRaises(BrokerError):
                    client.request('whatsapp_disconnect', self.org, self.agent, actor_id=self.actor)
            finally: listener.shutdown(); worker.join(timeout=3)


if __name__ == '__main__': unittest.main()
