import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from backend.broker import ControlBroker, NativeCron
from backend.operations import BrokerError
from backend.test_platform import AGENT_A, ORG_A, USER_A


class RoutineCreateTests(TestCase):
    def setUp(self):
        try:
            native = NativeCron()
        except ImportError:
            self.skipTest('Requires the packaged Hermes cron runtime')
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home = Path(root.name) / 'profile'
        self.home.mkdir()
        self.native = native
        self.audit = Path(root.name) / 'audit.sqlite'
        self.body = {'name': 'Conferir rotina no Hermes',
                     'schedule': {'expression': '0 9 1 1 *', 'timezone': 'America/Sao_Paulo'},
                     'idempotency_key': str(uuid4())}
        self.entry = {'organization_id': ORG_A, 'agent_id': AGENT_A,
                      'hermes_home': str(self.home), 'routine_creation': True}

    def broker(self, entry=None):
        broker = ControlBroker([entry or self.entry], self.audit, self.native)
        self.addCleanup(broker.audit.close)
        return broker

    def create(self, broker, body=None):
        return broker.request('routine_create', ORG_A, AGENT_A, profile_id='default',
                              actor_id=USER_A, body=body or self.body)

    def test_native_create_pause_and_same_id_after_reopen(self):
        broker = self.broker()
        initial = broker.request('snapshot', ORG_A, AGENT_A, profile_id='default')
        self.assertTrue(initial['capabilities']['create_routines'])
        row = self.create(broker)
        job_id = row['command']['job_id']
        self.assertEqual(row['routines'][0]['state'], 'scheduled')
        with self.native.jobs.use_cron_store(self.home):
            stored = self.native.jobs.get_job(job_id)
            self.assertEqual(stored['deliver'], 'local')
            self.native.jobs.pause_job(job_id)
        resumed = self.broker()
        updated = self.create(resumed)
        self.assertTrue(updated['command']['replayed'])
        self.assertEqual([item['id'] for item in updated['routines']], [job_id])
        self.assertFalse(updated['routines'][0]['enabled'])
        self.assertEqual(updated['routines'][0]['state'], 'paused')
        with self.assertRaises(BrokerError) as error:
            self.create(resumed, self.body | {'name': 'Changed under same key'})
        self.assertEqual(error.exception.code, 'idempotency_conflict')

    def test_recovers_a_native_write_even_if_the_response_was_lost(self):
        broker = self.broker()
        actual_create = self.native.create

        def disconnected(change, fingerprint):
            actual_create(change, fingerprint)
            raise TimeoutError

        with patch.object(self.native, 'create', side_effect=disconnected):
            with self.assertRaises(TimeoutError):
                self.create(broker)
        with patch.object(self.native, 'create', side_effect=AssertionError('Must not duplicate')):
            recovered = self.create(self.broker())
        self.assertEqual(len(recovered['routines']), 1)
        self.assertEqual(recovered['routines'][0]['id'], recovered['command']['job_id'])

    def test_opt_in_is_required(self):
        with self.assertRaises(BrokerError) as error:
            self.create(self.broker(self.entry | {'routine_creation': False}))
        self.assertEqual(error.exception.code, 'not_found')
