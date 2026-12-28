"""Guidance sent while the agent is still working.

Hermes takes it natively: it reads the text between two steps, or answers it right after, in the same
run, when it arrives with the answer already on its way. In that case only the last answer is the
result of the run, so the earlier one is read from the session Hermes keeps before the run closes.
"""
import time
from uuid import UUID, uuid4

from backend.office_work_proposals import ACTION_START, START, work_action, work_proposal
from backend.office_work_reading import linked
from backend.operations import BrokerError

MAX_PER_RUN = 20
READ_WAIT_SECONDS = 8
PAGE, PAGES = 100, 3
NOT_RECORDED = 'O registro proposto nesta resposta não foi feito. Peça de novo se ainda precisar dele.'
MARK, MARK_END = '[OUT-OF-BAND USER MESSAGE', '[/OUT-OF-BAND USER MESSAGE]'


def said(row):
    content = row.get('content')
    if isinstance(content, list):
        content = '\n'.join(part['text'] for part in content if isinstance(part, dict) and isinstance(part.get('text'), str))
    return content.strip() if isinstance(content, str) else ''


def asks_for_work(text):
    return bool(ACTION_START.search(text) or START.search(text))


def matching(items, text):
    """Where, in what was sent, the text of one native message starts, and what it holds; None when it is not from here.

    What does not fit is skipped: a try whose answer was lost may not have arrived, and Hermes may end without
    reading the last ones.
    """
    held = []
    for at in range(len(items) - 1, -1, -1):
        item = items[at]
        given = item['given']
        if text == given:
            return at, [item['key'], *held]
        if text.endswith('\n' + given):
            text = text[:-len(given) - 1]
            held.insert(0, item['key'])
    return None


class OfficeSteering:
    def __init__(self, office):
        self.office, self.db, self.lock = office, office.db, office.lock
        self.waiting = {}
        # 'sending' has no answer yet and may have arrived; 'sent' went to the agent; 'turn' was answered on its own and became a message of the conversation.
        self.db.execute('''CREATE TABLE IF NOT EXISTS office_run_steers (
            run TEXT NOT NULL, key TEXT NOT NULL, text TEXT NOT NULL, state TEXT NOT NULL, created REAL NOT NULL,
            tries INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY(run,key))''')
        # What the agent received when the text links items: the text and what they say. Apart, so that an older panel still writes above.
        self.db.execute('CREATE TABLE IF NOT EXISTS office_run_steer_items (run TEXT NOT NULL, key TEXT NOT NULL, given TEXT NOT NULL, PRIMARY KEY(run,key))')

    def send(self, context, run, body, text):
        """Called with the action lock: the run cannot be closed here while the guidance is on its way."""
        try:
            key = str(UUID(body['idempotency_key']))
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('invalid_change', 400) from None
        with self.lock:
            conversation = self.db.execute('SELECT * FROM office_conversations WHERE id=?', (run['conversation'],)).fetchone()
            if conversation['kind'] != 'chat' or conversation['purpose']:
                raise BrokerError('invalid_change', 400)
            if run['profile'] not in self.office.bindings[context[:2]]:
                raise BrokerError('profile_archived', 409)
            known = self.db.execute('SELECT text,state FROM office_run_steers WHERE run=? AND key=?', (run['id'], key)).fetchone()
            if known:
                if known['text'] != text:
                    raise BrokerError('idempotency_conflict', 409)
                if known['state'] != 'sending':
                    return self.office.snapshot(context)
            # The state may have changed while this waited for its turn.
            run = self.db.execute('SELECT * FROM office_runs WHERE id=?', (run['id'],)).fetchone()
            if not run['native_run'] or run['status'] not in ('queued', 'running'):
                raise BrokerError('office_steer_refused', 409)
            if not known and self.db.execute('SELECT count(*) FROM office_run_steers WHERE run=?', (run['id'],)).fetchone()[0] >= MAX_PER_RUN:
                raise BrokerError('office_limit', 429)
            if not known and (items := linked(text)):
                self.db.execute('INSERT OR REPLACE INTO office_run_steer_items VALUES(?,?,?)', (run['id'], key,
                                text + self.office.work_reading.added(context, items, self.office.chat_work.people(run['id']))))
            read = self.db.execute('SELECT given FROM office_run_steer_items WHERE run=? AND key=?', (run['id'], key)).fetchone()
            given = read['given'] if read else text
            # Kept before it goes: with the answer lost on the way, the agent may still have it.
            self.db.execute('''INSERT INTO office_run_steers VALUES(?,?,?,'sending',?,1)
                ON CONFLICT(run,key) DO UPDATE SET created=excluded.created,tries=tries+1''', (run['id'], key, text, time.time()))
        try:
            self.office.native.request(run['profile'], 'POST', run['native_run'], 'steer', {'input': given})
        except BrokerError as exc:
            if exc.code == 'native_office_rejected':
                with self.lock:
                    # This try surely did not arrive; an earlier one may have.
                    self.db.execute('UPDATE office_run_steers SET tries=tries-1 WHERE run=? AND key=?', (run['id'], key))
                    if self.db.execute('DELETE FROM office_run_steers WHERE run=? AND key=? AND tries=0', (run['id'], key)).rowcount:
                        self.db.execute('DELETE FROM office_run_steer_items WHERE run=? AND key=?', (run['id'], key))
                raise BrokerError('office_steer_refused', 409) from None
            raise
        with self.lock:
            self.db.execute("UPDATE office_run_steers SET state='sent' WHERE run=? AND key=?", (run['id'], key))
            return self.office.snapshot(context)

    def sent(self, run):
        with self.lock:
            return self.db.execute("""SELECT s.*,coalesce(i.given,s.text) AS given FROM office_run_steers s
                LEFT JOIN office_run_steer_items i ON i.run=s.run AND i.key=s.key
                WHERE s.run=? AND s.state IN ('sending','sent') ORDER BY s.created,s.rowid""", (run['id'],)).fetchall()

    def earlier(self, run, session):
        """Answers given before the last one, each with the guidance that came after it.

        None asks to try again: without this reading an answer the person saw would be lost.
        """
        sent = self.sent(run)
        if not sent:
            return []
        try:
            read = []
            found = self._turns(run, session, sent, read)
            with self.lock:
                for key in read:
                    self.db.execute("UPDATE office_run_steers SET state='sent' WHERE run=? AND key=? AND state='sending'", (run['id'], key))
        except BrokerError:
            if time.monotonic() < self.waiting.setdefault(run['id'], time.monotonic() + READ_WAIT_SECONDS):
                return None
            found = []
        self.waiting.pop(run['id'], None)
        return found

    def _turns(self, run, session, sent, read):
        """From the end of the session back to what the person asked, matching each text in order.

        `read` receives what the agent took in between two steps.
        """
        items = [item for item in sent for _try in range(item['tries'])]
        turns, open_turn = [], None
        for page in range(PAGES):
            rows = self.office.native.history(run['profile'], session, PAGE, page * PAGE)
            for row in reversed(rows):
                if isinstance(row.get('timestamp'), (int, float)) and row['timestamp'] < run['created']:
                    return turns  # Already the request before this one, even with the same text.
                text = said(row)
                # What Hermes writes about a turn that did not end is not an answer.
                if row.get('role') == 'assistant' and open_turn is not None and text and not row.get('display_kind'):
                    turns.insert(0, {'answer': text, **open_turn})
                    open_turn = None
                if row.get('role') != 'user' or not text:
                    continue
                if open_turn is not None:
                    return turns
                between = text.startswith(MARK)
                if between:
                    text = text.partition(']')[2].removesuffix(MARK_END).strip()
                match = matching(items, text)
                if match is None:
                    return turns
                first, held = match
                if between:
                    read.extend(held)
                else:
                    said_by = {item['key']: item['text'] for item in sent}
                    open_turn = {'text': '\n'.join(said_by[key] for key in held), 'keys': held}
                items = items[:first]
            if len(rows) < PAGE:
                break
        return turns

    def delivered(self, output, earlier):
        """The result of the run is the last answer that records work, else the last that proposes it, even with a thank you after."""
        texts = [output, *(turn['answer'] for turn in reversed(earlier))]
        return next((text for kind in (ACTION_START, START) for text in texts if kind.search(text)), output)

    def kept(self, run, text, delivered):
        """As the conversation shows it. Work asked for in an answer that is not the result was not recorded, and it says so."""
        missed = text != delivered and asks_for_work(text)
        text = work_action(work_proposal(text, self.profiles(run))[0])[0]
        return (text + '\n\n' + NOT_RECORDED).strip() if missed else text

    def finish(self, run, earlier, delivered, now):
        """In the transaction that ends the run: what was answered on its own is part of the conversation."""
        # Between the request and the last answer, in order, even when all of it took an instant.
        gap = min(.001, max(0, now - run['created']) / (len(earlier) * 2 + 1))
        for back, turn in zip(range(len(earlier), 0, -1), earlier):
            answer = self.kept(run, turn['answer'], delivered)
            rows = [('assistant', run['profile'], answer)] if answer else []
            rows.append(('user', None, turn['text']))
            for at, (role, profile, text) in enumerate(rows):
                self.db.execute('INSERT INTO office_messages VALUES(?,?,?,?,?,?,NULL)',
                                (str(uuid4()), run['conversation'], role, profile, text, now - (back * 2 - at) * gap))
            for key in turn['keys']:
                self.db.execute("UPDATE office_run_steers SET state='turn' WHERE run=? AND key=?", (run['id'], key))

    def profiles(self, run):
        row = self.db.execute('SELECT organization,agent FROM office_conversations WHERE id=?', (run['conversation'],)).fetchone()
        return self.office.bindings.get((row['organization'], row['agent']), ())

    def shown(self, conversation):
        """By the message that asked for the work."""
        found = {}
        for row in self.db.execute('''SELECT s.*,r.round FROM office_run_steers s JOIN office_runs r ON r.id=s.run
                WHERE r.conversation=? AND s.state='sent' ORDER BY s.created,s.rowid''', (conversation,)):
            found.setdefault(row['round'], []).append(row)
        return found
