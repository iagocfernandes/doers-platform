import hashlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.memory_view import DELIMITER, MAX_MEMORY_BYTES, MemoryError, MemoryView, _native_edit, fingerprint


class MemoryViewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.directory = self.home / 'memories'
        self.directory.mkdir()
        self.memory = self.directory / 'MEMORY.md'
        self.memory.write_text('Prefere respostas curtas.\n§\nProjeto principal: Doers.')
        (self.directory / 'USER.md').write_text('\ufeffNome: Iago.', encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()

    def test_plain_read_matches_native_delimiter_fingerprint_and_is_readonly(self):
        before = {p.name: p.read_bytes() for p in self.directory.iterdir()}
        view = MemoryView(self.home, native_editor=lambda *_: self.fail('read invoked writer'))
        result = view.snapshot()
        self.assertEqual(len(result['entries']), 3)
        self.assertEqual(result['entries'][2]['id'], 'memory:profile:2:' + hashlib.sha256('Nome: Iago.'.encode()).hexdigest()[:12])
        self.assertEqual(result['entries'][2]['text'], 'Nome: Iago.')
        self.assertFalse(result['capabilities']['edit'])
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.directory.iterdir()})
        self.assertEqual(fingerprint(' text '), fingerprint('text'))

    def test_secret_entries_are_withheld_including_titles(self):
        self.memory.write_text('api_key=sk-privatecredential12345\n§\nTexto público.')
        result = MemoryView(self.home).snapshot(editable=True)
        self.assertEqual(result['omitted'], 1)
        self.assertNotIn('sk-private', json.dumps(result))
        self.assertEqual(result['entries'][0]['id'].split(':')[2], '1')

    def test_symlinks_directories_and_oversized_files_refused(self):
        self.memory.unlink()
        self.memory.symlink_to(self.directory / 'USER.md')
        with self.assertRaises(MemoryError):
            MemoryView(self.home).snapshot()

        self.memory.unlink()
        self.memory.mkdir()
        with self.assertRaises(MemoryError):
            MemoryView(self.home).snapshot()
        self.memory.rmdir()
        self.memory.write_bytes(b'x' * (MAX_MEMORY_BYTES + 1))
        with self.assertRaises(MemoryError):
            MemoryView(self.home).snapshot()
        self.memory.unlink()
        original = self.home / 'original'
        self.directory.rename(original)
        self.directory.symlink_to(original, target_is_directory=True)
        with self.assertRaises(MemoryError):
            MemoryView(self.home).snapshot()

    def test_invalid_utf8_is_unavailable_and_never_an_empty_memory(self):
        self.memory.write_bytes(b'\xff')
        with self.assertRaises(MemoryError) as error:
            MemoryView(self.home).snapshot()
        self.assertEqual(error.exception.code, 'memory_unavailable')
        with self.assertRaises(MemoryError) as missing:
            MemoryView(self.home / 'missing-home').snapshot()
        self.assertEqual(missing.exception.code, 'memory_unavailable')

    def test_edit_calls_only_bound_native_editor_and_refreshes(self):
        called = []
        def editor(home, node_id, text):
            called.append((home, node_id, text))
            self.memory.write_text(text + DELIMITER + 'Projeto principal: Doers.')
            return {'ok': True}
        view = MemoryView(self.home, native_editor=editor)
        entry = view.snapshot()['entries'][0]
        result = view.edit(entry['id'], 'Prefere uma ação por vez.', entry['revision'])
        self.assertEqual(called, [(self.home, entry['id'], 'Prefere uma ação por vez.')])
        self.assertEqual(result['entries'][0]['text'], 'Prefere uma ação por vez.')
        self.assertNotEqual(result['entries'][0]['revision'], entry['revision'])

    def test_stale_fingerprint_and_legacy_index_never_reach_writer(self):
        view = MemoryView(self.home, native_editor=lambda *_: self.fail('invalid edit reached writer'))
        entry = view.snapshot()['entries'][0]
        self.memory.write_text('Mudou durante a edição.')
        with self.assertRaises(MemoryError) as caught:
            view.edit(entry['id'], 'Outro texto.', entry['revision'])
        self.assertEqual(caught.exception.status, 409)
        for node, revision, text in [('memory:memory:0', 'memory:memory:0', 'texto'),
                                     (entry['id'], 'bad', 'texto'),
                                     (entry['id'], entry['id'], 'senha=secret'),
                                     (entry['id'], entry['id'], 'A' + DELIMITER + 'B')]:
            with self.assertRaises(MemoryError):
                view.edit(node, text, revision)

    def test_fingerprint_survives_index_shift_and_native_race_is_conflict(self):
        view = MemoryView(self.home, native_editor=lambda *_: {'ok': False, 'message': 'memory node id is stale — refresh the graph'})
        entry = view.snapshot()['entries'][1]
        self.memory.write_text('Projeto principal: Doers.')
        with self.assertRaises(MemoryError) as caught:
            view.edit(entry['id'], 'Projeto principal: outro.', entry['revision'])
        self.assertEqual(caught.exception.code, 'stale_revision')
        self.assertEqual(caught.exception.status, 409)

    def test_native_scope_and_scan_mocked_without_importing_actual_runtime(self):
        calls = []
        node_id = 'memory:memory:0:' + fingerprint('Prefere respostas curtas.')
        class Store:
            def _mutate(self, target, operation):
                calls.append(target)
                result = operation(['Prefere respostas curtas.', 'Projeto principal: Doers.'], 2200)
                self.assert_replacement = result[0]
                return {'success': True}
        store = Store()
        modules = {
            'hermes_constants': types.SimpleNamespace(get_hermes_home=lambda: self.home),
            'tools.memory_tool_store': types.SimpleNamespace(_scan_memory_content=lambda text: 'blocked' if text == 'bad' else None),
            'tools.memory_tool': types.SimpleNamespace(load_on_disk_store=lambda: store),
        }
        with patch.dict(sys.modules, modules):
            self.assertTrue(_native_edit(self.home, node_id, 'good')['ok'])
            with self.assertRaises(MemoryError):
                _native_edit(self.home, node_id, 'bad')
            with self.assertRaises(MemoryError):
                _native_edit(self.home / 'other', node_id, 'good')
        self.assertEqual(calls, ['memory'])
        self.assertEqual(store.assert_replacement, ['good', 'Projeto principal: Doers.'])


if __name__ == '__main__':
    unittest.main()
