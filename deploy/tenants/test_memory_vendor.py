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

    def test_install_script_pins_and_smokes(self):
        script = (Path(__file__).resolve().parent / 'install_memory_provider.py').read_text()
        for flag in ("'--require-hashes'", "'--only-binary=:all:'", "'--no-deps'", 'memory_smoke.py',
                     "'/opt/hermes/plugins/memory/holographic'"):
            self.assertIn(flag, script)

    def test_both_images_run_the_install_script_as_root_then_drop(self):
        here = Path(__file__).resolve().parent
        for name in ('Dockerfile.release', 'Dockerfile.memory'):
            dockerfile = (here / name).read_text()
            run = dockerfile.index('install_memory_provider.py')
            self.assertLess(dockerfile.index('USER root'), run, name)
            self.assertLess(run, dockerfile.rindex('USER '), name)
            self.assertTrue(dockerfile.rstrip().splitlines()[-1].startswith('USER '), name)


if __name__ == '__main__':
    unittest.main()
