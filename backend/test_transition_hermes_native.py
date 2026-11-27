"""Optional Hermes 0.23.1 smoke: only a disposable home, no scheduler or network."""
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
class NativeCronTransitionSmoke(unittest.TestCase):
    def test_native_pause_claim_and_completed_occurrence_gate(self):
        # Only native ledger bookkeeping is exercised; no gateway/tick/send is run.
        program = r'''
import os, pathlib, sys, tempfile
from datetime import datetime, timedelta, timezone
root = pathlib.Path(os.environ['HERMES_HOME']).resolve()
assert root.parent == pathlib.Path(tempfile.gettempdir()).resolve()
assert root.name.startswith('doers-transition-native-')
def guard(event, args):
    if event in ('socket.__new__', 'socket.connect', 'subprocess.Popen', 'os.system'):
        raise RuntimeError('network or child process forbidden')
    if event == 'open' and isinstance(args[0], (str, bytes)):
        flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            if not pathlib.Path(os.fsdecode(args[0])).resolve().is_relative_to(root):
                raise RuntimeError('write outside fixture')
    if event == 'sqlite3.connect' and isinstance(args[0], (str, bytes)):
        path = os.fsdecode(args[0]); path = path[5:].split('?', 1)[0] if path.startswith('file:') else path
        if path != ':memory:' and not pathlib.Path(path).resolve().is_relative_to(root):
            raise RuntimeError('sqlite outside fixture')
    if event in ('os.mkdir', 'os.remove', 'os.rmdir', 'os.rename'):
        for item in (args[:2] if event == 'os.rename' else args[:1]):
            if isinstance(item, (str, bytes)) and not pathlib.Path(os.fsdecode(item)).resolve().is_relative_to(root):
                raise RuntimeError('mutation outside fixture')
sys.addaudithook(guard)
from cron import jobs, executions, occurrences
clock = [datetime(2030, 1, 2, 11, 59, tzinfo=timezone.utc)]
jobs._hermes_now = lambda: clock[0]
executions._hermes_now = lambda: clock[0]
# Sequential crash/retry probe only: a stable, opaque fixture marker lets the
# coordinator find a job created before its mapping was persisted. Real cutover
# additionally needs a cross-process fence, collision checks and secure mapping.
marker = 'doers-fixture-opaque-id'
job = jobs.create_job('Lembrete sintético', '0 9 * * 1-5', name=marker, deliver='local',
                      paused=True, timezone='America/Sao_Paulo')
matches = [item for item in jobs.list_jobs(include_disabled=True) if item['name'] == marker]
assert len(matches) == 1 and matches[0]['id'] == job['id'] and matches[0]['state'] == 'paused'
# This is the recovery after the synthetic interruption, without another create.
matches = [item for item in jobs.list_jobs(include_disabled=True) if item['name'] == marker]
assert len(matches) == 1 and matches[0]['id'] == job['id']
job_id = job['id']
assert jobs.get_job(job_id)['state'] == 'paused'
assert jobs.claim_job_for_fire(job_id) is False
assert len(jobs.list_jobs(include_disabled=True)) == 1
assert jobs.list_jobs() == []
resumed = jobs.resume_job(job_id)
assert resumed['enabled'] and resumed['timezone'] == 'America/Sao_Paulo'
assert occurrences.scheduled_instant(resumed['next_run_at']) == '2030-01-02T12:00:00+00:00'
clock[0] = datetime.fromisoformat(resumed['next_run_at']).astimezone(timezone.utc)
claimed = jobs.claim_job_for_fire(job_id, return_job=True)
assert isinstance(claimed, dict) and claimed['_scheduled_instant']
assert jobs.claim_job_for_fire(job_id) is False
instant = claimed['_scheduled_instant']
execution = executions.create_execution(job_id, source='fixture', scheduled_instant=instant)
executions.mark_execution_running(execution['id'])
executions.finish_execution(execution['id'], success=True, delivery_outcome='delivered')
assert occurrences.completed_occurrence(claimed, instant) is True
assert len(executions.list_executions(job_id=job_id)) == 1
paused = jobs.pause_job(job_id)
assert paused['state'] == 'paused' and not paused['enabled']
# Simulate a retried callback carrying the already-completed instant. Only the
# disposable jobs store is changed; no dispatch or external delivery occurs.
jobs.update_job(job_id, {'fire_claim': None, 'next_run_at': instant})
assert jobs.claim_job_for_fire(job_id) is False
again = jobs.resume_job(job_id)
assert again['enabled'] and occurrences.scheduled_instant(again['next_run_at']) == instant
assert jobs.claim_job_for_fire(job_id) is False
assert len(executions.list_executions(job_id=job_id)) == 1
print('NATIVE_CRON_GATES_OK')
'''
        with tempfile.TemporaryDirectory(prefix='doers-transition-native-') as directory:
            home = str(Path(directory).resolve())
            env = dict(os.environ, HERMES_HOME=home, HOME=home, PYTHONDONTWRITEBYTECODE='1',
                       HERMES_DISABLE_LAZY_INSTALLS='1',
                       PYTHONPATH=os.pathsep.join((str(ROOT), str(SOURCE), str(DEPS))))
            completed = subprocess.run([sys.executable, '-c', program], cwd=home, env=env,
                                       text=True, capture_output=True, timeout=30)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn('NATIVE_CRON_GATES_OK', completed.stdout)
