"""Optional smoke against Hermes 0.23.1; all native writes use a temporary home."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(os.environ.get('DOERS_HERMES_RUNTIME', '/Users/iagoamorim/Projects/doers/.local/frente-b-whatsapp-permissoes/.local/hermes-v0.23.1'))
DEPS = Path(os.environ.get('DOERS_HERMES_DEPS', '/private/tmp/doers-revisao-hermes.VZunKJ'))
ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(SOURCE.is_dir() and DEPS.is_dir(), 'Hermes source and dependencies unavailable')
class NativeRoutineHistorySmoke(unittest.TestCase):
    def test_native_ledger_matches_paused_profile_projection(self):
        program = '''
import json, os
from pathlib import Path
from hermes_constants import set_hermes_home_override, reset_hermes_home_override
from cron.executions import create_execution, finish_execution, list_executions
from cron.incidents import upsert_incident, list_incidents
from backend.hermes import HermesReader
home = Path(os.environ['HERMES_HOME'])
(home / 'cron').mkdir()
(home / 'cron/jobs.json').write_text(json.dumps({'jobs': [{'id':'fixture','enabled':False,'state':'paused'}]}))
token = set_hermes_home_override(home)
try:
    attempt = create_execution('fixture', source='test')
    finish_execution(attempt['id'], success=False, error='fixture error', delivery_outcome='failed')
    upsert_incident('fixture', 'fixture private error', failure_type='timeout')
    native = list_executions(job_id='fixture')[0]
    incident = list_incidents()[0]
    result = HermesReader(home).snapshot()['routines'][0]
    assert result['state'] == 'paused'
    assert result['history']['coverage'] == 'available'
    assert result['history']['executions'][0]['status'] == native['status'] == 'failed'
    assert result['history']['executions'][0]['delivery_status'] == native['delivery_outcome'] == 'failed'
    assert result['history']['incidents_coverage'] == 'available'
    assert result['history']['incidents'][0]['state'] == incident['state'] == 'detected'
    assert result['history']['incidents'][0]['failure_type'] == incident['failure_type'] == 'timeout'
    assert 'fixture private error' not in json.dumps(result)
finally:
    reset_hermes_home_override(token)
'''
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as cwd:
            env = dict(os.environ, HERMES_HOME=home, PYTHONPATH=os.pathsep.join((str(ROOT), str(SOURCE), str(DEPS))))
            subprocess.run([sys.executable, '-c', program], cwd=cwd, env=env, check=True, capture_output=True, timeout=20)
