"""Keep scripts/native-agent-admin-smoke.py runnable between real Hermes homologations.

The smoke is the phase-1 gate run on the server with the homologated Hermes. Here it runs
against the broker test doubles in a child process (its audit hook is permanent), which
checks the script's sequence and exit codes, not Hermes itself.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / 'scripts' / 'native-agent-admin-smoke.py'
DOUBLES = f'''
import os, runpy, sys, types
from pathlib import Path
sys.path.insert(0, {str(REPO)!r})
from backend import test_agent_admin as t
import backend.broker as b, backend.memory_view as mv
home = Path(os.environ['HERMES_HOME']).resolve()
jobs = types.ModuleType('cron.jobs')
jobs.create_job = lambda prompt, schedule, name=None, deliver=None: None
jobs.remove_job = lambda job_id: True
cron = types.ModuleType('cron'); cron.jobs = jobs
cfg = types.ModuleType('hermes_cli.config')
cfg.atomic_config_replace = cfg.get_config_path = cfg.read_raw_config_readonly = lambda *a: None
pkg = types.ModuleType('hermes_cli'); pkg.config = cfg
sys.modules.update({{'cron': cron, 'cron.jobs': jobs, 'hermes_cli': pkg, 'hermes_cli.config': cfg}})
mv.native_memory_capabilities = lambda: dict(t.ALL)
mv._native_write = t.FileMemoryWriter()
class Doubles(b.ControlBroker):
    def __init__(self, bindings, audit_file, native=None, skill_config=None):
        super().__init__(bindings, audit_file, t.FixtureCron(home), skill_config=t.FixtureSkillConfig(home))
        self.memory_native = dict(t.ALL)
b.ControlBroker = Doubles
runpy.run_path({str(SCRIPT)!r}, run_name='__main__')
'''


@unittest.skipUnless(SCRIPT.exists(), 'scripts/ is not shipped in the panel image; covered by the checkout run')
class NativeAdminSmokeScriptTests(unittest.TestCase):
    def run_script(self, args, home):
        env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'} | {'HERMES_HOME': str(home)}
        return subprocess.run([sys.executable, *args], cwd=REPO, env=env, capture_output=True, text=True, timeout=120)

    def fixture_home(self):
        # The script creates the home itself and only accepts /tmp/doers-admin-native-*.
        home = Path(tempfile.mkdtemp(prefix='doers-admin-native-', dir='/tmp'))
        home.rmdir()
        self.addCleanup(shutil.rmtree, home, True)
        return home

    def test_refuses_a_home_outside_the_disposable_fixture(self):
        with tempfile.TemporaryDirectory() as other:
            result = self.run_script([str(SCRIPT)], Path(other) / 'home')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Refusing to use a non-fixture Hermes home', result.stderr)

    def test_reports_missing_native_functions_with_exit_code_2(self):
        home = self.fixture_home()
        result = self.run_script([str(SCRIPT)], home)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('NATIVE_ADMIN_UNSUPPORTED', result.stdout)

    def test_full_sequence_passes_against_the_broker_doubles(self):
        home = self.fixture_home()
        result = self.run_script(['-c', DOUBLES], home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('NATIVE_ADMIN_SMOKE_OK', result.stdout)


if __name__ == '__main__':
    unittest.main()
