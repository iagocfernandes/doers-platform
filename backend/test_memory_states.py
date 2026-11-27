"""Profile scope, editor readiness, and safe retry states for memory."""
import contextlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from backend.broker import ControlBroker
from backend.memory_view import MemoryError, MemoryView
from backend.operations import BrokerError
from backend.test_platform import ORG_A, AGENT_A, USER_A


class MemoryStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.child = self.root / 'profiles' / 'specialist'
        (self.child / 'memories').mkdir(parents=True)
        (self.child / 'memories/MEMORY.md').write_text('Primeira preferência.\n§\nOutra informação.')
        self.broker = ControlBroker([{'organization_id': ORG_A, 'agent_id': AGENT_A,
                                      'hermes_home': str(self.root), 'office_profiles': [
                                          {'id': 'specialist', 'name': 'Especialista', 'role': 'Teste', 'department': 'Teste'}]}], ':memory:')

    def tearDown(self):
        self.broker.audit.close()
        self.temp.cleanup()

    @contextlib.contextmanager
    def scope(self, key, profile):
        self.assertEqual(profile, 'specialist')
        yield

    def read(self):
        return self.broker.request('memory', ORG_A, AGENT_A, profile_id='specialist')

    def test_read_only_when_native_scope_or_runtime_is_unavailable(self):
        result = self.read()
        self.assertEqual(result['activation'], {'memory': 'unknown', 'profile': 'unknown'})
        self.assertFalse(result['capabilities']['edit'])
        self.assertTrue(all(not item['editable'] for item in result['entries']))
        with patch.object(self.broker, 'profile_scope', side_effect=self.scope), patch('backend.broker.native_memory_status', return_value={'memory': 'disabled', 'profile': 'enabled'}) as status:
            result = self.read()
            status.assert_called_once_with(self.child)
            self.assertEqual(result['activation']['memory'], 'disabled')
            self.assertTrue(result['capabilities']['edit'])
            self.assertEqual(result['entries'][0]['prompt_state'], 'disabled')

    def test_duplicate_section_is_not_editable(self):
        (self.child / 'memories/MEMORY.md').write_text('Repetida.\n§\nRepetida.')
        result = MemoryView(self.child).snapshot(editable=True)
        self.assertTrue(all(not entry['editable'] and entry['edit_reason'] == 'duplicate' for entry in result['entries']))

    def test_known_refusal_replays_but_unknown_result_stays_pending(self):
        node = MemoryView(self.child).snapshot()['entries'][0]['id']
        for code, replay_code in [('memory_ambiguous', 'memory_ambiguous'), ('memory_format', 'memory_format'), ('memory_unavailable', 'pending_command')]:
            change = {'text': 'Nova preferência.', 'revision': node, 'idempotency_key': str(uuid4())}
            with self.subTest(code=code), patch.object(self.broker, 'profile_scope', side_effect=self.scope), patch('backend.broker.native_memory_status', return_value={'memory': 'enabled', 'profile': 'enabled'}), patch.object(MemoryView, 'edit', side_effect=MemoryError(code, 409 if code != 'memory_unavailable' else 503)) as editor:
                for expected in (code, replay_code):
                    with self.assertRaises((MemoryError, BrokerError)) as error:
                        self.broker.request('memory_mutate', ORG_A, AGENT_A, profile_id='specialist', node_id=node, actor_id=USER_A, change=change)
                    self.assertEqual(error.exception.code, expected)
                self.assertEqual(editor.call_count, 1)


if __name__ == '__main__':
    unittest.main()
