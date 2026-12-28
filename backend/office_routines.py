"""Routines that publish in a channel.

The routine is Hermes' own: created, scheduled and run there, through the control service. This
module keeps only which channel may receive it and who allowed that. The result is read from what
Hermes already stores in each run, so nothing is lost while the panel is away and no other routine
of the agent is ever published. A failure or a run with nothing new leaves the channel untouched.
"""
import contextlib
import json
import threading
import time
from uuid import UUID, uuid4, uuid5

from backend.agent_admin import MAX_PROMPT, validate_prompt, validate_routine_create
from backend.office_media import MAX_ATTACHMENTS
from backend.office_view import iso
from backend.operations import BrokerError
from backend.processes import clean

OPERATIONS = frozenset('office_channel_routine_' + name for name in ('create', 'update', 'run', 'remove', 'test', 'test_get'))
MAX_PER_CHANNEL = 20
MAX_JOBS = 40
TEST_LIMIT = 20 * 60
TEST_KEPT = 24 * 3600
# A test never waits for this date: it is asked to run at once and then removed.
TEST_SCHEDULE = {'expression': '0 5 1 1 *', 'timezone': 'America/Sao_Paulo'}
# What Hermes is told besides the person's own text: nothing else in a routine says where the channel looks for files.
FILES = '\n\n[Arquivos para o canal] '
SPACE = UUID('5b0f6d5e-7f0b-4a35-9f3e-0c6a5b1f2d11')


def fail(code='invalid_change', status=400):
    raise BrokerError(code, status)


def step(key, name):
    """The key of each command of one request: trying the same request again repeats none of them."""
    return str(uuid5(SPACE, key + ':' + name))


def fields(body, required, optional=()):
    if not isinstance(body, dict) or not {*required, 'idempotency_key'} <= set(body) or set(body) - {*required, *optional, 'idempotency_key'}:
        fail()
    from backend.office_actions import uuid
    uuid(body['idempotency_key'])
    return body


class OfficeRoutines:
    def __init__(self, office):
        self.office, self.db, self.awake = office, office.db, threading.Event()
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_channel_routines (
              id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL, channel TEXT NOT NULL, profile TEXT NOT NULL,
              job TEXT NOT NULL, creator TEXT NOT NULL, created REAL NOT NULL, detail TEXT NOT NULL, seen REAL NOT NULL,
              requested REAL, failed REAL, quiet REAL, removed REAL, UNIQUE(organization,agent,profile,job));
            CREATE INDEX IF NOT EXISTS office_channel_routines_place ON office_channel_routines(channel);
            CREATE TABLE IF NOT EXISTS office_channel_routine_tests (
              id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL, actor TEXT NOT NULL, profile TEXT NOT NULL,
              prompt TEXT NOT NULL, created REAL NOT NULL, job TEXT, started REAL, status TEXT NOT NULL, text TEXT NOT NULL DEFAULT '');
        ''')
        if 'routine' not in {row['name'] for row in self.db.execute('PRAGMA table_info(office_channel_posts)')}:
            self.db.execute('ALTER TABLE office_channel_posts ADD COLUMN routine TEXT')

    @property
    def lock(self):
        return self.office.lock

    @property
    def available(self):
        return self.office.profile_controls is not None

    def _control(self, operation, context, profile, **kwargs):
        if not self.available:
            fail('broker_unavailable', 503)
        return self.office.profile_controls.request(operation, *context[:2], profile_id=profile, **kwargs)

    def _state(self, context, profile, job):
        """How the routine is in Hermes now. The far moment asks for no run."""
        return self._control('routine_runs', context, profile, jobs={job: 2 ** 40})['routines'][job]

    # Never under the Office lock, and in a turn apart from the other requests (OfficeActions.side_operations):
    # the agent may take seconds to answer. Reading a channel does not wait for it, and sending waits at most 3 s.
    def request(self, operation, context, role=None, **kwargs):
        if role not in ('owner', 'operator'):
            fail('operator_required', 403)
        action, given = operation.removeprefix('office_channel_routine_'), set(kwargs)
        if action == 'test' and given == {'body'}:
            return self.test(context, **kwargs)
        if action == 'test_get' and given == {'test_id'}:
            return self.test_view(context, **kwargs)
        if action == 'create' and given == {'channel_id', 'body'}:
            routine = self.create(context, **kwargs)
        elif action in ('update', 'run', 'remove') and given == {'channel_id', 'routine_id', 'body'}:
            routine = getattr(self, action)(context, **kwargs)
        else:
            fail()
        self.awake.set()
        with self.lock:
            place = self.db.execute('SELECT channel FROM office_channel_routines WHERE id=?', (routine,)).fetchone()['channel']
            return self.office.channels.view(context, role, place) | {'routine_id': routine}

    def _find(self, context, channel_id, routine_id):
        from backend.office_actions import uuid
        channel = self.office.channels._channel(context, channel_id, writable=True)
        row = self.db.execute('SELECT * FROM office_channel_routines WHERE id=? AND channel=? AND removed IS NULL',
                              (uuid(routine_id), channel['id'])).fetchone()
        if row is None:
            fail('not_found', 404)
        return row

    def _agent(self, context, profile):
        if not isinstance(profile, str) or profile not in self.office.bindings[context[:2]]:
            fail('profile_archived', 409)

    def _room(self, channel):
        if self.db.execute('SELECT count(*) FROM office_channel_routines WHERE channel=? AND removed IS NULL', (channel,)).fetchone()[0] >= MAX_PER_CHANNEL:
            fail('routine_limit', 429)

    @staticmethod
    def _valid(check, *args):
        try:
            return check(*args)
        except (ValueError, TypeError, AttributeError) as error:
            fail('routine_sensitive' if str(error) == 'sensitive_prompt' else 'invalid_change')

    def _asked(self, routine, prompt):
        """What Hermes receives. The folder is the routine's own, so every edit keeps the same one."""
        if self.office.media.root is None:
            return prompt.strip()
        _, outbox = self.office.media.run_directories(routine)
        return prompt.strip() + (f'{FILES}Se gerar arquivo para a equipe, salve em {outbox} e termine a resposta com uma linha '
                                 f'MEDIA:<caminho absoluto> para cada arquivo. São até {MAX_ATTACHMENTS} por vez.')

    @staticmethod
    def _detail(state):
        state = state | {'prompt': state['prompt'].split(FILES, 1)[0]}
        return json.dumps({key: state[key] for key in ('name', 'prompt', 'schedule', 'enabled', 'next_run_at', 'revision', 'busy')}, ensure_ascii=False)

    def create(self, context, channel_id, body):
        fields(body, ('profile_id', 'name', 'prompt', 'schedule'))
        change = {key: body[key] for key in ('name', 'prompt', 'schedule', 'idempotency_key')} | {'skills': []}
        with self.lock:
            channel = self.office.channels._channel(context, channel_id, writable=True)['id']
            key, digest, existing = self.office._replay(context, body | {'channel_id': channel})
            if existing:
                return existing['conversation']
            self._agent(context, body['profile_id'])
            self._room(channel)
        self._valid(validate_routine_create, change)
        self._valid(validate_prompt, change['prompt'], MAX_PROMPT)
        profile, now = body['profile_id'], time.time()
        # Known before the routine exists, and the same when the request is tried again.
        routine = step(':'.join((*context, key)), 'routine')
        change['prompt'] = self._asked(routine, change['prompt'])
        job = self._control('routine_create', context, profile, actor_id=context[2], change=change)['command']['routine_id']
        # From here on the routine exists in Hermes and is always kept in the channel. The next reading fills in the rest.
        state = {'name': body['name'].strip(), 'prompt': body['prompt'].strip(), 'schedule': body['schedule'], 'enabled': True,
                 'next_run_at': None, 'revision': '', 'busy': False}
        with contextlib.suppress(BrokerError):
            state = self._state(context, profile, job) or state
        with self.lock:
            def save():
                self.db.execute('INSERT INTO office_channel_routines(id,organization,agent,channel,profile,job,creator,created,detail,seen) VALUES(?,?,?,?,?,?,?,?,?,?)',
                                (routine, *context[:2], channel, profile, job, context[2], now, self._detail(state), now))
                self.db.execute('INSERT INTO office_requests VALUES(?,?,?)', (key, digest, routine))
            self.office.channels._transaction(save)
        return routine

    def update(self, context, channel_id, routine_id, body):
        fields(body, ('revision',), ('enabled', 'name', 'prompt', 'schedule', 'channel_id'))
        change = {key: body[key] for key in ('enabled', 'name', 'prompt', 'schedule') if key in body}
        if not change and 'channel_id' not in body or 'enabled' in body and len(change) + ('channel_id' in body) > 1:
            fail()
        with self.lock:
            row = self._find(context, channel_id, routine_id)
            target = row['channel']
            if 'channel_id' in body:
                target = self.office.channels._channel(context, body['channel_id'], writable=True)['id']
                if target != row['channel']:
                    self._room(target)
        if change:
            if 'prompt' in change:
                self._valid(validate_prompt, change['prompt'], MAX_PROMPT)
                change['prompt'] = self._asked(row['id'], change['prompt'])
            self._control('mutate', context, row['profile'], job_id=row['job'], actor_id=context[2],
                          change=change | {'revision': body['revision'], 'idempotency_key': step(body['idempotency_key'], 'mutate')})
        state = self._state(context, row['profile'], row['job']) or fail('not_found', 404)
        with self.lock:
            self.db.execute('UPDATE office_channel_routines SET channel=?,detail=?,failed=NULL,quiet=NULL WHERE id=?', (target, self._detail(state), row['id']))
        return row['id']

    def run(self, context, channel_id, routine_id, body):
        key = fields(body, ())['idempotency_key']
        with self.lock:
            row = self._find(context, channel_id, routine_id)
        state = self._state(context, row['profile'], row['job']) or fail('not_found', 404)
        if not state['busy']:
            self._control('routine_run', context, row['profile'], job_id=row['job'], actor_id=context[2],
                          change={'revision': state['revision'], 'idempotency_key': step(key, 'run')})
        with self.lock:
            self.db.execute('UPDATE office_channel_routines SET requested=?,failed=NULL,quiet=NULL WHERE id=?', (time.time(), row['id']))
        return row['id']

    def remove(self, context, channel_id, routine_id, body):
        key = fields(body, ())['idempotency_key']
        with self.lock:
            row = self._find(context, channel_id, routine_id)
        try:
            self._discard(context, row['profile'], row['job'], key)
        except BrokerError as error:
            if error.status != 404:  # Without the agent there is no routine left to remove.
                raise
        with self.lock:
            self.db.execute('UPDATE office_channel_routines SET removed=? WHERE id=?', (time.time(), row['id']))
        return row['id']

    def _discard(self, context, profile, job, key):
        state = self._state(context, profile, job)
        if state is not None:
            self._control('routine_remove', context, profile, job_id=job, actor_id=context[2],
                          change={'revision': state['revision'], 'idempotency_key': step(key, 'remove:' + state['revision'])})

    # A test is a real run of the same agent, in the same conditions, that only who asked can read.
    def test(self, context, body):
        fields(body, ('profile_id', 'prompt'))
        self._valid(validate_prompt, body['prompt'], MAX_PROMPT)
        with self.lock:
            key, digest, existing = self.office._replay(context, body)
            if existing is None:
                self._agent(context, body['profile_id'])
                if self.db.execute("SELECT 1 FROM office_channel_routine_tests WHERE organization=? AND agent=? AND actor=? AND status='running'", context).fetchone():
                    fail('routine_test_busy', 409)
                test = str(uuid4())

                def save():
                    self.db.execute("INSERT INTO office_channel_routine_tests(id,organization,agent,actor,profile,prompt,created,status) VALUES(?,?,?,?,?,?,?,'running')",
                                    (test, *context, body['profile_id'], body['prompt'].strip(), time.time()))
                    self.db.execute('INSERT INTO office_requests VALUES(?,?,?)', (key, digest, test))
                self.office.channels._transaction(save)
            else:
                test = existing['conversation']
        try:
            self._begin(test)
        except BrokerError as error:
            if error.status < 500:
                self._safely(self._close, test, 'failed')
                raise
        self.awake.set()
        return self.test_view(context, test)

    def test_view(self, context, test_id):
        from backend.office_actions import uuid
        with self.lock:
            row = self.db.execute('SELECT * FROM office_channel_routine_tests WHERE id=? AND organization=? AND agent=? AND actor=?', (uuid(test_id), *context)).fetchone()
        if row is None:
            fail('not_found', 404)
        return {'test': {'id': row['id'], 'profile_id': row['profile'], 'status': row['status'], 'text': clean(row['text'])}}

    def _test(self, test):
        with self.lock:
            return self.db.execute('SELECT * FROM office_channel_routine_tests WHERE id=?', (test,)).fetchone()

    def _begin(self, test):
        """Each step is saved, so a test interrupted halfway goes on instead of leaving a routine behind."""
        row = self._test(test)
        context = (row['organization'], row['agent'], row['actor'])
        if row['job'] is None:
            change = {'name': 'Teste de rotina', 'prompt': self._asked(test, row['prompt']), 'schedule': TEST_SCHEDULE, 'skills': [], 'idempotency_key': step(test, 'create')}
            job = self._control('routine_create', context, row['profile'], actor_id=context[2], change=change)['command']['routine_id']
            with self.lock:
                self.db.execute('UPDATE office_channel_routine_tests SET job=? WHERE id=?', (job, test))
            row = self._test(test)
        if row['started'] is None:
            state = self._state(context, row['profile'], row['job']) or fail('not_found', 404)
            if not state['busy']:
                self._control('routine_run', context, row['profile'], job_id=row['job'], actor_id=context[2],
                              change={'revision': state['revision'], 'idempotency_key': step(test, 'run')})
            with self.lock:
                self.db.execute('UPDATE office_channel_routine_tests SET started=? WHERE id=?', (time.time(), test))

    def _close(self, test, status, text=''):
        # A test shows what would be published. Its files are named here and kept only by a real run.
        names = self.office.media.named(text)
        text = self.office.media.public_text(text) + (f"\n\nArquivos que iriam para o canal: {', '.join(names)}." if names else '')
        with self.lock:
            self.db.execute("UPDATE office_channel_routine_tests SET status=?,text=? WHERE id=? AND status='running'",
                            (status, text.strip(), test))
        row = self._test(test)
        if row['job'] is not None:
            self._discard((row['organization'], row['agent'], row['actor']), row['profile'], row['job'], test)
            with self.lock:
                self.db.execute('UPDATE office_channel_routine_tests SET job=NULL WHERE id=?', (test,))

    def listing(self, channel, role):
        """What the channel shows about its routines, from the last reading of the agent."""
        result = []
        for row in self.db.execute('SELECT * FROM office_channel_routines WHERE channel=? AND removed IS NULL ORDER BY created,id', (channel,)):
            posts = self.db.execute('''SELECT p.id,p.channel,p.created,(SELECT count(*) FROM office_channel_posts r WHERE r.thread=p.id AND r.removed IS NULL) AS replies
                FROM office_channel_posts p WHERE p.routine=? AND p.removed IS NULL ORDER BY p.seq DESC LIMIT 5''', (row['id'],))
            detail = json.loads(row['detail'])
            result.append(detail | {
                'id': row['id'], 'profile_id': row['profile'], 'busy': detail['busy'] or row['requested'] is not None,
                'quiet_at': iso(row['quiet']) if row['quiet'] else None,
                # Only who can do something about it is told.
                'failed_at': iso(row['failed']) if row['failed'] and role in ('owner', 'operator') else None,
                'publications': [{'post_id': p['id'], 'channel_id': p['channel'], 'created_at': iso(p['created']), 'replies': p['replies']} for p in posts]})
        return result

    def sync(self):
        """Publishes what finished since the last reading. Returns whether something is expected soon."""
        if not self.available:
            return False
        with self.lock:
            self.db.execute("DELETE FROM office_channel_routine_tests WHERE job IS NULL AND status<>'running' AND created<?", (time.time() - TEST_KEPT,))
            tests = self.db.execute("SELECT * FROM office_channel_routine_tests WHERE status='running' OR job IS NOT NULL").fetchall()
            routines = self.db.execute('SELECT * FROM office_channel_routines WHERE removed IS NULL ORDER BY created').fetchall()
        for row in tests:
            self._safely(self._follow, row)
        groups = {}
        for row in routines:
            groups.setdefault((row['organization'], row['agent'], row['profile']), []).append(row)
        for place, rows in groups.items():
            for start in range(0, len(rows), MAX_JOBS):
                self._safely(self._collect, place, rows[start:start + MAX_JOBS])
        with self.lock:
            return bool(self.db.execute("SELECT 1 FROM office_channel_routine_tests WHERE status='running'").fetchone() or any(
                item['requested'] is not None or json.loads(item['detail'])['busy']
                for item in self.db.execute('SELECT requested,detail FROM office_channel_routines WHERE removed IS NULL')))

    @staticmethod
    def _safely(work, *args):
        try:
            work(*args)
        except (BrokerError, KeyError, TypeError, ValueError):
            # The agent is out or changing: what it stored is still there at the next reading.
            pass

    def _follow(self, row):
        test, context = row['id'], (row['organization'], row['agent'], row['actor'])
        late = time.time() - row['created'] > TEST_LIMIT
        if row['status'] != 'running':
            return self._close(test, row['status'])
        try:
            if row['started'] is None and not late:
                # The request that opened it may still be at work.
                return self._begin(test) if time.time() - row['created'] > 30 else None
            state = self._control('routine_runs', context, row['profile'], jobs={row['job']: 0})['routines'][row['job']] if row['job'] else None
        except BrokerError as error:
            if error.status != 404 and not late:
                raise
            state = None  # The agent is gone, or out for too long: who asked does not wait any more.
        if state and state['runs']:
            run = state['runs'][0]
            self._close(test, run['status'] if run['status'] in ('done', 'quiet') else 'failed', run['text'])
        elif late or state is None:
            self._close(test, 'failed')

    def _collect(self, place, rows):
        found = self._control('routine_runs', place, place[2], jobs={row['job']: row['seen'] for row in rows})['routines']
        for row in rows:
            state = found[row['job']]
            with self.lock:
                self.office.channels._transaction(lambda: self._apply(row, state))
                archived = self.db.execute('SELECT archived FROM office_channels WHERE id=?', (row['channel'],)).fetchone()['archived']
            if state and state['enabled'] and archived is not None:
                # Nobody reads an archived channel, so its routines stop working until someone turns them on again.
                self._safely(self._stop, place, row, state['revision'])

    def _stop(self, place, row, revision):
        self._control('mutate', place, place[2], job_id=row['job'], actor_id=row['creator'],
                      change={'enabled': False, 'revision': revision, 'idempotency_key': str(uuid4())})

    def _apply(self, read, state):
        routine = read['id']
        row = self.db.execute('SELECT * FROM office_channel_routines WHERE id=? AND removed IS NULL', (routine,)).fetchone()
        if row is None:
            return
        now = time.time()
        if state is None:  # Removed in the agent's own page.
            self.db.execute('UPDATE office_channel_routines SET removed=? WHERE id=?', (now, routine))
            return
        seen, failed, quiet = row['seen'], row['failed'], row['quiet']
        for run in state['runs']:
            if run['finished_at'] <= seen:
                continue
            seen = run['finished_at']
            if run['status'] == 'cancelled':
                continue
            failed, quiet = (seen, None) if run['status'] == 'failed' else (None, seen if run['status'] == 'quiet' else None)
            if run['status'] == 'done' and not self.office.channels.publish(row, run, now):
                failed = seen
        waiting = row['requested'] is not None and (state['busy'] or seen <= row['requested'] and now - row['requested'] < 180)
        # A change made while the agent was being read is newer than this reading.
        detail = self._detail(state) if row['detail'] == read['detail'] else row['detail']
        self.db.execute('UPDATE office_channel_routines SET detail=?,seen=?,failed=?,quiet=?,requested=? WHERE id=?',
                        (detail, seen, failed, quiet, row['requested'] if waiting else None, routine))

    def work(self):
        while not self.office.stopped.is_set():
            soon = False
            try:
                self.awake.clear()
                soon = self.sync()
            except Exception:
                # Do not log what an agent wrote. The rows remain and are read again.
                pass
            self.awake.wait(3 if soon else 20)
