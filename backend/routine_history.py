"""Read a bounded, profile-local snapshot of the Hermes cron ledger.

Native list helpers initialize/migrate the database, so they cannot be used by a
read-only panel. Copy the database and live WAL only after verifying both stayed
unchanged, then query the disposable copy. No paths come from the client.
"""
import os
import sqlite3
import stat
import tempfile
from pathlib import Path

from backend.hermes import iso_date, status_label

MAX_FILE = 64 * 1024 * 1024
LIMIT = 20
MAX_JOBS = 25  # Keep the broker response bounded; remaining histories stay unavailable.
STATUS = {'claimed', 'running', 'completed', 'failed', 'unknown', 'cancelled', 'missed'}
DELIVERY = {'delivered': 'Entregue', 'failed': 'Falha na entrega', 'queued': 'Entrega pendente',
            'not_configured': 'Destino não configurado', 'suppressed': 'Sem entrega',
            'suppressed_acked': 'Notificação de incidente suprimida'}
INCIDENT = {'detected': 'Detectado', 'alerted': 'Alerta enviado', 'resolved': 'Resolvido', 'closed': 'Encerrado'}
FAILURE = {'rate_limit', 'timeout', 'auth', 'delivery', 'config', 'script', 'agent', 'unknown'}


def unavailable():
    return {'coverage': 'unavailable', 'executions': [], 'incidents_coverage': 'unavailable',
            'incidents': [], 'truncated': False, 'incidents_truncated': False}


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _copy_snapshot(home, destination):
    """Reject symlinks and concurrent writes; SQLite may update WAL as we copy."""
    root_fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        cron_fd = os.open('cron', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root_fd)
        try:
            try:
                os.stat('executions.db-journal', dir_fd=cron_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise ValueError('ledger uses a rollback journal')
            files = {}
            for name in ('executions.db', 'executions.db-wal'):
                try:
                    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=cron_fd)
                except FileNotFoundError:
                    if name == 'executions.db':
                        raise
                    files[name] = None
                    continue
                try:
                    before = os.fstat(fd)
                    if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_FILE:
                        raise ValueError('invalid ledger file')
                    with os.fdopen(fd, 'rb', closefd=False) as stream:
                        data = stream.read(MAX_FILE + 1)
                    if len(data) > MAX_FILE or _identity(before) != _identity(os.fstat(fd)):
                        raise ValueError('ledger changed')
                    files[name] = (before, data)
                finally:
                    os.close(fd)
            for name, content in files.items():
                try:
                    current = os.stat(name, dir_fd=cron_fd, follow_symlinks=False)
                except FileNotFoundError:
                    current = None
                if content is None:
                    if current is not None:
                        raise ValueError('ledger changed')
                elif current is None or not stat.S_ISREG(current.st_mode) or _identity(current) != _identity(content[0]):
                    raise ValueError('ledger changed')
            try:
                os.stat('executions.db-journal', dir_fd=cron_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise ValueError('ledger changed')
            for name, content in files.items():
                if content is not None:
                    (destination / name).write_bytes(content[1])
        finally:
            os.close(cron_fd)
    finally:
        os.close(root_fd)


def _table_columns(db, table):
    row = db.execute("SELECT type FROM sqlite_master WHERE name=?", (table,)).fetchone()
    if not row or row[0] != 'table':
        return set()
    return {r[1] for r in db.execute('PRAGMA table_info(' + table + ')')}


def read_history(home, job_ids):
    """Return only allowlisted fields for IDs already present in this profile's jobs store."""
    result = {job_id: unavailable() for job_id in job_ids}
    if not result:
        return result
    try:
        with tempfile.TemporaryDirectory(prefix='doers-cron-history-') as temporary:
            dest = Path(temporary)
            _copy_snapshot(Path(home), dest)
            db = sqlite3.connect((dest / 'executions.db').as_uri() + '?mode=ro', uri=True, timeout=2)
            try:
                db.execute('PRAGMA query_only=ON')
                db.execute('PRAGMA trusted_schema=OFF')
                db.execute('BEGIN')
                cols = _table_columns(db, 'executions')
                if not {'id', 'job_id', 'claimed_at', 'started_at', 'finished_at', 'status'} <= cols:
                    return result
                delivery = 'delivery_outcome' if 'delivery_outcome' in cols else 'NULL'
                icols = _table_columns(db, 'cron_incidents')
                has_incidents = {'id', 'job_id', 'state', 'failure_type', 'first_seen_at', 'last_seen_at'} <= icols
                for job_id, item in list(result.items())[:MAX_JOBS]:
                    rows = db.execute('SELECT claimed_at, started_at, finished_at, status, ' + delivery +
                                      ' FROM executions WHERE job_id=? ORDER BY julianday(claimed_at) DESC, claimed_at DESC, id DESC LIMIT ?',
                                      (job_id, LIMIT + 1)).fetchall()
                    item['coverage'] = 'available'
                    item['truncated'] = len(rows) > LIMIT
                    for claimed, started, finished, raw_status, outcome in rows[:LIMIT]:
                        status = raw_status if raw_status in STATUS else 'unknown'
                        delivery_status = outcome if outcome in DELIVERY else None
                        item['executions'].append({'claimed_at': iso_date(claimed), 'started_at': iso_date(started),
                                                   'finished_at': iso_date(finished), 'status': status,
                                                   'status_label': status_label(status), 'delivery_status': delivery_status,
                                                   'delivery_label': DELIVERY.get(delivery_status, 'Sem confirmação de entrega')})
                    if has_incidents:
                        rows = db.execute('SELECT state, failure_type, first_seen_at, last_seen_at FROM cron_incidents '
                                          'WHERE job_id=? ORDER BY julianday(last_seen_at) DESC, last_seen_at DESC, id DESC LIMIT ?',
                                          (job_id, LIMIT + 1)).fetchall()
                        item['incidents_coverage'] = 'available'
                        item['incidents_truncated'] = len(rows) > LIMIT
                        for state, failure, first, last in rows[:LIMIT]:
                            item['incidents'].append({'state': state if state in INCIDENT else 'unknown',
                                                      'state_label': INCIDENT.get(state, 'Estado não classificado'),
                                                      'failure_type': failure if failure in FAILURE else 'unknown',
                                                      'first_seen_at': iso_date(first), 'last_seen_at': iso_date(last)})
            finally:
                db.close()
    except (OSError, ValueError, sqlite3.Error, TypeError):
        return {job_id: unavailable() for job_id in job_ids}
    return result
