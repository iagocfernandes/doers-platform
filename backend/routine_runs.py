"""What each run of a routine left in Hermes, read from what Hermes already stores on its own.

Every run gets a row in the profile's ledger (cron/executions.db) and a document in
cron/output/<job>/. Nothing is configured in Hermes for this, and a run that happened while the
panel was away is still there afterwards. Read-only: no Hermes helper that repairs or writes is called.
"""
import contextlib
import re
import sqlite3
from datetime import datetime

from backend.processes import safe_read

MAX_RUNS = 5
MAX_ANSWER = 12000
MAX_DOCUMENT = 4 * 1024 * 1024
LIVE = ('claimed', 'running')
CUT = '\n\n[O texto passou do limite do canal e foi cortado aqui.]'
# Files are named at the end of an answer, so they survive the cut of a long one.
NAMED = re.compile(r'MEDIA:\s*["\']?/[^\n]{1,500}')
# The lengths Hermes writes around the prompt and the answer; the same reading as cron/scheduler_prompt.py.
PROMPT = re.compile(r'(?m)^\*\*Prompt Characters:\*\* (\d+)\n## Prompt\n\n')
RESPONSE = re.compile(r'(?m)^\*\*Response Characters:\*\* (\d+)\n## Response\n\n')
QUIET = ('**Status:** no_change', '**Status:** silent', 'Script gate returned `wakeAgent=false`')


def _moment(value):
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
    except (AttributeError, TypeError, ValueError):
        return None


def answer_of(document):
    """The final answer of one stored run, '' when there is nothing to say, None when it cannot be read.

    The answer is measured, never searched for: a prompt or an answer that quotes these headings changes nothing.
    """
    head = document.split('\n---\n', 1)[0].split('\n## Prompt', 1)[0]
    if any(line.startswith(QUIET) for line in head.splitlines()):
        return ''
    prompt = PROMPT.search(document)
    if prompt is None or document.find('## Prompt\n\n') != prompt.end() - len('## Prompt\n\n'):
        return None
    response = RESPONSE.match(document, prompt.end() + int(prompt[1]) + 2)
    if response is None or len(document) - response.end() != int(response[1]) + 1 or not document.endswith('\n'):
        return None
    return document[response.end():-1].strip()


def shortened(answer):
    kept = answer[:MAX_ANSWER - len(CUT)]
    late = [match for match in NAMED.finditer(answer) if match.end() > len(kept)][:10]
    named = [match[0].strip() for match in late]
    if late:  # One caught in the middle of the cut goes whole to the end.
        kept = kept[:late[0].start()]
    return kept + CUT + ''.join('\n' + line for line in named)


def silent(text):
    from gateway.response_filters import is_autonomous_silence_response
    return is_autonomous_silence_response(text)


def _stored(home, job_id, started, finished):
    """Hermes names the document by the second it was saved, between the start and the end of the run."""
    folder, found = home / 'cron' / 'output' / job_id, []
    with contextlib.suppress(OSError):
        for path in folder.glob('*.md'):
            saved = path.lstat().st_mtime
            if started - 1 <= saved <= finished + 1:
                found.append((saved, path))
    if not found:
        return None
    try:
        return safe_read(home, max(found)[1], MAX_DOCUMENT)
    except (OSError, ValueError):
        return None


def runs_of(home, job_id, after):
    """(busy, runs finished after that moment, oldest first)."""
    database = home / 'cron' / 'executions.db'
    if database.is_symlink() or not database.is_file():
        return False, []
    try:
        with contextlib.closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
            rows = db.execute('SELECT id,status,claimed_at,started_at,finished_at FROM executions WHERE job_id=? '
                              'ORDER BY julianday(claimed_at) DESC,id DESC LIMIT 60', (job_id,)).fetchall()
    except sqlite3.Error:
        return False, []
    ended = []
    for run, status, claimed, started, finished in rows:
        moment = _moment(finished)
        if status in LIVE or moment is None or moment <= after:
            continue
        ended.append((moment, run, status, _moment(started) or _moment(claimed) or moment))
    result = []
    for moment, run, status, started in sorted(ended)[:MAX_RUNS]:
        item = {'id': run, 'finished_at': moment, 'status': 'failed', 'text': ''}
        if status == 'cancelled':
            item['status'] = 'cancelled'
        elif status == 'completed':
            document = _stored(home, job_id, started, moment)
            answer = answer_of(document) if document is not None else None
            if answer is not None:
                quiet = not answer or silent(answer)
                item.update(status='quiet' if quiet else 'done',
                            text='' if quiet else answer if len(answer) <= MAX_ANSWER else shortened(answer))
        result.append(item)
    return any(row[1] in LIVE for row in rows[:3]), result
