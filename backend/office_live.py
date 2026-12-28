"""What an answer is doing while it is written, for the person who asked.

Hermes already tells each step and each piece of text. The panel used to drop the text and flatten
the steps; here both are kept short, cleaned and shown only to the owner of the conversation.
"""
import re
import threading
import time

from backend.operations import BrokerError
from backend.office_work_proposals import ordinary_chat
from backend.processes import HIDDEN, clean, clean_document

MAX_TEXT = 12000
MAX_NOTE = 1200
MAX_DETAIL = 160
# Hermes does not limit what it tells of a step, and the filters below are not made for a whole file.
MAX_PREVIEW = 1000
MAX_STEPS = 200
KEPT_RUNS = 32
WATCH_SECONDS = 6
PAUSE_SECONDS = .15
REST_SECONDS = 2
# Blocks the panel turns into cards or drafts. The finished answer never shows them.
PROTOCOL = re.compile(r'^```(?:work-task|work-action|panel-config|agent-profile)\b', re.MULTILINE)
ACTS = {
    'web_search': 'search', 'web_extract': 'fetch', 'read_file': 'read', 'search_files': 'find',
    'write_file': 'write', 'patch': 'edit', 'terminal': 'run', 'execute_code': 'code',
    'delegate_task': 'delegate', 'image_generate': 'image', 'video_generate': 'image', 'vision_analyze': 'look',
    'text_to_speech': 'voice', 'skill_view': 'skill', 'skills_list': 'skill', 'skill_manage': 'skill',
    'memory': 'memory', 'session_search': 'recall', 'todo_list': 'plan', 'cronjob_manage': 'routine',
    'tool_search': 'tools',
}
# Steps saved before the details existed still say what they were.
OLD_LABELS = {'Pesquisando fontes públicas': 'search', 'Consultando uma fonte pública': 'fetch',
              'Lendo um arquivo autorizado': 'read', 'Atualizando um arquivo autorizado': 'write',
              'Aplicando uma alteração': 'edit', 'Executando uma verificação': 'run',
              'Processando dados': 'code', 'Coordenando apoio especializado': 'delegate'}
FILES = frozenset(('read', 'write', 'edit'))
# Private addresses of the server say nothing to who reads and tell too much.
SERVER_PATH = re.compile(r'(?<![\w./])/(?:[^\s/\'"`;|&<>()]+/)+')
SERVER_ROOT = re.compile(r'(?<![\w./])(?:file://)?/(?:srv|mnt|workspace|home|root|opt|var|etc|tmp|private|Users)/(?:[^\s/\'"`;|&<>()]+/)*')
ADDRESS = re.compile(r'\b([a-z][a-z0-9+.-]{0,20})://([^\s\'"`<>|;)]*)', re.IGNORECASE)
# These talk to a service or print what they receive: a password fits anywhere, so only the name shows.
RISKY = re.compile(r'(?<![\w./-])(?:[\w./-]*/)?(curl|wget|https?|httpie|ssh|sshpass|scp|sftp|rsync|ftp|mysql\w*|mariadb\w*|psql|pg_\w+|mongo\w*|redis-cli|'
                   r'ldap\w+|smbclient|lftp|sqlcmd|mycli|pgcli|mc|net|zip|unzip|7z\w*|restic|useradd|usermod|adduser|'
                   r'openssl|gpg|htpasswd|chpasswd|passwd|expect|aws|gcloud|az|vault|doppler|kubectl|echo|printf|export|(?:docker|podman|npm|gh) (?:auth )?login)(?![\w./:-])')
# An option or a name that asks for a secret, in any program.
SECRET_NAME = re.compile(r'(?:^|[\s"\'])-{1,2}[\w-]*(?:pass|pwd|senha|token|secret|segredo|key|chave|auth|cred|user|header|cookie)|'
                         r'senha|password|passwd|\b(?:token|secret|segredo|api[_-]?key)\b', re.IGNORECASE)
# Text handed straight to a program: code in the line, a header, or what it would have asked for.
INLINE = re.compile(r'\s-(?:c|e|r|pe|ne|H)\s*["\']|<<<')
KNOWN_KEY = re.compile(r'\b(?:sk|pk|rk|xox[a-z]|gh[pousr]|glpat|github_pat)[-_][A-Za-z0-9_-]{6,}')
ASSIGNMENT = re.compile(r'(?<![\w-])[A-Za-z_]\w*=(?:"[^"]*"|\'[^\']*\'|\S*)\s*')


def act_of(tool):
    if not isinstance(tool, str):
        return 'tool'
    return ACTS.get(tool) or ('browse' if tool.startswith('browser_') else 'tool')


def short(value, limit=MAX_DETAIL):
    """One clean line, or nothing when it looks like a credential."""
    value = ' '.join(clean_document(value if isinstance(value, str) else '').split())
    if not value or HIDDEN in value:
        return ''
    return value if len(value) <= limit else value[:limit - 1].rstrip() + '…'


def keyish(value):
    """A long mix of letters and numbers is a key until proven otherwise."""
    if KNOWN_KEY.search(value):
        return True
    for word in re.findall(r'[A-Za-z0-9_+=-]{16,}', value):
        kinds = sum(bool(re.search(kind, word)) for kind in ('[a-z]', '[A-Z]', '[0-9]'))
        if kinds == 3 or re.search(r'(?=[a-z0-9]*\d)(?=[a-z0-9]*[a-z])[a-z0-9]{20,}|(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{16,}', word):
            return True
    return False


def address_of(value):
    """Where a page is, without who asks, the query, or a key hidden in the way."""
    match = ADDRESS.match(value.strip())
    if not match or match[1].lower() not in ('http', 'https'):
        return ''
    host, _, way = re.split(r'[?#]', match[2], maxsplit=1)[0].partition('/')
    host = host.rpartition('@')[2]
    return short(f'{match[1].lower()}://{host}' + (f'/{way}' if way and not keyish(way) and not re.search(r'webhook|hooks?\b', host + '/' + way) else ''))


def command_of(value, cut=False):
    """The first line of a command, or just its name when the rest could carry a secret.

    A command cut in the middle may show half a secret, which no longer looks like one.
    """
    lines = [line.strip() for line in value.strip().splitlines() if line.strip()]
    if not lines:
        return ''
    line = ASSIGNMENT.sub('', lines[0])
    risky, words = RISKY.search(line), line.split()
    name = words[0].rpartition('/')[2] if words else ''
    if cut or risky or SECRET_NAME.search(line) or INLINE.search(line) or keyish(line) or not short(line):
        name = risky[1] if risky else name
        return name if re.fullmatch(r'[a-z][a-z0-9_. -]{0,30}', name) and not keyish(name) else ''
    line = ADDRESS.sub(lambda found: address_of(found[0]) or found[2].rpartition('/')[2], line)
    return short(SERVER_PATH.sub('', line) + (' …' if len(lines) > 1 else ''))


def detail_of(act, tool, preview):
    if act == 'tool':
        # The arguments of a connected service may be anything; its name is enough.
        name = tool if isinstance(tool, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,80}', tool) else ''
        return re.sub(r'^mcp[ _]+', '', re.sub(r'[_.:]+', ' ', name)).strip()
    if act in ('plan', 'memory', 'tools', 'code') or not isinstance(preview, str):
        return ''
    preview = preview.strip()
    cut, preview = len(preview) > MAX_PREVIEW, preview[:MAX_PREVIEW]
    if act == 'browse' and tool != 'browser_navigate':
        return ''
    if act in ('browse', 'fetch'):
        return address_of(preview)
    if act == 'run':
        return command_of(preview, cut)
    if keyish(preview):
        return ''
    if act in FILES:
        return short('/'.join([part for part in preview.strip().split('/') if part not in ('', '.', '..', '~')][-2:]))
    if SECRET_NAME.search(preview):
        return ''
    return short(SERVER_PATH.sub('', ADDRESS.sub(lambda found: address_of(found[0]), preview)))


def seconds_of(value):
    return round(value, 1) if type(value) in (int, float) and 0 <= value < 86400 else None


class OfficeLive:
    def __init__(self, office):
        self.office, self.db, self.lock = office, office.db, office.lock
        self.texts, self.watched, self.rested, self.asked = {}, {}, {}, threading.Event()
        self.db.execute('''CREATE TABLE IF NOT EXISTS office_run_step_details (
            run TEXT NOT NULL, seq INTEGER NOT NULL, act TEXT NOT NULL, detail TEXT NOT NULL,
            seconds REAL, PRIMARY KEY(run,seq))''')

    # Reading: called by the office with its lock held.
    def cursor(self, run, stored):
        """A restart loses the text being written, which Hermes can still tell from the start.

        That may take more than one reading, so the place to go on from is where the text is.
        """
        state = self.texts.get(run['id'])
        if run['status'] in ('completed', 'failed', 'cancelled', 'interrupted'):
            return stored
        return state['seq'] if state else -1

    def follow(self, run):
        if run['id'] not in self.texts:
            while len(self.texts) >= KEPT_RUNS:
                self.texts.pop(next(iter(self.texts)))
            conversation = self.db.execute('SELECT * FROM office_conversations WHERE id=?', (run['conversation'],)).fetchone()
            self.texts[run['id']] = {'seq': -1, 'text': '', 'at': -1, 'ended': False, 'cut': False, 'said': '',
                                     'shown': ordinary_chat(conversation)}

    def skip(self, run, oldest):
        """Hermes no longer has the beginning. Half a sentence misleads, and may have lost the word that hides a secret."""
        state = self.texts.get(run['id'])
        if state and state['seq'] + 1 < oldest:
            state.update(seq=oldest - 1, text='', cut=True)

    def take(self, run, event):
        """Returns whether the state of the run changed and is worth asking for now."""
        name, seq = event.get('event'), event.get('seq')
        if type(seq) is not int or not isinstance(name, str):
            return False
        if name == 'tool.started':
            act = act_of(event.get('tool'))
            self._detail(run, seq, act, detail_of(act, event.get('tool'), event.get('preview')))
        elif name == 'tool.completed':
            self._detail(run, seq, act_of(event.get('tool')), '', seconds_of(event.get('duration')))
        elif name == 'run.steered':
            self._detail(run, seq, 'steer', '')
        state = self.texts.get(run['id'])
        if state is None or seq <= state['seq']:
            return False
        state['seq'] = seq
        if name == 'message.delta' and isinstance(event.get('delta'), str):
            state['text'], state['at'] = (state['text'] + event['delta'])[:MAX_TEXT * 2], seq
        elif name in ('tool.started', 'message.interim'):
            # What was said before a step is a remark on the way; the answer is what comes last.
            text, at, state['text'] = state['text'] if not state['cut'] else '', state['at'], ''
            state['cut'] = False
            if name == 'message.interim' and isinstance(event.get('text'), str) and event['text'].strip() != state['said']:
                text, at = (text, at) if text.strip() else (event['text'], seq)
            if text.strip() and state['shown']:
                state['said'] = text.strip()
                self._remark(run, at, 'note', text)
        elif name == 'reasoning.available' and isinstance(event.get('text'), str) and state['shown']:
            self._remark(run, seq, 'thought', event['text'])
        elif name.startswith(('run.', 'approval.')) and name not in ('run.queued', 'run.steered'):
            state['ended'] = state['ended'] or name.startswith('run.')
            return True
        return False

    def _detail(self, run, seq, act, detail, seconds=None):
        if 0 <= seq < 2 ** 63:
            self.db.execute('INSERT OR IGNORE INTO office_run_step_details VALUES(?,?,?,?,?)', (run['id'], seq, act, detail, seconds))

    def _remark(self, run, seq, act, text):
        text = SERVER_ROOT.sub('', self.presentable(text[:MAX_TEXT * 2]))[:MAX_NOTE]
        if text:
            self._detail(run, seq, act, text)

    def presentable(self, text):
        block = PROTOCOL.search(text)
        text = text[:block.start()] if block else text
        return clean(self.office.media.public_text(text)).strip()

    # Showing.
    def seconds(self, run):
        end = run['updated'] if run['status'] in ('completed', 'failed', 'cancelled', 'interrupted') else time.time()
        return max(0, round(end - run['created']))

    def work(self, runs):
        """How long and in how many steps, without the steps: they are asked for when opened."""
        if not runs:
            return {}
        marks = ','.join('?' * len(runs))
        counted = {row['run']: row['steps'] for row in self.db.execute(
            f"SELECT run,count(*) AS steps FROM office_run_activity WHERE kind='tool_started' AND run IN ({marks}) GROUP BY run",
            [run['id'] for run in runs])}
        return {run['id']: {'seconds': self.seconds(run), 'steps': counted.get(run['id'], 0)} for run in runs}

    def steps(self, run):
        rows = self.db.execute('''SELECT * FROM (
              SELECT a.seq,a.kind,a.label,a.tool_call_id AS call,d.act,d.detail,d.seconds FROM office_run_activity a
              LEFT JOIN office_run_step_details d ON d.run=a.run AND d.seq=a.seq WHERE a.run=:run
              UNION ALL SELECT seq,act,'',NULL,act,detail,NULL FROM office_run_step_details WHERE run=:run AND act IN ('note','thought','steer'))
            ORDER BY seq DESC LIMIT :limit''', {'run': run['id'], 'limit': MAX_STEPS * 2}).fetchall()[::-1]
        steps, waiting = [], {}
        for row in rows:
            if row['kind'] == 'tool_started':
                step = {'seq': row['seq'], 'act': row['act'] or OLD_LABELS.get(row['label'], 'tool'), 'state': 'running'}
                if row['detail']:
                    step['detail'] = row['detail']
                steps.append(step)
                waiting.setdefault(row['call'], []).append(step)
            elif row['kind'] == 'tool_completed':
                # Without its beginning, a finished step has nothing to say.
                if waiting.get(row['call']):
                    step = waiting[row['call']].pop(0)
                    step['state'] = 'failed' if row['label'] == 'Etapa técnica falhou' else 'done'
                    if row['seconds'] is not None:
                        step['seconds'] = row['seconds']
            elif row['kind'] in ('note', 'thought'):
                steps.append({'seq': row['seq'], 'act': row['kind'], 'text': row['detail']})
            elif row['kind'] in ('gap', 'steer'):
                steps.append({'seq': row['seq'], 'act': row['kind']})
        if run['status'] in ('completed', 'failed', 'cancelled', 'interrupted'):
            for step in steps:
                if step.get('state') == 'running':
                    step['state'] = 'done' if run['status'] == 'completed' else 'stopped'
        return steps[-MAX_STEPS:]

    def text(self, run, conversation):
        state = self.texts.get(run['id'])
        if state is None or state['cut'] or not ordinary_chat(conversation):
            return ''
        text = state['text']
        if not state['ended']:
            # A word still being written could be the first half of a key: wait for its end.
            text = text[:max(text.rfind(' '), text.rfind('\n')) + 1]
        return SERVER_ROOT.sub('', self.presentable(text))[:MAX_TEXT]

    def request(self, context, conversation_id, run_id):
        conversation = self.office._owned(context, conversation_id)
        run = self.db.execute('SELECT * FROM office_runs WHERE id=? AND conversation=?', (run_id, conversation['id'])).fetchone()
        if run is None:
            raise BrokerError('not_found', 404)
        ended = run['status'] in ('completed', 'failed', 'cancelled', 'interrupted')
        if not ended:
            self.watched[run['id']] = time.monotonic() + WATCH_SECONDS
            self.asked.set()
        return {'run_id': run['id'], 'status': run['status'], 'ended': ended, 'seconds': self.seconds(run),
                'steps': self.steps(run), 'text': '' if ended else self.text(run, conversation)}

    # Following: only while somebody is looking.
    def read_watched(self):
        with self.lock:
            now = time.monotonic()
            self.watched = {identifier: until for identifier, until in self.watched.items() if until > now}
            self.rested = {identifier: until for identifier, until in self.rested.items() if until > now}
            turn = [identifier for identifier in self.watched if identifier not in self.rested][:8]
            for identifier in turn:
                # Everybody gets a turn, even with many answers being watched.
                self.watched[identifier] = self.watched.pop(identifier)
            runs = [run for identifier in turn if (run := self.db.execute(
                "SELECT * FROM office_runs WHERE id=? AND native_run IS NOT NULL AND status NOT IN ('completed','failed','cancelled','interrupted')",
                (identifier,)).fetchone())]
        for run in runs:
            if run['status'] in ('waiting_for_approval', 'unknown'):
                # Nothing is being written meanwhile.
                self.rested[run['id']] = time.monotonic() + REST_SECONDS
            try:
                self.office._sync_activity(run)
            except BrokerError:
                pass
        return len(runs)

    def follow_forever(self):
        while not self.office.stopped.is_set():
            try:
                self.read_watched()
                idle = not self.watched
            except Exception:
                # Same rule as the runs loop: nothing from the conversation goes to the log.
                idle = False
            if idle:
                self.asked.clear()
                self.asked.wait(5)
            else:
                self.office.stopped.wait(PAUSE_SECONDS)
