import tempfile
import unittest
from pathlib import Path
from backend.clickup_task_service import ClickUpTaskService
from backend.operations import BrokerError


class Fixture:
    def __init__(self):
        self.tasks = {}
        self.writes = 0
        self.allowed = True
        self.fail_readback = False

    def authorize(self, scope, actor, operation, list_id):
        if not self.allowed or (scope, actor, list_id) != ('org/profile', 'person', '123'):
            raise BrokerError('access_denied', 403)
        return 'account', 'user', self.proxy

    def proxy(self, method, path, request):
        endpoint, verb = request['endpoint'], request['method']
        if endpoint.endswith('/list/123'):
            return {'status': 200, 'data': {'id': '123', 'name': 'Equipe', 'archived': False}}
        if verb == 'POST':
            self.writes += 1
            self.tasks['t1'] = {'id': 't1', 'name': request['body']['name'], 'list': {'id': '123'}}
            return {'status': 201, 'data': self.tasks['t1']}
        if verb == 'PUT':
            self.writes += 1
            self.tasks['t1'].update(request['body'])
            return {'status': 200, 'data': self.tasks['t1']}
        if self.fail_readback and self.writes:
            return {'status': 500, 'data': {}}
        return {'status': 200, 'data': self.tasks.get(endpoint.rsplit('/', 1)[-1], {})}


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fx = Fixture()
        self.service = ClickUpTaskService(Path(self.tmp.name) / 'commands.db', self.fx.authorize)
        self.addCleanup(self.service.db.close)

    def prepare(self, key, operation, args, list_id='123'):
        return self.service.prepare('org/profile', 'person', key, operation, list_id, args)

    def confirm(self, key, proposal):
        return self.service.confirm('org/profile', 'person', key, proposal['confirmation'])

    def test_create_edit_readback_and_replay(self):
        p = self.prepare('one', 'create', {'name': 'Primeira'})
        self.assertEqual(p['destination']['name'], 'Equipe')
        created = self.confirm('one', p)
        self.assertEqual(created['url'], 'https://app.clickup.com/t/t1')
        self.assertEqual(self.confirm('one', p), created)
        p2 = self.prepare('two', 'update', {'task_id': created['id'], 'name': 'Editada'})
        self.assertEqual(p2['destination']['task_id'], created['id'])
        self.assertEqual(self.confirm('two', p2)['name'], 'Editada')
        self.assertEqual(self.fx.writes, 2)

    def test_unauthorized_or_changed_destination_never_writes(self):
        with self.assertRaises(BrokerError): self.prepare('one', 'create', {'name': 'A'}, '999')
        p = self.prepare('one', 'create', {'name': 'A'})
        self.fx.allowed = False
        with self.assertRaises(BrokerError): self.confirm('one', p)
        self.assertEqual(self.fx.writes, 0)
        self.fx.allowed = True
        self.fx.tasks['t1'] = {'id': 't1', 'name': 'A', 'list': {'id': '999'}}
        with self.assertRaises(BrokerError): self.prepare('two', 'update', {'task_id': 't1', 'name': 'B'})
        self.assertEqual(self.fx.writes, 0)

    def test_uncertain_write_is_never_retried(self):
        p = self.prepare('one', 'create', {'name': 'A'})
        self.fx.fail_readback = True
        for _ in range(2):
            with self.assertRaises(BrokerError) as exc: self.confirm('one', p)
            self.assertEqual(exc.exception.code, 'clickup_write_unconfirmed')
        self.assertEqual(self.fx.writes, 1)

    def test_idempotency_key_cannot_change_payload(self):
        self.prepare('one', 'create', {'name': 'A'})
        with self.assertRaises(BrokerError): self.prepare('one', 'create', {'name': 'B'})
        self.assertEqual(self.fx.writes, 0)


if __name__ == '__main__': unittest.main()
