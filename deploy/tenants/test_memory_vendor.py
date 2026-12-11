from pathlib import Path
import unittest


class VendorTests(unittest.TestCase):
    def test_vendored_plugin_is_complete_and_pinned(self):
        vendor = Path(__file__).resolve().parent / 'vendor/holographic'
        for name in ('__init__.py', 'store.py', 'retrieval.py', 'plugin.yaml', 'LICENSE', 'PROVENANCE.md'):
            self.assertTrue((vendor / name).is_file(), name)
        self.assertIn('f75c636a2865459600e0a5d8470108032d8f8860', (vendor / 'PROVENANCE.md').read_text())
        self.assertIn('name: holographic', (vendor / 'plugin.yaml').read_text())
        self.assertFalse((vendor / 'tests').exists())

    def test_numpy_is_hash_pinned(self):
        lines = [line for line in (Path(__file__).resolve().parent / 'memory-requirements.txt').read_text().splitlines()
                 if line.strip() and not line.startswith('#')]
        self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], r'^numpy==\d+\.\d+\.\d+ --hash=sha256:[0-9a-f]{64}$')

    def test_release_image_installs_and_smokes_memory(self):
        dockerfile = (Path(__file__).resolve().parent / 'Dockerfile.release').read_text()
        self.assertIn('--require-hashes', dockerfile)
        self.assertIn('--only-binary=:all:', dockerfile)
        self.assertIn('/opt/hermes/plugins/memory/holographic', dockerfile)
        self.assertIn('memory_smoke.py', dockerfile)
        self.assertLess(dockerfile.index('memory_smoke.py'), dockerfile.rindex('USER ${TENANT_UID}'))


if __name__ == '__main__':
    unittest.main()
