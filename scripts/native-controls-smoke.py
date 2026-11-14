"""Exercise native Hermes writes only inside an explicitly disposable /tmp home.

Run using the installed Hermes interpreter and dependency site, with no gateway.
Network, child processes and writes outside the fixture are rejected by an audit hook.
"""
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

root = Path(os.environ['HERMES_HOME']).resolve()
if root.parent != Path('/tmp') or not root.name.startswith('doers-controls-native-'):
    raise SystemExit('Refusing to use a non-fixture Hermes home')

def guard(event, args):
    if event in ('socket.connect', 'subprocess.Popen', 'os.system'):
        raise RuntimeError('Network/process action forbidden during native smoke')
    if event == 'open' and isinstance(args[0], (str, bytes)):
        flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            if not Path(os.fsdecode(args[0])).resolve().is_relative_to(root):
                raise RuntimeError('Write outside fixture forbidden')
    if event in ('os.mkdir', 'os.remove', 'os.rmdir', 'os.rename'):
        for value in args[:2] if event == 'os.rename' else args[:1]:
            if isinstance(value, (str, bytes)) and not Path(os.fsdecode(value)).resolve().is_relative_to(root):
                raise RuntimeError('Mutation outside fixture forbidden')

sys.addaudithook(guard)
(root / 'cron').mkdir()
(root / 'memories').mkdir()
(root / 'config.yaml').write_text('timezone: America/Sao_Paulo\n')
job = {'id': 'native-fixture-only', 'name': 'Native fixture', 'enabled': False, 'state': 'paused',
       'prompt': 'Fixture only, no scheduler is started.', 'schedule': {'kind': 'cron', 'expr': '0 12 * * 1-5'},
       'timezone': 'America/Sao_Paulo', 'next_run_at': '2030-01-01T12:00:00-03:00'}
(root / 'cron/jobs.json').write_text(json.dumps({'jobs': [job]}))
(root / 'memories/MEMORY.md').write_text('Fixture memory.\n§\nSibling remains.')
from backend.broker import ControlBroker
from backend.operations import BrokerError

org = 'a1000000-0000-0000-0000-000000000001'
agent = 'a2000000-0000-0000-0000-000000000001'
actor = 'a0000000-0000-0000-0000-000000000001'
broker = ControlBroker([{'organization_id': org, 'agent_id': agent, 'hermes_home': str(root)}], str(root / 'audit.sqlite'))

def snapshot():
    return broker.request('snapshot', org, agent)['routines'][0]

def change(**fields):
    old = snapshot()
    command = {'revision': old['revision'], 'idempotency_key': str(uuid4()), **fields}
    return broker.request('mutate', org, agent, job_id=old['id'], actor_id=actor, change=command), command

_, first = change(enabled=True)
assert snapshot()['enabled'] is True
change(enabled=False)
assert snapshot()['enabled'] is False
change(name='Native edited', schedule={'expression': '15 10 * * 1-5', 'timezone': 'America/Manaus'})
assert snapshot()['name'] == 'Native edited' and snapshot()['schedule']['timezone'] == 'America/Manaus'
try:
    broker.request('mutate', org, agent, job_id=job['id'], actor_id=actor,
                   change={'enabled': True, 'revision': first['revision'], 'idempotency_key': str(uuid4())})
except BrokerError as exc:
    assert exc.status == 409
else:
    raise AssertionError('Stale edit accepted')
assert json.loads((root / 'cron/jobs.json').read_text())['jobs'][0]['prompt'] == job['prompt']
memory = broker.request('memory', org, agent)['entries'][0]
broker.request('memory_mutate', org, agent, node_id=memory['id'], actor_id=actor,
               change={'text': 'Fixture memory edited.', 'revision': memory['revision'], 'idempotency_key': str(uuid4())})
texts = [entry['text'] for entry in broker.request('memory', org, agent)['entries']]
assert 'Fixture memory edited.' in texts and 'Sibling remains.' in texts
print('NATIVE_CONTROLS_SMOKE_OK: routine activate/pause/name/schedule/timezone/readback/stale/payload preservation and memory edit/sibling preservation; no scheduler/network/processes')
