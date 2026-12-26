"""Keep backend/native_admin_smoke.py runnable between real Hermes homologations.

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
# Run as a module, like the server does: as a script, backend/ would shadow the stdlib
# (backend/platform.py is imported by uuid).
DOUBLES = f'''
import os, runpy, sys, types
from pathlib import Path
sys.path.insert(0, {str(REPO)!r})
from backend import test_agent_admin as t, test_official_rules as o
import backend.broker as b, backend.memory_view as mv
home = Path(os.environ['HERMES_HOME']).resolve()
jobs = types.ModuleType('cron.jobs')
jobs.create_job = lambda prompt, schedule, name=None, deliver=None: None
jobs.remove_job = lambda job_id: True
cron = types.ModuleType('cron'); cron.jobs = jobs
cfg = types.ModuleType('hermes_cli.config')
cfg.atomic_config_replace = cfg.get_config_path = cfg.read_raw_config_readonly = lambda *a: None
pkg = types.ModuleType('hermes_cli'); pkg.config = cfg
history = o.TwoAgents({{'default': o.FakeRules(home), 'fixture-second': o.FakeRules(home / 'profiles/fixture-second')}})
import json, backend.agent_learnings as al
al.NativeSkillHistory = b.NativeSkillHistory = lambda: history
import backend.official_rules as orules
orules.NativeRules = b.NativeRules = lambda: history
def skill_manage(action, name, content=None, old_string='', new_string='', absorbed_into=None, category=''):
    home = history.home
    if name in history.locks:
        return json.dumps({{'success': False}})
    found = [str(f.relative_to(home / 'skills')) for _, f in history.active(home) if f.name == name]
    name = category + '/' + name if category else found[0] if found else name
    path = home / 'skills' / name / 'SKILL.md'
    if action == 'delete':
        before = history.files(name); path.unlink(); history.add('delete', name, before, [])
    else:
        history.learn(name, content or path.read_text().replace(old_string, new_string))
    return json.dumps({{'success': True}})
manager = types.ModuleType('tools.skill_manager_tool'); manager.skill_manage = skill_manage
usage = types.ModuleType('tools.skill_usage')
usage.set_locked = lambda name, locked: (history.locks.add if locked else history.locks.discard)(name)
sys.modules.update({{'tools': types.ModuleType('tools'), 'tools.skill_manager_tool': manager, 'tools.skill_usage': usage}})
sys.modules.update({{'cron': cron, 'cron.jobs': jobs, 'hermes_cli': pkg, 'hermes_cli.config': cfg}})
mv.native_memory_capabilities = lambda: dict(t.ALL)
mv._native_write = t.FileMemoryWriter()
class Doubles(b.ControlBroker):
    def __init__(self, bindings, audit_file, native=None, skill_config=None):
        super().__init__(bindings, audit_file, t.FixtureCron(home), skill_config=t.FixtureSkillConfig(home))
        self.memory_native = dict(t.ALL)
    def profile_scope(self, key, profile_id):
        return history.scope(key, profile_id)
b.ControlBroker = Doubles
runpy.run_module('backend.native_admin_smoke', run_name='__main__', alter_sys=True)
'''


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
            result = self.run_script(['-m', 'backend.native_admin_smoke'], Path(other) / 'home')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Refusing to use a non-fixture Hermes home', result.stderr)

    def test_reports_missing_native_functions_with_exit_code_2(self):
        home = self.fixture_home()
        result = self.run_script(['-m', 'backend.native_admin_smoke'], home)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('NATIVE_ADMIN_UNSUPPORTED', result.stdout)

    def test_full_sequence_passes_against_the_broker_doubles(self):
        home = self.fixture_home()
        result = self.run_script(['-c', DOUBLES], home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('NATIVE_ADMIN_SMOKE_OK', result.stdout)


if __name__ == '__main__':
    unittest.main()
