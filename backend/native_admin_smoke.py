"""Phase 1 gate: exercise the panel's agent-admin writes against a real Hermes install.

Covers memory add/remove, routine create/remove, process activation and learnings through the
same ControlBroker verbs the panel uses. Runs only inside an explicitly disposable
/tmp home, with the Hermes interpreter and dependency site, and no gateway.
Network, child processes and writes outside the fixture are rejected by an audit hook.
No inference, scheduler or external delivery happens.

Run on the server exactly like the control broker (see deploy/run-native-admin-smoke.sh):
    python -S pm/_venv_entry.py <site> -m backend.native_admin_smoke

Exit codes: 0 all checks passed; 2 a native function the panel needs is missing
(the panel hides that action; record the version as not homologated); 1 failure.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
from uuid import uuid4

root = Path(os.environ['HERMES_HOME']).resolve()
if root.parent != Path('/tmp').resolve() or not root.name.startswith('doers-admin-native-'):
    raise SystemExit('Refusing to use a non-fixture Hermes home')


def folder_path(descriptor):
    try:
        return Path(os.readlink(f'/proc/self/fd/{descriptor}'))
    except OSError:  # macOS, where the test doubles also run.
        import fcntl
        return Path(os.fsdecode(fcntl.fcntl(descriptor, fcntl.F_GETPATH, bytes(1024)).rstrip(b'\0')))


def guard(event, args):
    if event in ('socket.connect', 'subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn'):
        raise RuntimeError('Network/process action forbidden during native smoke')
    if event == 'open' and isinstance(args[0], (str, bytes)):
        flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
        # A new file relative to an open folder: the event omits the folder, and the rename that follows is checked.
        staged = flags & os.O_EXCL and flags & os.O_NOFOLLOW and b'/' not in os.fsencode(args[0])
        if not staged and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            if not Path(os.fsdecode(args[0])).resolve().is_relative_to(root):
                raise RuntimeError('Write outside fixture forbidden')
    if event in ('os.mkdir', 'os.remove', 'os.rmdir', 'os.rename'):
        pairs = zip(args[:2], args[2:4]) if event == 'os.rename' else [(args[0], args[-1])]
        for value, folder in pairs:
            if not isinstance(value, (str, bytes)):
                continue
            # Removing a tree passes names relative to an open folder.
            base = folder_path(folder) if isinstance(folder, int) and folder >= 0 else Path()
            if not (base / os.fsdecode(value)).resolve().is_relative_to(root):
                raise RuntimeError('Mutation outside fixture forbidden')


def version():
    from importlib import metadata
    for name in ('hermes-agent', 'hermes_agent'):
        try:
            return metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
    return 'unknown'


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.addaudithook(guard)
# Hermes 1.0 looks for the temporary directory while importing.
tempfile.tempdir = str(root)
for folder in ('cron', 'memories', 'skills/demo-process', 'skills/i-have-adhd'):
    (root / folder).mkdir(parents=True)
(root / 'config.yaml').write_text('timezone: America/Sao_Paulo\nskills:\n  disabled: []\n')
(root / 'cron/jobs.json').write_text(json.dumps({'jobs': []}))
(root / 'memories/MEMORY.md').write_text('Fixture memory.\n§\nSibling remains.')
(root / 'skills/demo-process/SKILL.md').write_text('---\nname: demo-process\ndescription: Fixture process.\n---\nFixture only.\n')
(root / 'skills/i-have-adhd/SKILL.md').write_text('---\nname: i-have-adhd\ndescription: Protected fixture.\n---\nFixture only.\n')

from backend.broker import ControlBroker  # noqa: E402  (imported after the guard on purpose)
from backend.memory_view import MemoryError as NativeMemoryError, native_memory_capabilities  # noqa: E402
from backend.operations import BrokerError  # noqa: E402

hermes = version()
missing = [f'memory_{name}' for name, ok in native_memory_capabilities().items() if not ok]
try:
    from cron import jobs as native_jobs
    import inspect
    params = set(inspect.signature(native_jobs.create_job).parameters)
    if not {'prompt', 'schedule', 'name', 'deliver'} <= params or not callable(getattr(native_jobs, 'remove_job', None)):
        missing.append('routine_create_remove')
except (ImportError, AttributeError, TypeError, ValueError):
    missing.append('routine_create_remove')
try:
    from hermes_cli.config import atomic_config_replace, get_config_path, read_raw_config_readonly  # noqa: F401
except ImportError:
    missing.append('process_config')
try:
    from backend.agent_learnings import NativeSkillHistory
    from tools.skill_manager_tool import skill_manage
    from tools.skill_usage import set_locked
    NativeSkillHistory()
    from backend.official_rules import NativeRules
    NativeRules()
except (ImportError, BrokerError):
    missing.append('skill_history')
if missing:
    print(f'NATIVE_ADMIN_UNSUPPORTED hermes={hermes}: ' + ', '.join(sorted(missing)))
    raise SystemExit(2)

org = 'a1000000-0000-0000-0000-000000000001'
agent = 'a2000000-0000-0000-0000-000000000001'
actor = 'a0000000-0000-0000-0000-000000000001'
broker = ControlBroker([{'organization_id': org, 'agent_id': agent, 'hermes_home': str(root)}], str(root / 'audit.sqlite'))


def call(operation, **kwargs):
    return broker.request(operation, org, agent, **kwargs)


def refused(status, operation, **kwargs):
    try:
        call(operation, **kwargs)
    except (BrokerError, NativeMemoryError) as exc:
        assert exc.status == status, (operation, exc.code, exc.status)
        return exc.code
    raise AssertionError(f'{operation} accepted a change it must refuse')


# Memory: add, replay, duplicate refusal, remove, sibling preserved.
memory = call('memory')
assert memory['capabilities']['add'] and memory['capabilities']['delete'], memory['capabilities']
key = str(uuid4())
added = {'section': 'memory', 'text': 'Native admin fixture note.', 'idempotency_key': key}
call('memory_add', actor_id=actor, change=added)
assert call('memory_add', actor_id=actor, change=added)['command']['replayed'] is True
refused(409, 'memory_add', actor_id=actor, change=added | {'idempotency_key': str(uuid4())})
entry = next(e for e in call('memory')['entries'] if e['text'] == 'Native admin fixture note.')
call('memory_remove', node_id=entry['id'], actor_id=actor, change={'revision': entry['id'], 'idempotency_key': str(uuid4())})
texts = [e['text'] for e in call('memory')['entries']]
assert 'Native admin fixture note.' not in texts and {'Fixture memory.', 'Sibling remains.'} <= set(texts), texts

# Routines: create with an active process, local delivery only, stale remove refused, remove.
prompt = 'Fixture routine prompt, never executed.'
created = call('routine_create', actor_id=actor, change={
    'name': 'Native admin routine', 'prompt': prompt, 'skills': ['demo-process'],
    'schedule': {'expression': '30 9 * * 1-5', 'timezone': 'America/Sao_Paulo'}, 'idempotency_key': str(uuid4())})
job_id = created['command']['routine_id']
stored = next(j for j in json.loads((root / 'cron/jobs.json').read_text())['jobs'] if j['id'] == job_id)
assert stored['prompt'] == prompt and stored.get('deliver') in ('local', None), stored.get('deliver')
routine = next(r for r in call('snapshot')['routines'] if r['id'] == job_id)
assert routine['schedule'] == {'expression': '30 9 * * 1-5', 'timezone': 'America/Sao_Paulo'} | {
    k: v for k, v in routine['schedule'].items() if k not in ('expression', 'timezone')}
refused(409, 'routine_remove', job_id=job_id, actor_id=actor, change={'revision': '0' * 64, 'idempotency_key': str(uuid4())})
call('routine_remove', job_id=job_id, actor_id=actor, change={'revision': routine['revision'], 'idempotency_key': str(uuid4())})
assert all(r['id'] != job_id for r in call('snapshot')['routines'])
refused(409, 'routine_create', actor_id=actor, change={
    'name': 'Unknown skill', 'prompt': prompt, 'skills': ['not-installed'],
    'schedule': {'expression': '0 8 * * *', 'timezone': 'America/Sao_Paulo'}, 'idempotency_key': str(uuid4())})

# Processes: deactivate and reactivate through Hermes' config writer; protected and stale refused.
processes = call('processes')
demo = next(p for p in processes['processes'] if p['name'] == 'demo-process')
protected = next(p for p in processes['processes'] if p['name'] == 'i-have-adhd')
assert demo['capabilities']['toggle'] is True and protected['protected'] is True
call('process_activation', profile_id='default', process_id=demo['id'], actor_id=actor,
     change={'enabled': False, 'revision': processes['revision'], 'idempotency_key': str(uuid4())})
after = call('processes')
assert next(p for p in after['processes'] if p['id'] == demo['id'])['enabled'] is False
assert 'America/Sao_Paulo' in (root / 'config.yaml').read_text(), 'unrelated config lost'
refused(409, 'process_activation', profile_id='default', process_id=demo['id'], actor_id=actor,
        change={'enabled': True, 'revision': processes['revision'], 'idempotency_key': str(uuid4())})
call('process_activation', profile_id='default', process_id=demo['id'], actor_id=actor,
     change={'enabled': True, 'revision': after['revision'], 'idempotency_key': str(uuid4())})
assert next(p for p in call('processes')['processes'] if p['id'] == demo['id'])['enabled'] is True
latest = call('processes')['revision']
refused(409, 'process_activation', profile_id='default', process_id=protected['id'], actor_id=actor,
        change={'enabled': False, 'revision': latest, 'idempotency_key': str(uuid4())})

# Learnings: the agent creates and patches a Skill; a person undoes, redoes, archives, restores and recovers.
skill_file = root / 'skills/fixture-learning/SKILL.md'
body = '---\nname: fixture-learning\ndescription: Fixture learning.\n---\n\n# Steps\n\n1. First version.\n'


def agent_does(action, **kwargs):
    result = json.loads(skill_manage(action, 'fixture-learning', **kwargs))
    assert result.get('success') is True, result


def act(action, **target):
    return call('learning_action', actor_id=actor, change={'action': action, 'idempotency_key': str(uuid4())} | target)


def newest(kind, action):
    row = next(r for r in call('learnings')['learnings'] if r['skill'] == 'fixture-learning')
    assert (row['kind'], row['action']) == (kind, action), row
    return row['id']


agent_does('create', content=body)
newest('created', 'archive')
agent_does('patch', old_string='First version.', new_string='Second version.')
changed = newest('edited', 'undo')
lines = call('learning_detail', learning_id=changed)['files'][0]['lines']
assert ['removed', '1. First version.'] in lines and ['added', '1. Second version.'] in lines, lines
set_locked('fixture-learning', True)
assert refused(409, 'learning_action', actor_id=actor, change={
    'action': 'undo', 'learning_id': changed, 'idempotency_key': str(uuid4())}) == 'learning_locked'
set_locked('fixture-learning', False)
undone = act('undo', learning_id=changed)
assert skill_file.read_text() == body and undone['learnings'][0]['actor'] == actor, undone['learnings'][0]
assert refused(409, 'learning_action', actor_id=actor, change={
    'action': 'undo', 'learning_id': changed, 'idempotency_key': str(uuid4())}) == 'learning_stale'
act('redo', learning_id=newest('undone', 'redo'))
assert 'Second version.' in skill_file.read_text()
newest('redone', 'undo')
agent_does('delete', absorbed_into='')
act('recover', learning_id=newest('removed', 'recover'))
assert 'Second version.' in skill_file.read_text()
act('archive', learning_id=newest('recovered', 'archive'))
assert not skill_file.exists() and [r['skill'] for r in call('learnings')['archived']] == ['fixture-learning']
act('restore', skill='fixture-learning')
assert 'Second version.' in skill_file.read_text()
act('archive', learning_id=newest('restored', 'archive'))
# The agent creates the same Skill again, in a category: the archived copy must never replace it.
agent_does('create', content=body, category='fixture-category')
row = next(r for r in call('learnings')['learnings'] if r['skill'] == 'fixture-learning')
assert (row['action'], row['reason']) == (None, 'ambiguous') and call('learnings')['archived'] == [], row
refused(409, 'learning_action', actor_id=actor, change={
    'action': 'restore', 'skill': 'fixture-learning', 'idempotency_key': str(uuid4())})
assert (root / 'skills/fixture-category/fixture-learning/SKILL.md').read_text() == body and not skill_file.exists()

# Official rule: the owner approves a Skill; the agent is refused, the owner publishes, restores and gives it back.
agent_does('delete', absorbed_into='')
agent_does('create', content=body)


def official(action, **fields):
    return call('rule_action', actor_id=actor, change={'action': action, 'idempotency_key': str(uuid4())} | fields)


def rule():
    return next(r for r in call('rules')['rules'] if r['skill'] == 'fixture-learning')


def agent_refused():
    text = skill_file.read_text()
    result = json.loads(skill_manage('patch', 'fixture-learning', old_string='version', new_string='other'))
    assert result.get('success') is not True and skill_file.read_text() == text, result


skill = {'skill': 'fixture-learning'}
official('approve', **skill, digest=call('rule_detail', **skill)['digest'])
assert (rule()['state'], rule()['version']) == ('current', 1), rule()
agent_refused()
assert next(r for r in call('learnings')['learnings'] if r['skill'] == 'fixture-learning')['reason'] == 'official'
official('publish', **skill, version=1, content='# Steps\n\n1. Approved version.')
assert skill_file.read_text() == body.replace('First version.', 'Approved version.') and rule()['version'] == 2, skill_file.read_text()
agent_refused()
set_locked('fixture-learning', False)  # Outside the panel, like `hermes curator unlock`.
assert rule()['state'] == 'unlocked', rule()
agent_does('patch', old_string='Approved', new_string='Changed')
assert rule()['state'] == 'changed', rule()
lines = call('rule_detail', **skill)['changes']['files'][0]['lines']
assert ['added', '1. Changed version.'] in lines, lines
official('restore', **skill, version=2)
assert (rule()['state'], rule()['version']) == ('current', 2) and 'Approved version.' in skill_file.read_text(), rule()
agent_refused()
official('restore', **skill, version=1)
assert rule()['version'] == 3 and skill_file.read_text() == body, rule()
official('retire', **skill, version=3)
agent_does('patch', old_string='First', new_string='Learned')
newest('edited', 'undo')

# The same rule in a second agent of this Hermes: each profile keeps its own files, lock and history.
second = root / 'profiles/fixture-second'
(second / 'skills').mkdir(parents=True)
(second / 'config.yaml').write_text('skills:\n  disabled: []\n')
pair = ControlBroker([{'organization_id': org, 'agent_id': agent, 'hermes_home': str(root), 'office_profiles': [
    {'id': 'fixture-second', 'name': 'Second', 'role': 'Fixture', 'department': 'Fixture'}]}], str(root / 'pair.sqlite'))
second_file = second / 'skills/fixture-learning/SKILL.md'


def call(operation, **kwargs):  # noqa: F811  (the steps below use both agents)
    return pair.request(operation, org, agent, **kwargs)


def states():
    found = rule()
    return [found['state']] + [a['state'] for a in found['agents']]


def second_refused():
    text = second_file.read_text()
    with pair.profile_scope((org, agent), 'fixture-second'):
        result = json.loads(skill_manage('patch', 'fixture-learning', old_string='Steps', new_string='other'))
    assert result.get('success') is not True and second_file.read_text() == text, result


text = skill_file.read_text()
official('approve', **skill, digest=call('rule_detail', **skill)['digest'])
official('share', **skill, version=1, profile='fixture-second')
assert second_file.read_text() == text and states() == ['current', 'current'], rule()
second_refused()
agent_refused()
official('publish', **skill, version=1, content='# Steps\n\n1. Shared version.')
assert second_file.read_text() == skill_file.read_text() and 'Shared version.' in second_file.read_text() and states() == ['current'] * 2, rule()
second_refused()
second_file.write_text(text)  # Outside the panel.
assert states() == ['current', 'changed'], rule()
assert next(r for r in call('learnings', profile_id='fixture-second')['learnings'])['actor'] == actor
assert refused(409, 'rule_action', actor_id=actor, change=skill | {
    'action': 'share', 'version': 2, 'profile': 'fixture-second', 'idempotency_key': str(uuid4())}) == 'rule_changed_there'
call('rule_action', profile_id='fixture-second', actor_id=actor, change=skill | {
    'action': 'restore', 'version': 2, 'idempotency_key': str(uuid4())})
assert states() == ['current', 'current'], rule()
official('unshare', **skill, version=2, profile='fixture-second')
assert not second_file.exists() and (second / 'skills/.archive/fixture-learning/SKILL.md').exists() and states() == ['current'], rule()
agent_refused()
official('share', **skill, version=2, profile='fixture-second')
call('rule_action', profile_id='fixture-second', actor_id=actor, change=skill | {
    'action': 'retire', 'version': 2, 'idempotency_key': str(uuid4())})
assert skill_file.exists() and second_file.exists() and call('rules')['rules'] == [], call('rules')
agent_does('patch', old_string='Shared', new_string='Learned')

# Audit never stores memory or routine text.
audit = (root / 'audit.sqlite').read_bytes()
assert b'Native admin fixture note.' not in audit and prompt.encode() not in audit

print(f'NATIVE_ADMIN_SMOKE_OK hermes={hermes}: memory add/replay/duplicate/remove/sibling, '
      'routine create(local)/readback/stale/remove/unknown-skill, process off/on/stale/protected, '
      'learning undo/redo/recover/archive/restore/recreated/locked/stale, '
      'official rule approve/refuse/publish/unlocked/changed/restore/retire, '
      'shared rule share/refuse/publish/changed/restore/unshare/retire, '
      'audit without content; no scheduler/network/processes')
