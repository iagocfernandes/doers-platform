"""Versioned creation plans remain scoped and replayable across retries."""
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from backend.agent_profiles import AgentProfiles, creation_preset
from backend.operations import BrokerError
from backend.test_agent_profiles import ACTOR, FakeNative, SEEDS

PRESET_FILE = Path(__file__).resolve().parent / 'agent_templates/creation-preset.example.json'
PRESET = json.loads(PRESET_FILE.read_text())


class CreationPlanTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.native = FakeNative()

    def manager(self, preset=PRESET):
        manager = AgentProfiles(self.root, self.root / 'profiles.db', SEEDS, native=self.native, preset=preset)
        self.addCleanup(manager.db.close)
        return manager

    def test_only_catalog_recipes_and_nonsecret_defaults_are_accepted(self):
        for invalid in (dict(token='secret'), dict(version=True), dict(composio_toolkits=['whatsapp']),
                        dict(composio_toolkits=['gmail', 'gmail']), dict(composio_toolkits=[]),
                        dict(composio_toolkits=[{'account_id': 'ca_fixture'}])):
            with self.subTest(fields=invalid), self.assertRaises(ValueError):
                creation_preset(PRESET | invalid)

    def test_reusing_a_version_with_different_defaults_is_refused(self):
        manager = self.manager()
        with self.assertRaisesRegex(ValueError, 'new version'):
            self.manager(PRESET | {'department': 'Changed'})
        self.assertEqual(manager.list()['default_creation_preset']['department'], PRESET['department'])

    def test_failed_create_keeps_original_recipe_across_restart_and_rollout(self):
        first = self.manager()
        body = dict(name='Ana', revision=first.list()['revision'], idempotency_key=str(uuid4()))
        self.native.fail = True
        with self.assertRaises(BrokerError):
            first.create(body, ACTOR)
        reserved_id = self.native.calls[-1][1]
        self.native.fail = False
        second = self.manager(PRESET | dict(version=2, role='Outra função', composio_toolkits=['github']))
        with self.assertRaises(BrokerError) as stale:
            second.create(body | dict(idempotency_key=str(uuid4())), ACTOR)
        self.assertEqual(stale.exception.code, 'stale_revision')
        other = second.create(dict(name='Outro', revision=second.list()['revision'],
                                   idempotency_key=str(uuid4())), ACTOR)
        self.assertEqual(other['creation_preset']['version'], 2)
        recovered = second.create(body, ACTOR)
        self.assertEqual(recovered['id'], reserved_id)
        self.assertEqual(recovered['role'], PRESET['role'])
        self.assertEqual(recovered['appearance'], self.native.calls[0][2]['appearance'])
        self.assertEqual(recovered['creation_preset']['composio_toolkits'], ['gmail', 'notion'])
        third = self.manager(None)
        self.assertEqual(third.create(body, ACTOR)['id'], reserved_id)
        self.assertIsNone(third.list()['default_creation_preset'])
        changed = third.patch(reserved_id, dict(revision=recovered['revision'], role='Revisão',
                              idempotency_key=str(uuid4())), ACTOR)
        self.assertEqual(changed['creation_preset'], recovered['creation_preset'])

    def test_concurrent_identical_creates_reserve_one_native_profile(self):
        first, second = self.manager(), self.manager()
        body = dict(name='Revisão', role='Função explícita', revision=first.list()['revision'],
                    idempotency_key=str(uuid4()))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda manager: manager.create(body, ACTOR), (first, second)))
        self.assertEqual(results[0]['id'], results[1]['id'])
        self.assertEqual(results[0]['role'], body['role'])
        self.assertEqual(len(self.native.calls), 1)
        with self.assertRaises(BrokerError) as mismatch:
            first.create(body | {'name': 'Diferente'}, ACTOR)
        self.assertEqual(mismatch.exception.code, 'idempotency_conflict')
