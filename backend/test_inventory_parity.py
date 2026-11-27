import unittest
from backend.inventory_parity import compare_rows

class InventoryParityTests(unittest.TestCase):
    def test_comparison_anonymizes_and_detects_state_and_scope(self):
        result = compare_rows([('shared', True), ('source-only', False), ('changed', True)],
                              [('shared', True), ('candidate-only', True), ('changed', False)], b'x' * 32)
        self.assertEqual((result['source_count'], result['candidate_count']), (3, 3))
        self.assertEqual([len(result[x]) for x in ('only_source', 'only_candidate', 'state_mismatch')], [1, 1, 1])
        self.assertNotIn('changed', repr(result))
        self.assertNotEqual(result, compare_rows([('shared', True), ('source-only', False), ('changed', True)],
                              [('shared', True), ('candidate-only', True), ('changed', False)], b'y' * 32))

    def test_duplicate_ids_and_weak_keys_fail(self):
        with self.assertRaises(ValueError):
            compare_rows([('x', True), ('x', False)], [], b'x' * 32)
        with self.assertRaises(ValueError):
            compare_rows([], [], b'x')

class ReadOnlyProbeTests(unittest.TestCase):
    def test_audit_rejects_writes_and_network(self):
        import os
        import subprocess
        import sys
        import tempfile
        from pathlib import Path
        script = Path(__file__).resolve().parents[1] / 'scripts' / 'frente-f-inventory-readonly.py'
        with tempfile.TemporaryDirectory() as directory:
            target = str(Path(directory) / 'must-not-exist')
            program = '''import runpy, socket, sys
runpy.run_path(sys.argv[1])
for action in (lambda: open(sys.argv[2], 'w'), lambda: socket.socket()):
    try: action()
    except PermissionError: pass
    else: raise SystemExit(1)
'''
            result = subprocess.run([sys.executable, '-B', '-c', program, str(script), target],
                                    capture_output=True, text=True, env=dict(os.environ))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(Path(target).exists())
