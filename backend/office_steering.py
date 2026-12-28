"""Guidance sent while the agent is still working.

Hermes takes it natively: it reads the text between two steps, or answers it right after, in the same
run, when it arrives with the answer already on its way. In that case only the last answer is the
result of the run, so the earlier one is read from the session Hermes keeps before the run closes.
"""
import time
from uuid import UUID, uuid4

from backend.operations import BrokerError

MAX_PER_RUN = 20
READ_WAIT_SECONDS = 8
PAGE, PAGES = 100, 3
MARK, MARK_END = '[OUT-OF-BAND USER MESSAGE', '[/OUT-OF-BAND USER MESSAGE]'


def said(row):
    content = row.get('content')
    if isinstance(content, list):
        content = '\n'.join(part['text'] for part in content if isinstance(part, dict) and isinstance(part.get('text'), str))
    return content.strip() if isinstance(content, str) else ''


class OfficeSteering:
    def __init__(self, office):
        self.office, self.db, self.lock = office, office.db, office.lock
        self.waiting = {}
        # 'sent' went to the agent; 'turn' was answered on its own and became a message of the conversation.
        self.db.execute('''CREATE TABLE IF NOT EXISTS office_run_steers (
            run TEXT NOT NULL, key TEXT NOT NULL, text TEXT NOT NULL, state TEXT NOT NULL, created REAL NOT NULL,
            PRIMARY KEY(run,key))''')

    def send(self, context, run, body, text):
        """Called with the action lock: the run cannot be closed here while the guidance is on its way."""
        try:
            key = str(UUID(body['idempotency_key']))
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('invalid_change', 400) from None
        with self.lock:
            conversation = self.db.execute('SELECT * FROM office_conversations WHERE id=?', (run['conversation'],)).fetchone()
            if conversation['kind'] != 'chat':
                raise BrokerError('invalid_change', 400)
            known = self.db.execute('SELECT text FROM office_run_steers WHERE run=? AND key=?', (run['id'], key)).fetchone()
            if known:
                if known['text'] != text:
                    raise BrokerError('idempotency_conflict', 409)
                return self.office.snapshot(context)
            # The state may have changed while this waited for its turn.
            run = self.db.execute('SELECT * FROM office_runs WHERE id=?', (run['id'],)).fetchone()
            if not run['native_run'] or run['status'] not in ('queued', 'running'):
                raise BrokerError('office_steer_refused', 409)
            if self.db.execute('SELECT count(*) FROM office_run_steers WHERE run=?', (run['id'],)).fetchone()[0] >= MAX_PER_RUN:
                raise BrokerError('office_limit', 429)
        try:
            self.office.native.request(run['profile'], 'POST', run['native_run'], 'steer', {'input': text})
        except BrokerError as exc:
            if exc.code == 'native_office_rejected':
                raise BrokerError('office_steer_refused', 409) from None
            raise
        with self.lock:
            self.db.execute("INSERT INTO office_run_steers VALUES(?,?,?,'sent',?)", (run['id'], key, text, time.time()))
            return self.office.snapshot(context)

    def sent(self, run):
        with self.lock:
            return self.db.execute("SELECT * FROM office_run_steers WHERE run=? AND state='sent' ORDER BY created,rowid", (run['id'],)).fetchall()

    def earlier(self, run, session):
        """Answers given before the last one, each with the guidance that came after it.

        None asks to try again: without this reading an answer the person saw would be lost.
        """
        sent = self.sent(run)
        if not sent:
            return []
        try:
            found = self._turns(run, session, sent)
        except BrokerError:
            if time.monotonic() < self.waiting.setdefault(run['id'], time.monotonic() + READ_WAIT_SECONDS):
                return None
            found = []
        self.waiting.pop(run['id'], None)
        return found

    def _turns(self, run, session, sent):
        """From the end of the session back to what the person asked, matching each text in order."""
        rest, turns, open_turn = len(sent), [], None
        for page in range(PAGES):
            rows = self.office.native.history(run['profile'], session, PAGE, page * PAGE)
            for row in reversed(rows):
                text = said(row)
                # What Hermes writes about a turn that did not end is not an answer.
                if row.get('role') == 'assistant' and open_turn is not None and text and not row.get('display_kind'):
                    turns.insert(0, {'answer': text, 'sent': open_turn})
                    open_turn = None
                if row.get('role') != 'user' or not text:
                    continue
                if open_turn is not None:
                    return turns
                between = text.startswith(MARK)
                if between:
                    text = text.partition(']')[2].removesuffix(MARK_END).strip()
                first = next((at for at in range(rest) if '\n'.join(item['text'] for item in sent[at:rest]) == text), None)
                if first is None:
                    return turns
                if not between:
                    open_turn = sent[first:rest]
                rest = first
            if len(rows) < PAGE:
                break
        return turns

    def finish(self, run, earlier, now):
        """In the transaction that ends the run: what was answered on its own is part of the conversation."""
        # Between the request and the last answer, in order, even when all of it took an instant.
        gap = min(.001, max(0, now - run['created']) / (len(earlier) * 2 + 1))
        for back, turn in zip(range(len(earlier), 0, -1), earlier):
            answer = self.office.live.presentable(turn['answer'])
            rows = [('assistant', run['profile'], answer)] if answer else []
            rows.append(('user', None, '\n'.join(item['text'] for item in turn['sent'])))
            for at, (role, profile, text) in enumerate(rows):
                self.db.execute('INSERT INTO office_messages VALUES(?,?,?,?,?,?,NULL)',
                                (str(uuid4()), run['conversation'], role, profile, text, now - (back * 2 - at) * gap))
            for item in turn['sent']:
                self.db.execute("UPDATE office_run_steers SET state='turn' WHERE run=? AND key=?", (run['id'], item['key']))

    def shown(self, conversation):
        """By the message that asked for the work."""
        found = {}
        for row in self.db.execute('''SELECT s.*,r.round FROM office_run_steers s JOIN office_runs r ON r.id=s.run
                WHERE r.conversation=? AND s.state='sent' ORDER BY s.created,s.rowid''', (conversation,)):
            found.setdefault(row['round'], []).append(row)
        return found
